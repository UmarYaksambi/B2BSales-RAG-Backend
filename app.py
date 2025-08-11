

import os
import sys
import asyncio
import logging
from pathlib import Path
from typing import List, Optional, Any, Dict
from contextlib import asynccontextmanager
import json
from datetime import datetime, timedelta
import traceback
import io
import tempfile
import re
import difflib
from urllib.parse import quote, urlparse
from PIL import Image
from pdf2image import convert_from_path
import pytesseract
import docx
import openpyxl
from pptx import Presentation
from pinecone import Pinecone
import numpy as np
import tiktoken
import fitz  # PyMuPDF
from fastapi import FastAPI, HTTPException, UploadFile, File, BackgroundTasks, Body, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, HttpUrl
import httpx
from google.cloud import storage
from google.api_core.exceptions import GoogleAPIError, NotFound
import jsonlines
from trafilatura import extract
from trafilatura.settings import use_config
from bs4 import BeautifulSoup
from uuid import uuid4
import uuid
import aiofiles
from enum import Enum
from io import BytesIO
import PyPDF2
from datetime import datetime, timezone
from collections import defaultdict, Counter
import openai

# --- Logging Setup ---
# Configure logging to be more verbose, especially for startup.
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    stream=sys.stdout
)
logger = logging.getLogger(__name__)

# --- Configuration ---
GCS_BUCKET_NAME = os.getenv("GCS_BUCKET_NAME", "spikedai-bucket-one")
GCS_SETTINGS_BLOB_NAME = "config/settings.json"
GCS_DOCS_PREFIX = "documents/"
BASE_URL = "https://sales-assistant-service-822359826336.asia-south1.run.app"

# Pinecone Configuration
PINECONE_INDEX_NAME = "exp1"
PINECONE_ENVIRONMENT = "us-east-1"

# Chunking and Retrieval Configuration  
CHUNK_SIZE = 300
OVERLAP_SIZE = 50
TOP_K = 6

# Model Configuration
OPENAI_EMBEDDING_MODEL = "text-embedding-3-large"
OPENAI_EMBEDDING_DIMENSIONS = 1024
GROQ_MODEL = "llama-3.3-70b-versatile"
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".xls", ".pptx", ".ppt"}

# --- API Keys & Global State ---
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
VEXA_API_BASE_URL = "https://gateway.dev.vexa.ai"
VEXA_API_KEY = os.getenv("VEXA_API_KEY", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
PINECONE_API_KEY = os.getenv("PINECONE_API_KEY", "").strip()

if not GROQ_API_KEY:
    logger.warning("GROQ_API_KEY environment variable not set. Chat completions will fail.")
if not PINECONE_API_KEY:
    logger.warning("PINECONE_API_KEY environment variable not set. Vector operations will fail.")
if not OPENAI_API_KEY:
    logger.warning("OPENAI_API_KEY environment variable not set. Embeddings will fail.")

logger.info(f"GROQ_API_KEY starts with: {GROQ_API_KEY[:6] if GROQ_API_KEY else 'NOT SET'}")
logger.info(f"PINECONE_API_KEY starts with: {PINECONE_API_KEY[:6] if PINECONE_API_KEY else 'NOT SET'}")
logger.info(f"OPENAI_API_KEY starts with: {OPENAI_API_KEY[:6] if OPENAI_API_KEY else 'NOT SET'}")

tokenizer = tiktoken.get_encoding("cl100k_base")
pc_client: Optional[Pinecone] = None
pc_index = None
gcs_client = None
openai_client = None
app_settings: Dict[str, Any] = {
    "botName": "SpikedAI",
    "selectedPersona": "balanced",
    "selectedAnswerStyles": [],
    "customPrompt": ""
} 

# --- GCS Client Singleton ---
def get_gcs_client() -> storage.Client:
    """Initializes and returns a thread-safe GCS client."""
    global gcs_client
    if gcs_client is None:
        try:
            logger.info("Initializing Google Cloud Storage client.")
            gcs_client = storage.Client()
        except Exception as e:
            logger.error(f"FATAL: Failed to initialize GCS client: {e}", exc_info=True)
            raise
    return gcs_client

# --- Core Application Logic ---

def get_openai_client():
    """Initializes and returns OpenAI client."""
    global openai_client
    if openai_client is None:
        if not OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is not configured.")
        import openai
        openai_client = openai.OpenAI(api_key=OPENAI_API_KEY)
        logger.info("OpenAI client initialized successfully.")
    return openai_client

async def get_embeddings(texts: List[str]) -> List[List[float]]:
    """Generates embeddings using OpenAI's text-embedding-3-large model."""
    if not texts:
        return []
    
    # Clean and filter texts
    clean_texts = [text.strip() for text in texts if text and text.strip()]
    if not clean_texts:
        return []
    
    try:
        client = get_openai_client()
        
        # Call OpenAI embeddings API
        response = await asyncio.to_thread(
            client.embeddings.create,
            input=clean_texts,
            model=OPENAI_EMBEDDING_MODEL,
            dimensions=OPENAI_EMBEDDING_DIMENSIONS
        )
        
        # Extract embeddings from response
        embeddings = [data.embedding for data in response.data]
        logger.info(f"Generated {len(embeddings)} embeddings using {OPENAI_EMBEDDING_MODEL}")
        return embeddings
        
    except Exception as e:
        logger.error(f"Failed to generate embeddings: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Embedding generation failed: {str(e)}")

def initialize_pinecone():
    """Initialize Pinecone client and connect to the index."""
    global pc_client, pc_index
    try:
        if not PINECONE_API_KEY:
            raise RuntimeError("PINECONE_API_KEY is not configured.")
            
        logger.info("Initializing Pinecone client...")
        pc_client = Pinecone(api_key=PINECONE_API_KEY)
        
        logger.info(f"Connecting to Pinecone index: {PINECONE_INDEX_NAME}")
        pc_index = pc_client.Index(PINECONE_INDEX_NAME)
        
        # Test the connection by getting index stats
        stats = pc_index.describe_index_stats()
        logger.info(f"Successfully connected to Pinecone. Index stats: {stats}")
        
    except Exception as e:
        logger.error(f"Failed to initialize Pinecone: {e}", exc_info=True)
        raise RuntimeError(f"Could not initialize Pinecone: {e}")

# Pinecone handles persistence automatically, no need for manual save/load functions

def save_settings_to_gcs():
    """Saves the current app_settings dictionary to a JSON file in GCS."""
    global app_settings
    try:
        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)
        blob = bucket.blob(GCS_SETTINGS_BLOB_NAME)
        
        # Ensure the settings object is serializable
        settings_json = json.dumps(app_settings, indent=2)
        
        blob.upload_from_string(
            settings_json,
            content_type="application/json"
        )
        logger.info(f"Successfully saved settings to gs://{GCS_BUCKET_NAME}/{GCS_SETTINGS_BLOB_NAME}")
    except Exception as e:
        logger.error(f"Failed to save settings to GCS: {e}", exc_info=True)

def load_settings_from_gcs():
    """Loads settings from GCS and updates the global app_settings variable."""
    global app_settings
    try:
        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)
        blob = bucket.blob(GCS_SETTINGS_BLOB_NAME)
        
        if blob.exists():
            logger.info(f"Loading settings from gs://{GCS_BUCKET_NAME}/{GCS_SETTINGS_BLOB_NAME}")
            settings_data = blob.download_as_text()
            loaded_settings = json.loads(settings_data)
            app_settings.update(loaded_settings)
            logger.info(f"Settings loaded successfully: {app_settings.get('botName')}")
        else:
            logger.warning("Settings file not found in GCS. Using default settings and creating file.")
            # Save the default settings to create the file for the first time
            save_settings_to_gcs()
            
    except Exception as e:
        logger.error(f"Failed to load settings from GCS. Using default settings. Error: {e}", exc_info=True)

# --- Lifespan Management ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manages application startup and shutdown events."""
    logger.info("API Lifespan: Startup sequence initiated.")
    try:
        load_settings_from_gcs()
        initialize_pinecone()
        logger.info("API Lifespan: Startup complete. Ready to serve requests.")
        yield
    except Exception as e:
        logger.critical(f"API Lifespan: FATAL STARTUP ERROR: {e}", exc_info=True)
        raise
    finally:
        logger.info("API Lifespan: Shutdown sequence initiated.")
        # Pinecone handles persistence automatically, no manual save needed
        logger.info("API Lifespan: Shutdown complete.")

app = FastAPI(
    title="SpikedAI Backend API",
    version="4.1.2",
    description="FastAPI based backend for SPIKED AI. Built and maintained by Umar Yaksambi.",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def extract_questions_from_pdf_gcs(pdf_path: Path) -> list:
    """Downloads a PDF from GCS and extracts lines/questions from it."""
    questions = []
    try:
        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)
        blob = bucket.blob(str(pdf_path))
        if not blob.exists():
            logger.warning(f"Question bank PDF not found in GCS at {pdf_path}. No golden questions loaded.")
            return []
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=True) as tmp:
            blob.download_to_filename(tmp.name)
            doc = fitz.open(tmp.name)
            for page in doc:
                text = page.get_textpage().extractText()
                lines = [line.strip() for line in text.splitlines() if line.strip()]
                questions.extend(lines)
            doc.close()
    except Exception as e:
        logger.error(f"Failed to extract questions from GCS PDF: {e}")
    return questions

# --- At startup ---
QUESTION_BANK_GCS_PATH = "Question_Bank/question_bank.pdf"
QUESTION_BANK = extract_questions_from_pdf_gcs(Path(QUESTION_BANK_GCS_PATH))
logger.info(f"Loaded {len(QUESTION_BANK)} questions from gs://{GCS_BUCKET_NAME}/{QUESTION_BANK_GCS_PATH}")

# --- Pydantic Models ---
class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)

class UploadResponse(BaseModel):
    message: str
    filename: str
    chunks_added: int
    total_chunks: int

class AskResponse(BaseModel):
    answer: str
    question: str
    sources: List[dict]
    client_followups: List[str] = Field(default_factory=list)
    sales_followups: List[str] = Field(default_factory=list)

class CrawlRequest(BaseModel):
    url: HttpUrl

class CrawlResponse(BaseModel):
    url: HttpUrl
    title: str | None = None
    author: str | None = None
    date: str | None = None
    hostname: str | None = None
    main_text: str
    comments: str | None = None
    raw_text: str | None = None
    source: str | None = None

class WebsiteURLResponse(BaseModel):
    source_url: HttpUrl
    filename: str

class TranscriptEntry(BaseModel):
    speaker: Optional[str] = None
    text: str

class GetQuestionsRequest(BaseModel):
    transcript: List[TranscriptEntry]
    auto_questions_enabled: bool = Field(..., alias="auto_questions_enabled")
    meeting_active: bool = Field(..., alias="meeting_active")

class GetQuestionsResponse(BaseModel):
    questions: List[str]

class SettingsModel(BaseModel):
    botName: str
    selectedPersona: str
    selectedAnswerStyles: List[str]
    customPrompt: str

# --- Text Extraction and Processing ---

def chunk_text(text: str) -> List[str]:
    """Chunks text into smaller pieces using a tokenizer."""
    if not text: return []
    tokens = tokenizer.encode(text)
    chunks_by_tokens = [tokens[i:i + CHUNK_SIZE] for i in range(0, len(tokens), CHUNK_SIZE - OVERLAP_SIZE)]
    return [tokenizer.decode(chunk) for chunk in chunks_by_tokens]

def extract_text_from_file(file_path: Path) -> str:
    """Extracts text from various file types, using OCR as a fallback for PDFs."""
    ext = file_path.suffix.lower()
    text = ""
    try:
        if ext == ".pdf":
            doc = fitz.Document(str(file_path))
            for page in doc:
                page_text = page.get_textpage().extractText()
                page_num = page.number if page.number is not None else 0
                if page_text and page_text.strip():
                    text += f"\n--- Page {page_num + 1} ---\n{page_text}"
                else: # Fallback to OCR for image-based pages
                    images = convert_from_path(str(file_path), first_page=page_num + 1, last_page=page_num + 1, )
                    if images:
                        ocr_text = pytesseract.image_to_string(images[0])
                        if ocr_text and ocr_text.strip():
                            text += f"\n--- Page {page_num + 1} [OCR] ---\n{ocr_text}"
        elif ext == ".docx":
            doc = docx.Document(str(file_path))
            text = "\n".join([para.text for para in doc.paragraphs if para.text.strip()])
        elif ext in [".xlsx", ".xls"]:
            wb = openpyxl.load_workbook(file_path, data_only=True)
            for sheet in wb.worksheets:
                for row in sheet.iter_rows():
                    row_text = [str(cell.value) for cell in row if cell.value is not None]
                    if any(cell.strip() for cell in row_text): text += "\t".join(row_text) + "\n"
        elif ext in [".pptx", ".ppt"]:
            prs = Presentation(str(file_path))
            for slide in prs.slides:
                slide_text = [
                    shape.text_frame.text # type: ignore
                    for shape in slide.shapes
                    if hasattr(shape, "text_frame") and shape.text_frame is not None and hasattr(shape.text_frame, "text") and shape.text_frame.text and shape.text_frame.text.strip() # type: ignore
                ]
                if slide_text: text += "\n".join(slide_text) + "\n"
        elif ext == ".html":
            logger.info(f"Extracting text from crawled HTML file: {file_path.name}")
            html_content = file_path.read_text(encoding='utf-8')
            extracted_text = extract(html_content, include_comments=False, include_tables=True)
            if extracted_text:
                text = extracted_text
            else:
                logger.warning(f"Trafilatura returned no content for {file_path.name}, falling back to BeautifulSoup.")
                soup = BeautifulSoup(html_content, 'html.parser')
                text = soup.get_text(separator='\n', strip=True)
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported file format: {ext}")

        if not text.strip():
            raise HTTPException(status_code=400, detail=f"No extractable text found in {file_path.name}")
        return text.strip()

    except Exception as e:
        logger.error(f"Failed to extract text from {file_path.name}: {e}", exc_info=True)
        if isinstance(e, HTTPException): raise
        raise HTTPException(status_code=500, detail=f"Error processing file {file_path.name}")

# Background task functions removed - Pinecone handles vector operations directly

async def query_groq(messages: List[dict]) -> str:
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                GROQ_API_URL,
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json={"model": GROQ_MODEL, "messages": messages, "temperature": 0.2, "max_tokens": 800}
            )
            logger.info(f"Groq API response status: {response.status_code}")
            logger.info(f"Groq API response body: {response.text}")
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.error(f"Groq query failed: {e}")
        raise HTTPException(status_code=502, detail="Failed to get response from language model.")

def find_golden_questions(followups: list, question_bank: list, threshold: float = 0.85) -> tuple[list, list]:
    """Returns (golden_questions, other_questions) based on similarity to the question bank."""
    golden, others = [], []
    for fq in followups:
        matches = difflib.get_close_matches(fq, question_bank, n=1, cutoff=threshold)
        if matches or fq in question_bank:
            golden.append(fq)
        else:
            others.append(fq)
    return golden, others

def sanitize_filename(filename: str) -> str:
    filename = os.path.basename(filename)
    filename = re.sub(r'[^a-zA-Z0-9_\-.]', '_', filename)
    return filename

# --- Vexa API Integration ---
def get_vexa_headers():
    if not VEXA_API_KEY:
        raise HTTPException(status_code=500, detail="VEXA_API_KEY not set in environment.")
    return {
        "X-API-Key": VEXA_API_KEY,
        "Content-Type": "application/json"
    }

async def vexa_request(method: str, endpoint: str, params=None, json=None):
    url = f"{VEXA_API_BASE_URL}{endpoint}"
    headers = get_vexa_headers()
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.request(method, url, headers=headers, params=params, json=json)
        try:
            resp.raise_for_status()
        except Exception as e:
            logger.error(f"Vexa API error: {resp.text}")
            raise HTTPException(status_code=resp.status_code, detail=resp.text)
        return resp.json()

# --- Vexa API Endpoints ---

@app.get("/settings", response_model=SettingsModel, summary="Get current AI settings", tags=["Settings"])
async def get_settings():
    """
    Retrieves the current AI personality and style settings that are being used
    by the /ask endpoint.
    """
    return app_settings

@app.post("/settings", response_model=SettingsModel, summary="Update AI settings", tags=["Settings"])
async def update_settings(settings: SettingsModel, background_tasks: BackgroundTasks):
    """
    Updates and saves the AI personality and style settings. The changes are
    persisted to Google Cloud Storage and will be reflected in subsequent
    calls to the /ask endpoint.
    """
    global app_settings
    app_settings = settings.dict()
    background_tasks.add_task(save_settings_to_gcs)
    logger.info(f"Settings updated to: {app_settings}")
    return app_settings

@app.post("/vexa/bots", summary="Request a Vexa bot for a meeting", tags=["Vexa"])
async def vexa_request_bot(payload: dict):
    """
    Proxy to Vexa: Request a transcription bot for a meeting.
    Payload should include: platform, native_meeting_id, language (optional), bot_name (optional)
    """
    return await vexa_request("POST", "/bots", json=payload)

@app.get("/vexa/transcripts/{platform}/{meeting_id}", summary="Get real-time meeting transcript from Vexa", tags=["Vexa"])
async def vexa_get_transcript(platform: str, meeting_id: str):
    endpoint = f"/transcripts/{platform}/{meeting_id}"
    return await vexa_request("GET", endpoint)

@app.get("/vexa/bots/status", summary="Get status of running Vexa bots", tags=["Vexa"])
async def vexa_bots_status():
    return await vexa_request("GET", "/bots/status")

@app.put("/vexa/bots/{platform}/{meeting_id}/config", summary="Update Vexa bot configuration", tags=["Vexa"])
async def vexa_update_bot_config(platform: str, meeting_id: str, payload: dict):
    endpoint = f"/bots/{platform}/{meeting_id}/config"
    return await vexa_request("PUT", endpoint, json=payload)

@app.delete("/vexa/bots/{platform}/{meeting_id}", summary="Stop a Vexa bot", tags=["Vexa"])
async def vexa_stop_bot(platform: str, meeting_id: str):
    endpoint = f"/bots/{platform}/{meeting_id}"
    return await vexa_request("DELETE", endpoint)

@app.get("/vexa/meetings", summary="List your Vexa meetings", tags=["Vexa"])
async def vexa_list_meetings():
    return await vexa_request("GET", "/meetings")

@app.patch("/vexa/meetings/{platform}/{meeting_id}", summary="Update Vexa meeting data", tags=["Vexa"])
async def vexa_update_meeting(platform: str, meeting_id: str, payload: dict):
    endpoint = f"/meetings/{platform}/{meeting_id}"
    return await vexa_request("PATCH", endpoint, json=payload)

@app.delete("/vexa/meetings/{platform}/{meeting_id}", summary="Delete Vexa meeting and transcripts", tags=["Vexa"])
async def vexa_delete_meeting(platform: str, meeting_id: str):
    endpoint = f"/meetings/{platform}/{meeting_id}"
    return await vexa_request("DELETE", endpoint)

@app.put("/vexa/user/webhook", summary="Set Vexa user webhook URL", tags=["Vexa"])
async def vexa_set_webhook(payload: dict):
    endpoint = "/user/webhook"
    return await vexa_request("PUT", endpoint, json=payload)

# --- API Endpoints ---
@app.get("/", summary="Health Check", tags=["System"])
def read_root():
    """A simple endpoint to confirm the API is running."""
    return {"status": "Sales Assistant API is online and running."}

@app.post("/refresh", summary="Synchronize Pinecone index with GCS documents", tags=["Document Management"])
async def refresh_index():
    """
    Synchronizes Pinecone with GCS documents by:
    1. Adding new documents from GCS that aren't in Pinecone
    2. Removing vectors from Pinecone for documents no longer in GCS
    """
    if pc_index is None:
        raise HTTPException(status_code=500, detail="Pinecone index not initialized.")
    
    logger.info("Starting Pinecone index refresh with GCS documents.")

    try:
        # Get all documents from GCS
        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)
        gcs_blobs = list(bucket.list_blobs(prefix=GCS_DOCS_PREFIX))
        gcs_filenames = {Path(blob.name).name for blob in gcs_blobs if not blob.name.endswith("/")}
        
        # Get all documents from Pinecone by querying for unique filenames
        dummy_vector = [0.0] * OPENAI_EMBEDDING_DIMENSIONS
        pinecone_response = pc_index.query(
            vector=dummy_vector,
            top_k=10000,  # Get as many as possible
            include_metadata=True,
            include_values=False
        )
        
        pinecone_filenames = set()
        for match in pinecone_response.matches:
            if match.metadata and 'filename' in match.metadata:
                pinecone_filenames.add(match.metadata['filename'])
        
        # Find differences
        new_files_to_add = gcs_filenames - pinecone_filenames
        stale_files_to_remove = pinecone_filenames - gcs_filenames
        
        removed_count = 0
        added_count = 0
        
        # Remove stale files from Pinecone
        if stale_files_to_remove:
            logger.info(f"Removing {len(stale_files_to_remove)} stale documents from Pinecone: {stale_files_to_remove}")
            for stale_filename in stale_files_to_remove:
                try:
                    # Find all vectors for this document
                    query_response = pc_index.query(
                        vector=dummy_vector,
                        filter={"filename": {"$eq": stale_filename}},
                        top_k=10000,
                        include_metadata=False,
                        include_values=False
                    )
                    
                    if query_response.matches:
                        vector_ids = [match.id for match in query_response.matches]
                        pc_index.delete(ids=vector_ids)
                        removed_count += len(vector_ids)
                        logger.info(f"Removed {len(vector_ids)} vectors for stale document: {stale_filename}")
                        
                except Exception as e:
                    logger.error(f"Failed to remove stale document {stale_filename}: {e}")
        
        # Add new files to Pinecone
        if new_files_to_add:
            logger.info(f"Adding {len(new_files_to_add)} new documents to Pinecone: {new_files_to_add}")
            blobs_to_add = [b for b in gcs_blobs if Path(b.name).name in new_files_to_add]
            
            for blob in blobs_to_add:
                filename = Path(blob.name).name
                try:
                    with tempfile.TemporaryDirectory() as temp_dir:
                        temp_path = Path(temp_dir) / filename
                        blob.download_to_filename(str(temp_path))
                        
                        text = extract_text_from_file(temp_path)
                        text_chunks = chunk_text(text)
                        if not text_chunks:
                            continue
                            
                        embeddings = await get_embeddings(text_chunks)
                        if not embeddings:
                            continue
                        
                        # Prepare vectors for Pinecone upsert
                        vectors_to_upsert = []
                        for i, (chunk, embedding) in enumerate(zip(text_chunks, embeddings)):
                            vector_id = f"{filename}_{i}_{uuid4().hex[:8]}"
                            vectors_to_upsert.append({
                                "id": vector_id,
                                "values": embedding,
                                "metadata": {
                                    "filename": filename,
                                    "chunk_index": i,
                                    "chunk_text": chunk,
                                    "total_chunks": len(text_chunks)
                                }
                            })
                        
                        # Upsert vectors to Pinecone
                        pc_index.upsert(vectors=vectors_to_upsert)
                        added_count += len(vectors_to_upsert)
                        logger.info(f"Added {len(vectors_to_upsert)} vectors for new document: {filename}")
                        
                except Exception as e:
                    logger.error(f"Failed to add new document {filename}: {e}")
        
        # Get final stats
        stats = pc_index.describe_index_stats()
        total_vectors = stats.total_vector_count
        
        if removed_count > 0 or added_count > 0:
            message = f"Refresh complete. Removed {removed_count} stale vectors, added {added_count} new vectors. Total vectors: {total_vectors}"
        else:
            message = f"Refresh complete. Pinecone index is already synchronized with GCS. Total vectors: {total_vectors}"
        
        logger.info(message)
        return {"message": message, "removed_vectors": removed_count, "added_vectors": added_count, "total_vectors": total_vectors}
        
    except Exception as e:
        logger.error(f"Refresh failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to refresh index.")

@app.post("/upload", response_model=UploadResponse, summary="Upload and Process a Document", tags=["Document Management"])
async def upload_file(file: UploadFile = File(...)):
    try:
        filename = file.filename if file.filename is not None else ""
        sanitized_filename = sanitize_filename(filename)
        if not sanitized_filename or Path(sanitized_filename).suffix.lower() not in ALLOWED_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Unsupported or unsafe file type.")

        if pc_index is None:
            raise HTTPException(status_code=500, detail="Pinecone index not initialized.")

        # Check for duplicates by querying Pinecone for existing documents with this filename
        try:
            query_response = pc_index.query(
                vector=[0.0] * OPENAI_EMBEDDING_DIMENSIONS,  # Dummy vector
                filter={"filename": {"$eq": sanitized_filename}},
                top_k=1,
                include_metadata=True
            )
            if query_response.matches:
                raise HTTPException(status_code=409, detail=f"Document '{sanitized_filename}' already exists. Please delete it first if you want to re-upload.")
        except Exception as e:
            logger.warning(f"Could not check for duplicates: {e}")

        with tempfile.TemporaryDirectory() as temp_dir:
            file_path = Path(temp_dir) / sanitized_filename
            with open(file_path, "wb") as f:
                f.write(await file.read())
            logger.info(f"Temporarily saved uploaded file to {file_path}")

            text = extract_text_from_file(file_path)
            text_chunks = chunk_text(text)
            if not text_chunks:
                raise HTTPException(status_code=400, detail="Failed to create text chunks from document.")

            new_embeddings = await get_embeddings(text_chunks)
            if not new_embeddings:
                raise HTTPException(status_code=500, detail="Failed to generate embeddings.")

            # Prepare vectors for Pinecone upsert
            vectors_to_upsert = []
            for i, (chunk, embedding) in enumerate(zip(text_chunks, new_embeddings)):
                vector_id = f"{sanitized_filename}_{i}_{uuid4().hex[:8]}"
                vectors_to_upsert.append({
                    "id": vector_id,
                    "values": embedding,
                    "metadata": {
                        "filename": sanitized_filename,
                        "chunk_index": i,
                        "chunk_text": chunk,
                        "total_chunks": len(text_chunks)
                    }
                })

            # Upsert vectors to Pinecone
            pc_index.upsert(vectors=vectors_to_upsert)
            logger.info(f"Successfully upserted {len(vectors_to_upsert)} vectors to Pinecone for {sanitized_filename}")

            # Upload original document to GCS
            client = get_gcs_client()
            bucket = client.bucket(GCS_BUCKET_NAME)
            blob = bucket.blob(f"{GCS_DOCS_PREFIX}{sanitized_filename}")
            blob.upload_from_filename(str(file_path))
            logger.info(f"Uploaded original document to gs://{GCS_BUCKET_NAME}/{blob.name}")

            # Get current total chunks from Pinecone
            stats = pc_index.describe_index_stats()
            total_vectors = stats.total_vector_count

            return UploadResponse(
                message="File uploaded and processed successfully",
                filename=sanitized_filename,
                chunks_added=len(text_chunks),
                total_chunks=total_vectors
            )
    except HTTPException as e:
        logger.error(f"HTTP exception during upload: {e.detail}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error during upload: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

@app.post("/ask", response_model=AskResponse, summary="Ask a Question and get relevant information and follow-up questions")
async def ask_question(request: AskRequest):
    """
    Searches for relevant context from uploaded documents, uses an LLM to answer the question,
    and generates two types of follow-up questions: for the sales person and for the client.
    The AI's personality and response style are based on the saved settings.
    """

    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    if pc_index is None:
        raise HTTPException(status_code=500, detail="Pinecone index not initialized.")

    # Check if index has any vectors
    try:
        stats = pc_index.describe_index_stats()
        if stats.total_vector_count == 0:
            raise HTTPException(status_code=404, detail="No documents uploaded or indexed yet.")
    except Exception as e:
        logger.error(f"Could not get index stats: {e}")
        raise HTTPException(status_code=500, detail="Could not access vector index.")

    query_embedding = await get_embeddings([question])
    if not query_embedding:
        raise HTTPException(status_code=500, detail="Could not generate embedding for the question.")

    # Query Pinecone for similar vectors
    try:
        query_response = pc_index.query(
            vector=query_embedding[0],  # First (and only) embedding
            top_k=6,
            include_metadata=True,
            include_values=False
        )
    except Exception as e:
        logger.error(f"Pinecone query failed: {e}")
        raise HTTPException(status_code=500, detail="Vector search failed.")

    relevant_chunks, sources = [], set()
    print(len(query_response.matches))
    for match in query_response.matches:
        # Filter by similarity score (0.3 threshold, but Pinecone scores are different from FAISS)
        if match.score > 0:  # Adjust threshold for cosine similarity
            if match.metadata and 'chunk_text' in match.metadata:
                relevant_chunks.append(match.metadata['chunk_text'])
                if 'filename' in match.metadata:
                    sources.add(match.metadata['filename'])

    clean_answer = "I couldn't find relevant information in the uploaded documents to answer your question."
    sales_followups = []
    client_followups = []

    if relevant_chunks:
        context = "\n\n".join(relevant_chunks)
        
        # --- DYNAMIC PROMPT INJECTION ---
        custom_prompt_section = app_settings.get("customPrompt", "")
        
        base_system_prompt = """
Your responsibilities:
1. Provide detailed answers to questions using the provided context.
2. Structure the response clearly by breaking it into multiple paragraphs as needed. Use appropriate formatting to highlight key points, such as bold text for emphasis, bullet points for lists, and headings for sectioning.
3. If the context is insufficient, state so clearly.
4. If the question includes general knowledge, use it to enhance your answer.
5. After your answer, generate two sets of follow-up questions (each as a bullet list):
   - Sales Follow-up Questions: Questions the sales person can ask the client, answerable using the context but not already covered in the answer.
        Start with phrases like:
            Would you like to know...,
            Should I walk you through...,
            Do you want to explore...,
            Can I show you...,
            Are you interested in...
   - Client Follow-up Questions: Questions the client might ask the sales person, answerable using the context but not already covered in the answer.
6. Never hallucinate. If information is missing, say so.
7. If no context is provided, respond accordingly.

Structure your response as:
Answer:
<your answer>

Sales Follow-up Questions:
- <question 1>
- <question 2>
...

Client Follow-up Questions:
- <question 1>
- <question 2>
...
"""
        
        final_system_prompt = f"{custom_prompt_section}\n\n{base_system_prompt}"
        
        messages = [
            {"role": "system", "content": final_system_prompt},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"}
        ]

        raw_response = await query_groq(messages)

        # Clean answer extraction
        answer_match = re.split(r"(?i)\n\s*sales follow[- ]?up questions[:\-]?\s*\n", raw_response)
        clean_answer = answer_match[0].strip() if answer_match else raw_response.strip()

        

        sales_match = re.search(
            r"(?i)sales follow[- ]?up questions[:\-]?\s*(.*?)(?:(?:client follow[- ]?up questions[:\-]?)|$)",
            raw_response,
            re.DOTALL
        )
        if sales_match:
            sales_lines = sales_match.group(1).strip().splitlines()
            sales_followups = [line.strip(" -•1234567890.").strip() for line in sales_lines if line.strip()]

        # Extract client follow-ups
        client_match = re.search(
            r"(?i)client follow[- ]?up questions[:\-]?\s*(.*)", raw_response, re.DOTALL
        )
        if client_match:
            client_lines = client_match.group(1).strip().splitlines()
            client_followups = [line.strip(" -•1234567890.").strip() for line in client_lines if line.strip()]

        # Limit to 3 each
        sales_followups = sales_followups[:3]
        client_followups = client_followups[:3]

    return AskResponse(
        answer=clean_answer,
        question=question,
        sources=[
        {
            "filename": fname,
            "url": f"{BASE_URL}/download/{quote(fname)}"        
        }
        for fname in sources
        ],
        client_followups=client_followups ,
        sales_followups=sales_followups
    )

@app.post("/getQuestions", response_model=GetQuestionsResponse, summary="Generate relevant questions from a transcript", tags=["Search AI"])
async def get_questions(request: GetQuestionsRequest):
    """
    Analyzes the latest part of a meeting transcript and generates relevant questions
    that could be asked next, based on the conversation's context.
    """
    if not request.meeting_active or not request.auto_questions_enabled or not request.transcript:
        return GetQuestionsResponse(questions=[])

    try:
        # Use the last 10 messages for context, as in the reference
        recent_messages = request.transcript[-10:]
        formatted_transcript = "\n".join(
            [f"{msg.speaker or 'Unknown'}: {msg.text}" for msg in recent_messages]
        )

        # Construct the prompt for the LLM
        prompt_content = (
            "Based on this meeting conversation, generate 3 relevant questions that would be valuable to ask next:"
            f"\n\n{formatted_transcript}\n\n"
            "Format as: 1. [Question]\n2. [Question]\n3. [Question]"
        )

        messages = [{"role": "user", "content": prompt_content}]
        raw_response = await query_groq(messages)

        # Parse the response to extract questions
        lines = raw_response.strip().splitlines()
        questions = []
        for line in lines:
            # Match lines that start with a number and a period (e.g., "1.", "2. ")
            if re.match(r"^\d+\.\s*", line.strip()):
                # Remove the leading number and period to get the clean question text
                question_text = re.sub(r"^\d+\.\s*", "", line.strip()).strip()
                if question_text:
                    questions.append(question_text)

        # Limit to the top 3 questions
        final_questions = questions[:3]

        return GetQuestionsResponse(questions=final_questions)

    except HTTPException:
        # Re-raise HTTP exceptions from query_groq
        raise
    except Exception as e:
        logger.error(f"Error generating questions from transcript: {e}", exc_info=True)
        # Return an empty list or an error response
        raise HTTPException(status_code=500, detail="Failed to generate questions from transcript.")


@app.get("/documents", summary="List all indexed documents and metadata", tags=["Document Management"])
async def list_documents():
    if pc_index is None:
        raise HTTPException(status_code=500, detail="Pinecone index not initialized.")
    
    try:
        # Query all vectors to get document information
        # Since Pinecone doesn't have a direct "list all" method, we'll use fetch with dummy query
        # or query with a very broad search to get document metadata
        docs = {}
        
        # Use a dummy query to get some vectors and extract unique filenames
        dummy_vector = [0.0] * OPENAI_EMBEDDING_DIMENSIONS
        
        # Query with a large top_k to get as many vectors as possible
        # Note: Pinecone has limits on top_k, typically 10000
        query_response = pc_index.query(
            vector=dummy_vector,
            top_k=10000,  # Get as many as possible
            include_metadata=True,
            include_values=False
        )
        
        # Group by filename
        for match in query_response.matches:
            if match.metadata and 'filename' in match.metadata:
                fname = match.metadata['filename']
                vector_id = match.id
                if fname not in docs:
                    docs[fname] = []
                docs[fname].append(vector_id)
        
        return [{"filename": fname, "chunk_ids": ids, "total_chunks": len(ids)} for fname, ids in docs.items()]
        
    except Exception as e:
        logger.error(f"Failed to list documents: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve document list.")

@app.delete("/documents/{filename}", summary="Delete a Document and its Embeddings", tags=["Document Management"])
async def delete_document(filename: str):
    """
    Deletes all vectors associated with a document from Pinecone and removes the document from GCS.
    """
    sanitized_filename = sanitize_filename(filename)
    
    if pc_index is None:
        raise HTTPException(status_code=500, detail="Pinecone index not initialized.")

    try:
        # First, find all vectors for this document
        dummy_vector = [0.0] * OPENAI_EMBEDDING_DIMENSIONS
        query_response = pc_index.query(
            vector=dummy_vector,
            filter={"filename": {"$eq": sanitized_filename}},
            top_k=10000,  # Get all vectors for this document
            include_metadata=True,
            include_values=False
        )
        
        if not query_response.matches:
            raise HTTPException(status_code=404, detail=f"Document '{sanitized_filename}' not found.")
        
        # Extract vector IDs to delete
        vector_ids = [match.id for match in query_response.matches]
        
        # Delete vectors from Pinecone
        pc_index.delete(ids=vector_ids)
        logger.info(f"Deleted {len(vector_ids)} vectors for document '{sanitized_filename}' from Pinecone")
        
        # Delete the original document from GCS
        try:
            client = get_gcs_client()
            bucket = client.bucket(GCS_BUCKET_NAME)
            blob = bucket.blob(f"{GCS_DOCS_PREFIX}{sanitized_filename}")
            if blob.exists():
                blob.delete()
                logger.info(f"Deleted document '{sanitized_filename}' from GCS")
        except Exception as e:
            logger.warning(f"Could not delete document from GCS: {e}")
        
        return {
            "message": f"Document '{sanitized_filename}' and its {len(vector_ids)} chunks have been deleted successfully."
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete document '{sanitized_filename}': {e}")
        raise HTTPException(status_code=500, detail="Failed to delete document.")

@app.get("/download/{filename}", summary="Download or view a document from GCS", tags=["Document Management"])
async def download_document(filename: str, background_tasks: BackgroundTasks):
    """
    Streams PDF files for in-browser viewing.
    For all other file types, it streams the content as a download attachment.
    """
    sanitized_filename = sanitize_filename(filename)
    blob_path = f"{GCS_DOCS_PREFIX}{sanitized_filename}"

    try:
        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)
        blob = bucket.blob(blob_path)

        if not blob.exists():
            raise HTTPException(status_code=404, detail=f"File '{sanitized_filename}' not found.")

        # --- Logic to stream PDFs and download other files ---
        if sanitized_filename.lower().endswith('.pdf'):
            return StreamingResponse(
                blob.open("rb"),
                media_type="application/pdf",
                headers={"Content-Disposition": f'inline; filename="{sanitized_filename}"'}
            )
        else:
            # Stream directly from GCS blob for other file types as attachment
            # Set a more appropriate media type if known, otherwise application/octet-stream
            media_type = "application/octet-stream"
            # Attempt to infer a more specific media type based on extension
            if sanitized_filename.lower().endswith('.docx'):
                media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            elif sanitized_filename.lower().endswith('.xlsx'):
                media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            elif sanitized_filename.lower().endswith('.pptx'):
                media_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

            return StreamingResponse(
                blob.open("rb"),
                media_type=media_type,
                headers={"Content-Disposition": f'attachment; filename="{sanitized_filename}"'}
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to download file {sanitized_filename} from GCS: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to download file from cloud storage.")

@app.delete("/reset", summary="Delete all documents and vector DB", tags=["Document Management"])
async def delete_all_documents():
    if pc_index is None:
        raise HTTPException(status_code=500, detail="Pinecone index not initialized.")

    client = get_gcs_client()
    bucket = client.bucket(GCS_BUCKET_NAME)

    deleted_blobs = []
    deleted_vectors = 0
    
    try:
        # Delete all vectors from Pinecone
        # Pinecone doesn't have a "delete all" command, so we need to delete by namespace or recreate the index
        # For now, we'll delete all vectors by querying and deleting in batches
        
        # Get all vector IDs by querying with a dummy vector
        dummy_vector = [0.0] * OPENAI_EMBEDDING_DIMENSIONS
        
        # Query all vectors in batches and delete them
        while True:
            query_response = pc_index.query(
                vector=dummy_vector,
                top_k=10000,  # Max batch size
                include_metadata=False,
                include_values=False
            )
            
            if not query_response.matches:
                break  # No more vectors to delete
            
            # Extract vector IDs and delete them
            vector_ids = [match.id for match in query_response.matches]
            pc_index.delete(ids=vector_ids)
            deleted_vectors += len(vector_ids)
            
            logger.info(f"Deleted batch of {len(vector_ids)} vectors from Pinecone")
            
            # If we got fewer than the max, we're done
            if len(vector_ids) < 10000:
                break
        
        logger.info(f"Deleted total of {deleted_vectors} vectors from Pinecone.")

        # Delete all documents from GCS
        blobs_to_delete = list(bucket.list_blobs(prefix=GCS_DOCS_PREFIX))
        for blob in blobs_to_delete:
            blob.delete()
            deleted_blobs.append(blob.name)

        logger.info(f"Deleted {len(deleted_blobs)} documents from GCS.")

    except Exception as e:
        logger.error(f"Error during reset: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to delete all documents and vectors.")

    return {
        "message": "All documents and vectors deleted successfully.", 
        "deleted_files": deleted_blobs,
        "deleted_vectors": deleted_vectors
    }

@app.get("/chunks", summary="Get all chunks and their metadata", tags=["Document Management"])
async def get_all_chunks():
    """
    Returns all chunks and their metadata as a JSON array.
    Each item contains: id, filename, chunk
    """
    if pc_index is None:
        raise HTTPException(status_code=500, detail="Pinecone index not initialized.")
    
    try:
        results = []
        
        # Query all vectors to get their metadata (including chunk text)
        dummy_vector = [0.0] * OPENAI_EMBEDDING_DIMENSIONS
        
        # Query in batches to get all vectors
        processed_ids = set()
        batch_size = 10000
        
        while True:
            query_response = pc_index.query(
                vector=dummy_vector,
                top_k=batch_size,
                include_metadata=True,
                include_values=False
            )
            
            if not query_response.matches:
                break
            
            # Process the batch
            batch_results = []
            for match in query_response.matches:
                if match.id not in processed_ids and match.metadata:
                    chunk_data = {
                        "id": match.id,
                        "filename": match.metadata.get("filename", "unknown"),
                        "chunk": match.metadata.get("chunk_text", ""),
                        "chunk_index": match.metadata.get("chunk_index", 0)
                    }
                    batch_results.append(chunk_data)
                    processed_ids.add(match.id)
            
            results.extend(batch_results)
            
            # If we got fewer than the batch size, we're done
            if len(query_response.matches) < batch_size:
                break
        
        # Sort by filename and chunk_index for better readability
        results.sort(key=lambda x: (x["filename"], x["chunk_index"]))
        
        return results
        
    except Exception as e:
        logger.error(f"Failed to get chunks: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve chunks.")

# --- Helper Functions ---

async def fetch_html(url: str) -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36"
        )
    }
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            return response.text
    except httpx.TimeoutException:
        logger.error(f"Timeout while fetching URL: {url}")
        raise HTTPException(status_code=408, detail="Timeout while fetching the URL.")
    except httpx.RequestError as e:
        logger.error(f"Network error: {e}")
        raise HTTPException(status_code=400, detail=f"Request error: {e}")
    except httpx.HTTPStatusError as e:
        logger.error(f"HTTP error {e.response.status_code} while fetching {url}")
        raise HTTPException(status_code=e.response.status_code, detail="Bad response from server.")

def fallback_metadata(html: str) -> dict:
    """Fallback parser using BeautifulSoup if Trafilatura doesn't provide full metadata"""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.string.strip() if soup.title and soup.title.string else None

    # Attempt to extract author from common meta tags or bylines
    author = None
    author_meta = soup.find('meta', attrs={'name': ['author', 'citation_author']})
    if author_meta and author_meta.get('content'):
        author = author_meta['content']
    elif soup.find(class_=re.compile(r'author|byline', re.I)):
        author_tag = soup.find(class_=re.compile(r'author|byline', re.I))
        if author_tag and author_tag.get_text(strip=True):
            author = author_tag.get_text(strip=True)

    # Attempt to extract date from common meta tags or time elements
    date = None
    date_meta = soup.find('meta', attrs={'property': 'article:published_time'}) or \
                soup.find('meta', attrs={'name': 'date'}) or \
                soup.find('meta', attrs={'itemprop': 'datePublished'})
    if date_meta and date_meta.get('content'):
        date = date_meta['content']
    elif soup.find('time') and soup.find('time').get('datetime'):
        date = soup.find('time')['datetime']

    return {
        "title": title,
        "author": author,
        "date": date,
    }

config = use_config()
config.set("DEFAULT", "EXTRACTION_TIMEOUT", "15")

@app.post("/crawl", response_model=CrawlResponse, summary="Extract clean content from a URL and index it", tags=["Website"])
async def crawl_and_extract(request: CrawlRequest = Body(...)):
    url = str(request.url)
    logger.info(f"Received crawl request: {url}")

    html = await fetch_html(url)

    if not html.strip():
        logger.warning("Empty HTML received")
        raise HTTPException(status_code=404, detail="No HTML content found at the URL.")

    extracted = await asyncio.to_thread(
        extract,
        html,
        include_comments=True,
        include_tables=True,
        output_format='json',
        config=config
    )

    if not extracted:
        logger.warning(f"Trafilatura extraction failed for: {url}")
        raise HTTPException(status_code=422, detail="Failed to extract main content.")

    try:
        data = json.loads(extracted)
    except json.JSONDecodeError:
        logger.error("JSON decoding error from Trafilatura output")
        raise HTTPException(status_code=500, detail="Failed to parse extracted content.")

    text = data.get("text")
    if not text:
        raise HTTPException(status_code=422, detail="No readable text found from the URL.")

    # Fallback metadata logic remains the same
    fallback_data = fallback_metadata(html)
    data["title"] = data.get("title") or fallback_data.get("title")
    data["author"] = data.get("author") or fallback_data.get("author")
    data["date"] = data.get("date") or fallback_data.get("date")

    # Chunking and embedding logic remains the same
    text_chunks = chunk_text(text)
    if not text_chunks:
        raise HTTPException(status_code=400, detail="Failed to create text chunks from crawled content.")

    # The get_embeddings function already correctly uses asyncio.to_thread for the model computation
    new_embeddings = await get_embeddings(text_chunks)
    if new_embeddings.size == 0:
        raise HTTPException(status_code=500, detail="Failed to generate embeddings from crawled content.")

    # Filename generation logic remains the same
    parsed = urlparse(url)
    clean_hostname = re.sub(r'[^a-zA-Z0-9_\-]', '_', parsed.hostname or "unknown_host")
    sanitized_filename = f"crawled_{clean_hostname}_{uuid4().hex[:8]}.html"
    
    # Check for duplicates in Pinecone
    if pc_index is not None:
        try:
            query_response = pc_index.query(
                vector=[0.0] * OPENAI_EMBEDDING_DIMENSIONS,
                filter={"filename": {"$eq": sanitized_filename}},
                top_k=1,
                include_metadata=True
            )
            if query_response.matches:
                sanitized_filename = f"crawled_{clean_hostname}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid4().hex[:4]}.html"
        except Exception as e:
            logger.warning(f"Could not check for duplicates in Pinecone: {e}")

    # Prepare vectors for Pinecone upsert
    vectors_to_upsert = []
    for i, (chunk, embedding) in enumerate(zip(text_chunks, new_embeddings)):
        vector_id = f"{sanitized_filename}_{i}_{uuid4().hex[:8]}"
        vectors_to_upsert.append({
            "id": vector_id,
            "values": embedding,
            "metadata": {
                "filename": sanitized_filename,
                "chunk_index": i,
                "chunk_text": chunk,
                "total_chunks": len(text_chunks),
                "source_url": str(url)
            }
        })

    # Upsert vectors to Pinecone
    if pc_index is not None:
        pc_index.upsert(vectors=vectors_to_upsert)
        logger.info(f"Successfully upserted {len(vectors_to_upsert)} vectors to Pinecone for crawled content: {sanitized_filename}")

    # FIX 3: Use aiofiles for async file writing and offload the GCS upload for the raw HTML.
    temp_html_path = None
    try:
        # Create a temporary file to write the raw HTML to.
        # Using a context manager for a temporary file path.
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False, mode='w', encoding='utf-8') as tmp_html_file:
            temp_html_path = Path(tmp_html_file.name)
        
        # Asynchronously write the HTML content to the temporary file.
        async with aiofiles.open(temp_html_path, 'w', encoding='utf-8') as f:
            await f.write(html)

        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)
        blob = bucket.blob(f"{GCS_DOCS_PREFIX}{sanitized_filename}")
        
        # Offload the blocking GCS upload operation to a thread.
        await asyncio.to_thread(blob.upload_from_filename, str(temp_html_path))
        
        logger.info(f"Uploaded raw crawled HTML to gs://{GCS_BUCKET_NAME}/{blob.name}")
    finally:
        # Clean up the temporary file afterwards.
        if temp_html_path and os.path.exists(temp_html_path):
            os.remove(temp_html_path)

    return CrawlResponse(
        url=request.url,
        title=data.get("title"),
        author=data.get("author"),
        date=data.get("date"),
        hostname=parsed.hostname,
        main_text=text,
        comments=data.get("comments"),
        raw_text=data.get("raw_text"),
        source=data.get("source")
    )

@app.get("/website/url/{identifier}", response_model=WebsiteURLResponse, summary="Get the original source URL for a crawled document", tags=["Website"])
async def get_website_url(identifier: str):
    """
    Retrieves the original source URL for a crawled document by its filename or the URL itself.
    """
    if pc_index is None:
        raise HTTPException(status_code=500, detail="Pinecone index not initialized.")
    
    try:
        # Query Pinecone for vectors matching the identifier (either by filename or source_url)
        dummy_vector = [0.0] * OPENAI_EMBEDDING_DIMENSIONS
        
        # Try to find by filename first
        query_response = pc_index.query(
            vector=dummy_vector,
            filter={"filename": {"$eq": identifier}},
            top_k=1,
            include_metadata=True,
            include_values=False
        )
        
        if query_response.matches and query_response.matches[0].metadata:
            meta = query_response.matches[0].metadata
            source_url = meta.get('source_url')
            filename = meta.get('filename')
            if source_url and filename:
                return WebsiteURLResponse(source_url=source_url, filename=filename)
        
        # If not found by filename, try by source_url
        query_response = pc_index.query(
            vector=dummy_vector,
            filter={"source_url": {"$eq": identifier}},
            top_k=1,
            include_metadata=True,
            include_values=False
        )
        
        if query_response.matches and query_response.matches[0].metadata:
            meta = query_response.matches[0].metadata
            source_url = meta.get('source_url')
            filename = meta.get('filename')
            if source_url and filename:
                return WebsiteURLResponse(source_url=source_url, filename=filename)

        # If no matches found, raise 404
        raise HTTPException(status_code=404, detail=f"No source URL found for identifier '{identifier}'.")
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to retrieve website URL for {identifier}: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve website information.")

@app.delete("/website/{website}", summary="Delete a Website's Embeddings", tags=["Website"])
async def delete_website(website: str):
    """
    Deletes all vectors associated with a website URL or filename from Pinecone and removes the document from GCS.
    """
    if pc_index is None:
        raise HTTPException(status_code=500, detail="Pinecone index not initialized.")

    try:
        # Find all vectors for this website (by source_url or filename)
        dummy_vector = [0.0] * OPENAI_EMBEDDING_DIMENSIONS
        
        # Query for vectors with matching source_url
        query_response_url = pc_index.query(
            vector=dummy_vector,
            filter={"source_url": {"$eq": website}},
            top_k=10000,
            include_metadata=True,
            include_values=False
        )
        
        # Query for vectors with matching filename
        query_response_filename = pc_index.query(
            vector=dummy_vector,
            filter={"filename": {"$eq": website}},
            top_k=10000,
            include_metadata=True,
            include_values=False
        )
        
        # Combine results and deduplicate
        all_matches = {}
        for match in query_response_url.matches + query_response_filename.matches:
            all_matches[match.id] = match
        
        if not all_matches:
            raise HTTPException(status_code=404, detail=f"Website or document '{website}' not found.")
        
        # Extract vector IDs and filenames to delete
        vector_ids = list(all_matches.keys())
        filenames_to_delete = set()
        for match in all_matches.values():
            if match.metadata and 'filename' in match.metadata:
                filenames_to_delete.add(match.metadata['filename'])
        
        # Delete vectors from Pinecone
        pc_index.delete(ids=vector_ids)
        logger.info(f"Deleted {len(vector_ids)} vectors for website '{website}' from Pinecone")
        
        # Delete the original documents from GCS
        try:
            client = get_gcs_client()
            bucket = client.bucket(GCS_BUCKET_NAME)
            deleted_files = []
            for filename in filenames_to_delete:
                blob = bucket.blob(f"{GCS_DOCS_PREFIX}{filename}")
                if blob.exists():
                    blob.delete()
                    deleted_files.append(filename)
                    logger.info(f"Deleted crawled document '{filename}' from GCS")
        except Exception as e:
            logger.warning(f"Could not delete some documents from GCS: {e}")
        
        return {
            "message": f"Website '{website}' and its {len(vector_ids)} chunks have been deleted successfully.",
            "deleted_vectors": len(vector_ids),
            "deleted_files": list(filenames_to_delete)
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete website '{website}': {e}")
        raise HTTPException(status_code=500, detail="Failed to delete website.")
    
# --- AI Training --- #

# Configuration
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

DOCUMENT_STORE = Path("document_store")
DOCUMENT_STORE.mkdir(exist_ok=True)

# Pydantic Models
class DocumentType(str, Enum):
    proposal = "proposal"
    technical = "technical"
    presentation = "presentation"
    general = "general"

class DifficultyLevel(str, Enum):
    easy = "Easy"
    medium = "Medium"
    # Removed hard difficulty level

class Persona(str, Enum):
    technical_lead = "Technical Lead"
    business_manager = "Business Manager"
    c_suite_executive = "C-Suite Executive"

class AIMode(str, Enum):
    auto = "AI Auto"
    custom = "AI Custom"

class DocumentHeading(BaseModel):
    section: str
    title: str
    content_summary: str

class DocumentAnalysis(BaseModel):
    extractedTopics: List[str]
    keyFeatures: List[str]
    documentType: DocumentType
    extractedHeadings: List[DocumentHeading]

class AnalyzeDocumentRequest(BaseModel):
    filename: str

class CompareResponse(BaseModel):
    score: int = Field(ge=0, le=10)
    coverage: str
    key_points_missed: List[str]
    feedback: str
    strengths: List[str]
    improvements: List[str]
    confidence_level: int = Field(ge=0, le=100)
    response_time: int

class CompareAnswersRequest(BaseModel):
    user_answer: str
    ideal_answer: str
    original_question: str
    response_time: int

class GeneratedQuestion(BaseModel):
    question: str
    difficulty_level: DifficultyLevel
    focus_area: str
    document_references: List[str]
    question_id: str

class GenerateQuestionsRequest(BaseModel):
    persona: Persona
    objective: str
    document_filenames: List[str]
    max_questions: int = 15
    difficulty_levels: List[DifficultyLevel] = [DifficultyLevel.easy, DifficultyLevel.medium]
    ai_mode: AIMode = AIMode.auto
    custom_instructions: Optional[str] = None

class GenerateQuestionsResponse(BaseModel):
    questions: List[GeneratedQuestion]
    status: str
    document_count: int
    persona: str
    total_available: int  # New field to show available questions

class Document(BaseModel):
    filename: str
    chunk_ids: List[str] = []
    total_chunks: int = 0
    upload_date: datetime
    file_size: int
    file_type: str
    extractedTopics: List[str] = []
    keyFeatures: List[str] = []
    documentType: DocumentType = DocumentType.general
    extractedHeadings: List[DocumentHeading] = []

class UploadResponseTrain(BaseModel):
    filename: str
    chunks_added: int
    total_chunks: int

class AskRequestTrain(BaseModel):
    question: str
    include_followups: bool = True
    include_sales_questions: bool = True

class Source(BaseModel):
    filename: str
    url: Optional[str] = None

class IdealAnswerResponse(BaseModel):
    answer: str
    sources: List[Source]
    follow_up_questions: List[str]
    sales_followups: List[str]

# In-memory storage
documents_db: Dict[str, Document] = {}
document_chunks: Dict[str, List[str]] = {}
document_content: Dict[str, str] = {}

# Helper Functions
async def call_groq_llm(prompt: str, system_prompt: str = None, max_tokens: int = 1000) -> str:
    """Call Groq LLM API"""
    try:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                GROQ_API_URL,  
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": GROQ_MODEL,  
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": 0.7
                },
                timeout=60.0
            )
            
        if response.status_code != 200:
            print(f"Groq API error: {response.status_code}, {response.text}")
            raise HTTPException(status_code=500, detail=f"Groq API error: {response.status_code}")
            
        result = response.json()
        return result["choices"][0]["message"]["content"]
        
    except httpx.TimeoutException:
        raise HTTPException(status_code=500, detail="LLM call timeout")
    except Exception as e:
        print(f"LLM call error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"LLM call failed: {str(e)}")

async def extract_text_from_file_train(file: UploadFile) -> str:
    """Extract text content from uploaded files"""
    content = await file.read()
    
    if file.filename.endswith('.pdf'):
        return extract_pdf_text(content)
    elif file.filename.endswith('.docx'):
        return extract_docx_text(content)
    elif file.filename.endswith('.txt'):
        return content.decode('utf-8')
    else:
        raise HTTPException(status_code=400, detail="Unsupported file type")

def extract_pdf_text(content: bytes) -> str:
    """Extract text from PDF"""
    try:
        pdf_reader = PyPDF2.PdfReader(BytesIO(content))
        text = ""
        for page in pdf_reader.pages:
            text += page.extract_text()
        return text
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error extracting PDF text: {str(e)}")

def extract_docx_text(content: bytes) -> str:
    """Extract text from DOCX"""
    try:
        doc = docx.Document(BytesIO(content))
        text = ""
        for paragraph in doc.paragraphs:
            text += paragraph.text + "\n"
        return text
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error extracting DOCX text: {str(e)}")

def chunk_text_train(text: str, chunk_size: int = 1000) -> List[str]:
    """Split text into chunks for processing"""
    words = text.split()
    chunks = []
    current_chunk = []
    current_size = 0
    
    for word in words:
        if current_size + len(word) > chunk_size and current_chunk:
            chunks.append(" ".join(current_chunk))
            current_chunk = [word]
            current_size = len(word)
        else:
            current_chunk.append(word)
            current_size += len(word) + 1
    
    if current_chunk:
        chunks.append(" ".join(current_chunk))
    
    return chunks

def parse_json_from_llm_response(response: str) -> dict:
    """Extract JSON from LLM response that might contain markdown or extra text"""
    try:
        # Try to find JSON block in markdown format first
        json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', response, re.DOTALL | re.IGNORECASE)
        if json_match:
            json_str = json_match.group(1)
        else:
            # Try to find raw JSON
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                json_str = json_match.group()
            else:
                raise ValueError("No JSON found in response")
        
        return json.loads(json_str)
    except Exception as e:
        print(f"JSON parsing error: {str(e)}")
        print(f"Raw response: {response}")
        raise ValueError(f"JSON parsing failed: {str(e)}")

# API Endpoints

@app.post("/train/upload", response_model=UploadResponseTrain)
async def upload_document(file: UploadFile = File(...)):
    """Upload and process document"""
    try:
        print(f"Uploading file: {file.filename}")
        
        # Extract text content
        text_content = await extract_text_from_file_train(file)
        
        # Chunk the content
        chunks = chunk_text_train(text_content)
        
        # Store document info
        doc_info = Document(
            filename=file.filename,
            chunk_ids=[f"{file.filename}_chunk_{i}" for i in range(len(chunks))],
            total_chunks=len(chunks),
            upload_date=datetime.now(),
            file_size=len(text_content),
            file_type=file.content_type or "unknown",
            extractedTopics=[],
            keyFeatures=[],
            documentType=DocumentType.general,
            extractedHeadings=[]
        )
        
        documents_db[file.filename] = doc_info
        document_chunks[file.filename] = chunks
        document_content[file.filename] = text_content
        
        # Save file to disk
        file_path = UPLOAD_DIR / file.filename
        async with aiofiles.open(file_path, 'wb') as f:
            file.file.seek(0)
            content = await file.read()
            await f.write(content)
        
        print(f"Upload successful: {file.filename}, {len(chunks)} chunks")
        
        return UploadResponseTrain(
            filename=file.filename,
            chunks_added=len(chunks),
            total_chunks=len(chunks)
        )
    
    except Exception as e:
        print(f"Upload error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")

@app.get("/train/documents")
async def get_documents():
    """Get list of uploaded documents with analysis data"""
    return [
        {
            "filename": doc.filename,
            "chunk_ids": doc.chunk_ids,
            "total_chunks": doc.total_chunks,
            "extractedTopics": doc.extractedTopics,
            "keyFeatures": doc.keyFeatures,
            "documentType": doc.documentType.value,
            "extractedHeadings": doc.extractedHeadings
        }
        for doc in documents_db.values()
    ]

@app.post("/train/analyze-document", response_model=DocumentAnalysis)
async def analyze_document(request: AnalyzeDocumentRequest):
    """Analyze document using Groq LLM"""
    print(f"Analyzing document: {request.filename}")
    
    if request.filename not in document_content:
        raise HTTPException(status_code=404, detail="Document not found")
    
    content = document_content[request.filename]
    
    system_prompt = """You are a document analysis expert. Analyze the provided document and extract key information.
    Return your response as a JSON object with the following structure:
    {
        "extractedTopics": ["topic1", "topic2", ...],
        "keyFeatures": ["feature1", "feature2", ...],
        "documentType": "proposal|technical|presentation|general",
        "extractedHeadings": [
            {
                "section": "section_name",
                "title": "heading_title", 
                "content_summary": "brief summary"
            }
        ]
    }"""
    
    prompt = f"""Analyze this document and extract key information:

Document Content:
{content[:5000]}...

Focus on:
1. Main topics and themes (extractedTopics) - maximum 5 items
2. Key features, products, or capabilities mentioned (keyFeatures) - maximum 5 items
3. Document type classification (proposal, technical, presentation, or general)
4. Section headings and their summaries - maximum 3 items

Return only the JSON response."""
    
    try:
        response = await call_groq_llm(prompt, system_prompt, max_tokens=2000)
        
        # Parse LLM response as JSON
        analysis_data = parse_json_from_llm_response(response)
        
        # Update the document in storage with analysis results
        if request.filename in documents_db:
            documents_db[request.filename].extractedTopics = analysis_data.get("extractedTopics", [])
            documents_db[request.filename].keyFeatures = analysis_data.get("keyFeatures", [])
            documents_db[request.filename].documentType = DocumentType(analysis_data.get("documentType", "general"))
            documents_db[request.filename].extractedHeadings = [
                DocumentHeading(**heading) for heading in analysis_data.get("extractedHeadings", [])
            ]
        
        print(f"Analysis complete for {request.filename}")
        return DocumentAnalysis(**analysis_data)
    
    except Exception as e:
        print(f"Analysis error: {str(e)}")
        # Fallback if analysis fails
        return DocumentAnalysis(
            extractedTopics=["Document analysis pending"],
            keyFeatures=["Features extraction pending"],
            documentType=DocumentType.general,
            extractedHeadings=[]
        )

@app.post("/train/compare-answers", response_model=CompareResponse)
async def compare_answers(request: CompareAnswersRequest):
    """Compare user answer with ideal answer using Groq LLM - IMPROVED SCORING SYSTEM"""
    print(f"Comparing answers for question: {request.original_question[:50]}...")
    
    system_prompt = """You are an expert sales trainer and evaluator. Your job is to fairly assess sales professionals' knowledge and communication skills.

SCORING GUIDELINES (Use the full 0-10 range strategically):
- Score 9-10: Answer demonstrates excellent understanding, covers nearly all key points (80%+), uses specific examples, shows confident knowledge
- Score 7-8: Answer shows good understanding, covers most important points (60-79%), demonstrates solid knowledge with minor gaps
- Score 5-6: Answer shows basic understanding, covers some key points (40-59%), demonstrates effort but missing important details
- Score 3-4: Answer shows limited understanding, covers few key points (20-39%), basic effort but significant knowledge gaps
- Score 1-2: Answer shows minimal understanding, covers very few points (<20%), demonstrates confusion or major misconceptions
- Score 0: No meaningful content, completely incorrect, nonsensical, or no attempt to answer

EVALUATION CRITERIA:
1. Accuracy: How correct is the information provided?
2. Completeness: How much of the ideal answer is covered?
3. Clarity: How well is the information communicated?
4. Specificity: Use of concrete examples and details from documents
5. Sales relevance: Appropriate for the sales context

Be precise with scoring - use the full range and don't cluster around 6-8. Give 9-10 for truly excellent answers that show 80%+ correctness.

Return your response as a JSON object with this exact structure:
{
    "score": 8,
    "coverage": "75%",
    "key_points_missed": ["point1", "point2"],
    "feedback": "detailed feedback explaining the score",
    "strengths": ["strength1", "strength2"],
    "improvements": ["improvement1", "improvement2"],
    "confidence_level": 85,
    "response_time": response_time_in_seconds
}"""
    
    prompt = f"""Compare these answers for the question: "{request.original_question}"

USER ANSWER:
{request.user_answer}

IDEAL ANSWER:
{request.ideal_answer}

RESPONSE TIME: {request.response_time} seconds

Evaluate using the full 0-10 scoring scale:
1. Calculate accuracy percentage based on correct information vs ideal answer
2. If 80%+ correct content → Score 8-10 (9-10 for excellent presentation)
3. If 60-79% correct → Score 7-8
4. If 40-59% correct → Score 5-6
5. If 20-39% correct → Score 3-4
6. If <20% correct or nonsensical → Score 0-2

Provide specific feedback on:
- What was accurate and well-explained
- What key points were missed
- How to improve for next time
- Communication quality

Return only the JSON response."""
    
    try:
        response = await call_groq_llm(prompt, system_prompt, max_tokens=1500)
        
        # Parse LLM response as JSON
        analysis_data = parse_json_from_llm_response(response)
        analysis_data["response_time"] = request.response_time
        
        print(f"Comparison complete. Score: {analysis_data.get('score', 'N/A')}")
        return CompareResponse(**analysis_data)
    
    except Exception as e:
        print(f"Comparison error: {str(e)}")
        # Fallback analysis
        return CompareResponse(
            score=5,
            coverage="50%",
            key_points_missed=["Analysis in progress"],
            feedback="The AI is processing your response. Your answer shows understanding but could be more detailed.",
            strengths=["Clear communication", "Good effort"],
            improvements=["Add more specific details", "Include concrete examples"],
            confidence_level=60,
            response_time=request.response_time
        )

@app.post("/train/generate-questions-llm", response_model=GenerateQuestionsResponse)
async def generate_questions_llm(request: GenerateQuestionsRequest):
    """Generate EASY and MEDIUM questions using Groq LLM based on documents and persona"""
    print(f"Generating questions for {request.persona} with {len(request.document_filenames)} documents")
    
    # Get content from selected documents
    selected_content = ""
    available_docs = []
    
    for filename in request.document_filenames:
        if filename in document_content:
            # Use more content for better question generation
            selected_content += f"\n\n=== {filename} ===\n{document_content[filename][:3000]}"
            available_docs.append(filename)
    
    if not selected_content:
        raise HTTPException(status_code=400, detail="No valid documents found")
    
    # Build system prompt based on AI mode with enhanced custom instruction handling
    if request.ai_mode == AIMode.custom and request.custom_instructions:
        custom_instruction = f"""

CRITICAL CUSTOM INSTRUCTIONS: {request.custom_instructions}

MANDATORY: You MUST follow these custom instructions strictly. Search the document content for information that directly relates to these instructions. Generate questions ONLY about the topics, themes, or areas mentioned in the custom instructions above.

CUSTOM INSTRUCTION COMPLIANCE:
1. Read the custom instructions carefully
2. Search through ALL document content to find sections that match these instructions
3. Create questions based ONLY on the content that relates to the custom instructions
4. If the custom instructions mention specific topics (like "how to show up for colleagues"), find those exact topics in the documents
5. Ignore any content in the documents that doesn't relate to the custom instructions
6. ALL questions must be directly tied to what the custom instructions are asking for

IMPORTANT: If you cannot find enough content in the documents that matches the custom instructions, generate fewer questions rather than creating questions about unrelated topics."""
    else:
        custom_instruction = ""
    
    if request.ai_mode == AIMode.custom and request.custom_instructions:
        system_prompt = f"""You are an expert sales trainer creating targeted questions based on SPECIFIC CUSTOM INSTRUCTIONS.

CRITICAL PRIORITY: Follow the custom instructions exactly. The user has specified exactly what they want to practice.

CUSTOM INSTRUCTIONS COMPLIANCE:
- ONLY create questions about topics mentioned in the custom instructions
- Search the documents for content that matches the custom instructions
- If custom instructions say "ask about X", then ALL questions must be about X
- Ignore document content that doesn't relate to the custom instructions
- Generate fewer questions if needed to stay on topic

DIFFICULTY GUIDELINES (NO HARD QUESTIONS):
- Easy (60% of questions): Direct facts about the custom instruction topics
- Medium (40% of questions): Simple applications of the custom instruction topics

{custom_instruction}

Return ONLY a JSON object with this structure:
{{
    "questions": [
        {{
            "question": "question directly related to custom instructions",
            "difficulty_level": "Easy|Medium",
            "focus_area": "area from custom instructions",
            "document_references": ["doc1.pdf"],
            "question_id": "unique_id"
        }}
    ]
}}"""
    else:
        system_prompt = f"""You are an expert sales trainer creating practical questions for {request.persona} persona.

DIFFICULTY GUIDELINES (NO HARD QUESTIONS):
- Easy (60% of questions): Direct facts from documents, basic "what is" questions, obvious benefits
- Medium (40% of questions): Simple applications, straightforward comparisons, basic problem-solving

Focus areas for {request.persona}:
- Technical Lead: Basic architecture concepts, simple integrations, clear specifications, implementation basics
- Business Manager: Clear ROI, obvious use cases, simple timelines, basic advantages, cost benefits
- C-Suite Executive: Straightforward impact, simple scalability, basic risk factors, business value

QUESTION CHARACTERISTICS:
- Questions must be answerable using information directly from the provided documents
- Focus on practical sales scenarios the persona would actually encounter
- Use clear, professional language appropriate for sales conversations
- Avoid trick questions, complex technical jargon, or scenarios requiring external knowledge
- Ensure questions test document knowledge, not general industry expertise

Return ONLY a JSON object with this structure:
{{
    "questions": [
        {{
            "question": "clear, professional question text",
            "difficulty_level": "Easy|Medium",
            "focus_area": "specific focus area",
            "document_references": ["doc1.pdf"],
            "question_id": "unique_id"
        }}
    ]
}}"""
    
    objective_context = f"Meeting Objective: {request.objective}\n\n" if request.objective else ""
    
    # Generate more questions initially to allow for selection
    target_questions = min(request.max_questions + 5, 20)  # Generate a few extra
    
    if request.ai_mode == AIMode.custom and request.custom_instructions:
        prompt = f"""{objective_context}CRITICAL: You must follow the custom instructions exactly. The user wants questions about: "{request.custom_instructions}"

Search through these documents and find content that relates to the custom instructions:

{selected_content}

Generate {target_questions} questions for {request.persona} that are:

1. DIRECTLY related to the custom instructions: "{request.custom_instructions}"
2. Based ONLY on document content that matches the custom instructions
3. Answerable from the documents
4. Appropriate for {request.persona} persona
5. Mix of Easy (60%) and Medium (40%) difficulty levels

CRITICAL RULE: If the custom instructions mention specific topics (like "showing up for colleagues"), ALL questions must be about those exact topics found in the documents. Do NOT create questions about other document content.

If you cannot find enough relevant content in the documents that matches the custom instructions, generate fewer questions rather than going off-topic.

Return only the JSON response with questions that match the custom instructions."""
    else:
        prompt = f"""{objective_context}Generate {target_questions} practical sales questions for {request.persona} based on these documents:

{selected_content}

Create questions that:
1. Are directly answerable from the document content (look for specific facts, features, benefits)
2. Focus on information a {request.persona} would need to know in real sales situations
3. Test understanding of key concepts without requiring deep technical expertise
4. Use professional language appropriate for client meetings
5. Cover different aspects of the documents (features, benefits, implementation, etc.)
6. Mix Easy (60%) and Medium (40%) difficulty levels
7. Are practical for actual sales conversations

PRIORITY: All questions must be answerable using the provided document content. Do not create questions requiring external knowledge.

Return only the JSON response with the questions array."""
    
    try:
        response = await call_groq_llm(prompt, system_prompt, max_tokens=4000)
        
        # Parse LLM response as JSON
        questions_data = parse_json_from_llm_response(response)
        
        # Ensure question_ids are unique and limit to requested amount
        questions = questions_data.get("questions", [])
        for i, q in enumerate(questions):
            if "question_id" not in q or not q["question_id"]:
                q["question_id"] = f"q_{uuid.uuid4().hex[:8]}"
        
        # Limit to requested number of questions
        limited_questions = questions[:request.max_questions]
        total_available = len(questions)
        
        print(f"Generated {len(limited_questions)} questions out of {total_available} available")
        
        return GenerateQuestionsResponse(
            questions=[GeneratedQuestion(**q) for q in limited_questions],
            status="success",
            document_count=len(available_docs),
            persona=request.persona.value,
            total_available=total_available
        )
    
    except Exception as e:
        print(f"Question generation error: {str(e)}")
        # Improved fallback questions
        fallback_questions = [
            GeneratedQuestion(
                question=f"What are the main benefits of our solution for a {request.persona}?",
                difficulty_level=DifficultyLevel.easy,
                focus_area="Solution Benefits",
                document_references=available_docs,
                question_id=f"fallback_{uuid.uuid4().hex[:8]}"
            ),
            GeneratedQuestion(
                question=f"How would you explain our solution's value proposition to a client?",
                difficulty_level=DifficultyLevel.medium,
                focus_area="Value Proposition",
                document_references=available_docs,
                question_id=f"fallback_{uuid.uuid4().hex[:8]}"
            ),
            GeneratedQuestion(
                question=f"What key features should you highlight when presenting to a {request.persona}?",
                difficulty_level=DifficultyLevel.easy,
                focus_area="Key Features",
                document_references=available_docs,
                question_id=f"fallback_{uuid.uuid4().hex[:8]}"
            )
        ]
        
        return GenerateQuestionsResponse(
            questions=fallback_questions,
            status="fallback",
            document_count=len(available_docs),
            persona=request.persona.value,
            total_available=len(fallback_questions)
        )

@app.post("/train/ask", response_model=IdealAnswerResponse)
async def ask_question(request: AskRequestTrain):
    """Get ideal answer for a question using available documents - CONDENSED BULLET POINTS FORMAT"""
    print(f"Getting ideal answer for: {request.question[:50]}...")
    
    # Find relevant content from all documents
    relevant_content = ""
    sources = []
    
    for filename, content in document_content.items():
        # Simple relevance check
        if any(word.lower() in content.lower() for word in request.question.split()):
            relevant_content += f"\n\n=== {filename} ===\n{content[:1500]}"
            sources.append(Source(filename=filename))
    
    # UPDATED SYSTEM PROMPT FOR CONDENSED BULLET POINTS
    system_prompt = """You are a knowledgeable sales assistant. Provide concise, well-structured answers in bullet point format based on the available documents.

RESPONSE FORMAT REQUIREMENTS:
- Use clear bullet points (•) for main ideas
- Keep each bullet point concise (1-2 sentences max)
- Organize information logically
- Focus on key facts and actionable insights
- Avoid lengthy paragraphs
- Use sub-bullets for supporting details when needed
- Maximum 5-7 main bullet points per answer

EXAMPLE FORMAT:
• Main benefit: [brief description]
• Key feature: [concise explanation]
• Implementation: [short timeline/process]
• Cost consideration: [brief details]
• Next steps: [actionable items]"""
    
    # UPDATED PROMPT FOR CONDENSED FORMAT
    prompt = f"""Question: {request.question}

Available context:
{relevant_content}

Provide a detailed but CONDENSED answer in bullet point format based on the available information.

Requirements:
1. Structure your response using clear bullet points (•)
2. Keep each point concise and focused
3. Cover the most important aspects of the question
4. Use 5-7 main bullet points maximum
5. Include specific details from the documents
6. Make it actionable for sales conversations

Format your response with bullet points, not paragraphs."""
    
    try:
        response = await call_groq_llm(prompt, system_prompt, max_tokens=1500)  
        
        # Generate follow-up questions
        follow_ups = []
        sales_followups = []
        
        if request.include_followups:
            follow_ups = [
                "What are the implementation timelines?",
                "How does this integrate with existing systems?",
                "What are the key success metrics?"
            ]
        
        if request.include_sales_questions:
            sales_followups = [
                "What's your decision-making timeline?",
                "Who else would be involved in this decision?",
                "What's your budget range for this solution?"
            ]
        
        print("Condensed ideal answer generated successfully")
        
        return IdealAnswerResponse(
            answer=response,
            sources=sources,
            follow_up_questions=follow_ups,
            sales_followups=sales_followups
        )
    
    except Exception as e:
        print(f"Ask question error: {str(e)}")
        return IdealAnswerResponse(
            answer="• I apologize, but I'm having trouble generating an ideal answer right now\n• Please try again\n• The system will provide a structured response momentarily",
            sources=sources,
            follow_up_questions=[],
            sales_followups=[]
        )
    
# --- Sentiment Analysis --- #

# Data Models
class TranscriptSegment(BaseModel):
    # ⭐ Make id optional and auto-generate if missing
    id: Optional[int] = None
    start: float
    end: float
    text: str
    language: str
    # ⭐ Make created_at optional since API returns None sometimes
    created_at: Optional[str] = None
    speaker: Optional[str] = None
    absolute_start_time: str
    absolute_end_time: str

class Transcript(BaseModel):
    id: int
    platform: str
    native_meeting_id: str
    constructed_meeting_url: str
    status: str
    start_time: str
    end_time: Optional[str]
    segments: List[TranscriptSegment]

class CriticalAlert(BaseModel):
    id: str
    timestamp: str
    phrase: str
    severity: str  # "negative_high", "negative_medium", "positive_low"
    alert_type: str  # "negative" or "positive" 
    context: str
    speaker: str
    acknowledged: bool = False
    suggestion: str = ""  # 🆕 Now shows directly in alert box, no button needed

class BuyingSignal(BaseModel):
    phrase: str
    timestamp: str
    speaker: str
    signal_type: str
    points: int
    confidence: float

class ActiveObjection(BaseModel):
    id: str
    type: str
    phrase: str
    timestamp: str
    speaker: str
    status: str  # "active" or "resolved"
    confidence: float
    context: str

class ParticipantCard(BaseModel):
    speaker: str
    role: str  # "CEO", "CTO", "Manager", "Unknown"
    status: str  # "champion", "neutral", "skeptical", "blocker"
    status_color: str  # "green", "yellow", "red"
    speaking_percentage: float
    total_words: int
    buying_signals_count: int
    concerns_count: int
    concerns_list: List[str]  # List of actual concern phrases
    action_needed: str  # Clear action for sales rep
    last_activity: str  # Timestamp of last speech

class ConversationHealth(BaseModel):
    overall_score: float  # 0-100
    health_status: str   # "healthy", "concerning", "critical"
    risk_factors: List[str]  # List of risk indicators
    positive_indicators: List[str]  # List of good signs
    recommendation: str  # What to do next
    trend: str  # "improving", "declining", "stable"

# 🆕 NEW: Engagement Score Model
class ParticipantEngagement(BaseModel):
    speaker: str
    speaking_time_seconds: float
    speaking_percentage: float
    total_words: int
    segment_count: int

# 🆕 NEW: MEDPIC QnA Model
class MedpicQnA(BaseModel):
    question: str
    answer: str
    timestamp: str
    speakers: List[str]  # Who was involved in this Q&A

# 🆕 MODIFIED: MEDPIC Progress Model
class MedpicProgress(BaseModel):
    metrics: bool
    economic_buyer: bool
    decision_criteria: bool
    decision_process: bool
    identify_pain: bool
    champion: bool
    # Add Q&A details for each category
    metrics_qna: Optional[MedpicQnA] = None
    economic_buyer_qna: Optional[MedpicQnA] = None
    decision_criteria_qna: Optional[MedpicQnA] = None
    decision_process_qna: Optional[MedpicQnA] = None
    identify_pain_qna: Optional[MedpicQnA] = None
    champion_qna: Optional[MedpicQnA] = None

class SentimentAnalysisResponse(BaseModel):
    critical_alerts: List[CriticalAlert]
    buying_signals: Dict[str, Any]
    participant_cards: List[ParticipantCard]  # 🆕 NEW - replaces active_objections
    conversation_health: ConversationHealth   # 🆕 NEW - overall health score
    engagement_scores: List[ParticipantEngagement]
    medpic_progress: MedpicProgress
    last_updated: str

ROLE_KEYWORDS = {
    "ceo": ["ceo", "chief executive", "president", "founder"],
    "cto": ["cto", "chief technology", "tech lead", "technical director"],
    "cfo": ["cfo", "chief financial", "finance director", "controller"],
    "manager": ["manager", "director", "head of", "vp", "vice president"],
    "procurement": ["procurement", "purchasing", "buyer", "sourcing"],
    # Add more as needed
}

# Configuration - You can make this configurable via environment variables
CRITICAL_TRIGGERS = {
    # ⭐ RED ALERTS (Bad/Negative)
    "negative_high": [
        r"\b(end the call|not interested|waste of time|wrong solution|competitor)\b",
        r"\b(cancel|terminate|stop|abort)\b.*\b(meeting|call|demo)\b",
        r"\b(completely wrong|totally off|way off base)\b"
    ],
    "negative_medium": [
        r"\b(too expensive|can't afford|over budget|price is high)\b",
        r"\b(need to think|think about it|discuss internally|talk to team)\b",
        r"\b(not the right fit|doesn't match|not what we need)\b",
        r"\b(concerns about|worried about|hesitant)\b"
    ],
    # ⭐ GREEN ALERTS (Good/Positive)
    "positive_low": [
        r"\b(when do we start|how long does it take|what's the timeline)\b",
        r"\b(more information|additional details|want to know more)\b",
        r"\b(tell me more|sounds interesting|looks good)\b",
        r"\b(next steps|move forward|how do we proceed)\b"
    ]
}

# 🔧 FIXED: Buying Signal Patterns
BUYING_SIGNAL_PATTERNS = {
    "pricing": {
        "patterns": [
            r"\b(pricing for \d+|cost for \d+ users|price for \d+ licenses)\b",
            r"\b(what would it cost|how much for|pricing structure)\b",
            r"\b(budget allocation|budget planning|cost breakdown)\b",
            r"\b(what does it cost|how much does it cost|pricing options)\b",
            r"\b(cost per user|monthly cost|annual cost|subscription cost)\b"
        ],
        "points": 15
    },
    "timeline": {
        "patterns": [
            r"\b(implementation timeline|rollout schedule|go live date)\b",
            r"\b(when can we start|start date|launch timeline)\b",
            r"\b(how quickly|how fast|how soon)\b.*\b(implement|deploy|launch)\b",
            r"\b(timeline for|timeframe|schedule for implementation)\b",
            r"\b(how long does it take|implementation time|setup time)\b"
        ],
        "points": 20
    },
    "decision_making": {
        "patterns": [
            r"\b(next steps|move forward|proceed with|ready to)\b",
            r"\b(sign the contract|close the deal|finalize)\b",
            r"\b(approve|approval|sign off|green light)\b",
            r"\b(make a decision|decide|decision time)\b",
            r"\b(let's do it|let's go ahead|sounds good)\b"
        ],
        "points": 25
    },
    "features": {
        "patterns": [
            r"\b(love this feature|exactly what we need|perfect solution)\b",
            r"\b(this solves|addresses our|meets our needs)\b",
            r"\b(integration capabilities|API access|customization)\b",
            r"\b(this is great|this works well|impressive)\b",
            r"\b(feature set|functionality|capabilities)\b"
        ],
        "points": 10
    },
    "team_expansion": {
        "patterns": [
            r"\b(add more users|expand to team|scale up)\b",
            r"\b(enterprise plan|additional licenses|more seats)\b",
            r"\b(team size|number of users|user count)\b",
            r"\b(company wide|organization wide|all departments)\b"
        ],
        "points": 18
    }
}

# 🆕 IMPROVED: MEDPIC Detection Patterns
MEDPIC_PATTERNS = {
    "metrics": {
        "question_patterns": [
            r"\b(what.*metrics|how.*measure|roi|return on investment)\b",
            r"\b(performance.*indicators|kpi|success.*metrics)\b",
            r"\b(cost.*savings|revenue.*increase|efficiency.*gains)\b",
            r"\b(how.*track|measure.*success|quantify.*benefits)\b"
        ],
        "answer_patterns": [
            r"\b(\d+%|\d+ percent|increase.*\d+|decrease.*\d+)\b",
            r"\b(save.*\$|cost.*\$|revenue.*\$|profit.*\$)\b",
            r"\b(improved.*by|increased.*by|reduced.*by)\b",
            r"\b(metrics.*show|data.*indicates|results.*demonstrate)\b"
        ]
    },
    "economic_buyer": {
        "question_patterns": [
            r"\b(who.*approves.*budget|who.*makes.*financial|budget.*authority)\b",
            r"\b(who.*signs.*contract|who.*final.*decision|approval.*process)\b",
            r"\b(decision.*maker|budget.*holder|financial.*authority)\b"
        ],
        "answer_patterns": [
            r"\b(ceo|cfo|vp|director|manager.*approves)\b",
            r"\b(I.*approve|I.*decide|my.*budget|my.*authority)\b",
            r"\b(board.*approves|committee.*decides|team.*approves)\b"
        ]
    },
    "decision_criteria": {
        "question_patterns": [
            r"\b(what.*requirements|what.*criteria|what.*features)\b",
            r"\b(what.*important|what.*priorities|what.*must.*have)\b",
            r"\b(evaluation.*criteria|selection.*criteria)\b"
        ],
        "answer_patterns": [
            r"\b(need.*to|must.*have|require|important.*that)\b",
            r"\b(criteria.*include|requirements.*are|priorities.*are)\b",
            r"\b(security|integration|scalability|performance)\b"
        ]
    },
    "decision_process": {
        "question_patterns": [
            r"\b(decision.*process|how.*decide|approval.*process)\b",
            r"\b(timeline.*decision|when.*decide|steps.*approval)\b",
            r"\b(who.*involved|process.*looks.*like)\b"
        ],
        "answer_patterns": [
            r"\b(process.*involves|steps.*are|first.*we|then.*we)\b",
            r"\b(timeline.*is|takes.*weeks|takes.*months)\b",
            r"\b(committee.*reviews|team.*evaluates|board.*approves)\b"
        ]
    },
    "identify_pain": {
        "question_patterns": [
            r"\b(what.*problem|what.*challenge|what.*pain)\b",
            r"\b(current.*issues|problems.*with|challenges.*face)\b",
            r"\b(why.*need|what.*driving|pain.*points)\b"
        ],
        "answer_patterns": [
            r"\b(problem.*is|challenge.*is|issue.*with)\b",
            r"\b(currently.*struggling|difficult.*to|hard.*to)\b",
            r"\b(pain.*point|bottleneck|inefficient|manual)\b"
        ]
    },
    "champion": {
        "question_patterns": [
            r"\b(who.*supports|who.*advocates|internal.*support)\b",
            r"\b(who.*likes.*this|who.*excited|who.*champion)\b",
            r"\b(internal.*buy.*in|team.*support)\b"
        ],
        "answer_patterns": [
            r"\b(I.*support|I.*like|I.*excited|I.*champion)\b",
            r"\b(team.*loves|team.*supports|everyone.*likes)\b",
            r"\b(strong.*support|full.*buy.*in|enthusiastic)\b"
        ]
    }
}

POSITIVE_WORDS = [
    "excellent", "perfect", "amazing", "love", "great", "fantastic", "wonderful",
    "exactly", "definitely", "absolutely", "yes", "agree", "correct", "right",
    "good", "nice", "awesome", "outstanding", "impressive", "solid", "strong"
]

NEGATIVE_WORDS = [
    "terrible", "awful", "hate", "horrible", "bad", "wrong", "no", "never",
    "impossible", "difficult", "problem", "issue", "concern", "worry", "doubt",
    "confused", "unclear", "complicated", "expensive", "costly", "slow"
]

ALERT_SUGGESTIONS = {
    "negative_high": [
        "💡 **Pause and Listen**: Let them express their concerns fully before responding",
        "🔄 **Redirect Focus**: Ask what specific aspects aren't working for them",
        "🤝 **Find Common Ground**: Identify shared goals or pain points",
        "⏰ **Schedule Follow-up**: Suggest continuing the conversation when they're ready"
    ],
    "negative_medium": [
        "💰 **Address Budget**: Present ROI calculations and payment options",
        "👥 **Involve Decision Makers**: Ask who else should be part of the conversation",
        "📊 **Show Value**: Provide case studies and success stories",
        "🎯 **Customize Solution**: Adjust the proposal to fit their specific needs"
    ],
    "positive_low": [
        "🚀 **Seize Momentum**: Provide detailed implementation timeline",
        "📋 **Share Resources**: Send relevant documentation and materials",
        "📅 **Schedule Next Steps**: Book follow-up meetings or demos",
        "🎯 **Close on Interest**: Ask for specific commitments or next actions"
    ]
}

class SentimentAnalyzer:
    def __init__(self):
        self.alert_counter = 0
        self.objection_counter = 0
        self.segment_id_counter = 0
        self.recent_alerts = []
        self.participant_history = {}  # Track participant data over time
        self.medpic_qna_tracker = {}  # Track Q&A for MEDPIC
        
    def _is_duplicate_alert(self, phrase: str, speaker: str, timestamp: str) -> bool:
        """Check if similar alert was sent in the past 3 minutes"""
        try:
            current_time = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            three_minutes_ago = current_time - timedelta(minutes=3)
            
            # Clean up old alerts (older than 3 minutes)
            self.recent_alerts = [
                alert for alert in self.recent_alerts 
                if datetime.fromisoformat(alert['timestamp'].replace('Z', '+00:00')) > three_minutes_ago
            ]
            
            # Check for duplicates
            for recent_alert in self.recent_alerts:
                if (recent_alert['phrase'].lower() == phrase.lower() and 
                    recent_alert['speaker'] == speaker):
                    return True
            
            return False
            
        except ValueError:
            # If timestamp parsing fails, use simple approach
            return any(
                alert['phrase'].lower() == phrase.lower() and alert['speaker'] == speaker 
                for alert in self.recent_alerts[-10:]  # Check last 10 alerts as fallback
            )
        
    async def get_transcript_data(self, platform: str, meeting_id: str) -> Transcript:
        """Fetch transcript data from the existing endpoint"""
        try:
            # Get the API key from environment variables
            api_key = os.getenv("VEXA_API_KEY")
            if not api_key:
                logger.error("VEXA_API_KEY environment variable not set.")
                raise HTTPException(status_code=500, detail="API key is not configured on the server.")

            headers = {
                "X-API-Key": api_key  # <-- Add the authentication header
            }
            async with httpx.AsyncClient() as client:
                response = await client.get(f"https://sales-assistant-service-822359826336.asia-south1.run.app/vexa/transcripts/{platform}/{meeting_id}",
                headers=headers)

                if response.status_code == 200:
                    data = response.json()
                    
                    # ⭐ Fix segments that don't have IDs or created_at
                    if 'segments' in data:
                        for i, segment in enumerate(data['segments']):
                            if 'id' not in segment or segment['id'] is None:
                                segment['id'] = i + 1  # Auto-generate ID
                            if 'created_at' not in segment or segment['created_at'] is None:
                                segment['created_at'] = segment.get('absolute_start_time', '')
                    
                    return Transcript(**data)
                else:
                    logger.error(f"Failed to fetch transcript: {response.status_code}")
                    raise HTTPException(status_code=response.status_code, detail="Failed to fetch transcript")
        except Exception as e:
            logger.error(f"Error fetching transcript: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Error fetching transcript: {str(e)}")

    def analyze_critical_alerts(self, segments: List[TranscriptSegment]) -> List[CriticalAlert]:
        """Analyze transcript for critical alert triggers"""
        alerts = []
        
        for segment in segments:
            text = segment.text.lower()
            
            # Skip AI bot messages
            if segment.speaker and 'spiked' in segment.speaker.lower():
                continue
                
            for severity, patterns in CRITICAL_TRIGGERS.items():
                for pattern in patterns:
                    matches = re.finditer(pattern, text, re.IGNORECASE)
                    for match in matches:
                        phrase = match.group()
                        speaker = segment.speaker or "Unknown"
                        timestamp = segment.absolute_start_time
                        
                        # 🆕 NEW: Check for duplicate alerts in past 3 minutes
                        if self._is_duplicate_alert(phrase, speaker, timestamp):
                            logger.info(f"Skipping duplicate alert: '{phrase}' from {speaker}")
                            continue
                        
                        self.alert_counter += 1
                        
                        # Determine alert type and get suggestion
                        if "negative" in severity:
                            alert_type = "negative"
                        else:
                            alert_type = "positive"
                        
                        # Get random suggestion for this severity level
                        import random
                        suggestions = ALERT_SUGGESTIONS.get(severity, ["Consider your response carefully"])
                        suggestion = random.choice(suggestions)
                        
                        # Get context (surrounding text)
                        start_idx = max(0, match.start() - 50)
                        end_idx = min(len(text), match.end() + 50)
                        context = text[start_idx:end_idx]
                        
                        alert = CriticalAlert(
                            id=f"alert_{self.alert_counter}",
                            timestamp=timestamp,
                            phrase=phrase,
                            severity=severity,
                            alert_type=alert_type,
                            context=context,
                            speaker=speaker,
                            suggestion=suggestion  # 🆕 NEW: Suggestion now included directly
                        )
                        alerts.append(alert)
                        
                        # 🆕 NEW: Add to recent alerts tracking
                        self.recent_alerts.append({
                            'phrase': phrase,
                            'speaker': speaker,
                            'timestamp': timestamp
                        })
        
        # Remove duplicates and sort by timestamp
        unique_alerts = []
        seen_phrases = set()
        for alert in alerts:
            key = f"{alert.phrase}_{alert.timestamp}_{alert.speaker}"
            if key not in seen_phrases:
                seen_phrases.add(key)
                unique_alerts.append(alert)
                
        return sorted(unique_alerts, key=lambda x: x.timestamp, reverse=True)

    def analyze_buying_signals(self, segments: List[TranscriptSegment]) -> Dict[str, Any]:
        """🔧 FIXED: Analyze transcript for buying signals"""
        signals = []
        signals_by_type = defaultdict(int)
        total_score = 0
        
        for segment in segments:
            text = segment.text.lower()
            
            # Skip AI bot messages
            if segment.speaker and 'spiked' in segment.speaker.lower():
                continue
                
            for signal_type, config in BUYING_SIGNAL_PATTERNS.items():
                for pattern in config["patterns"]:
                    matches = re.finditer(pattern, text, re.IGNORECASE)
                    for match in matches:
                        confidence = 0.8  # Base confidence
                        
                        # Increase confidence if multiple buying signals in same segment
                        buying_signal_words = ['pricing', 'timeline', 'next steps', 'implement', 'start', 'cost', 'when', 'how much']
                        matching_words = sum(1 for word in buying_signal_words if word in text)
                        if matching_words > 1:
                            confidence = min(0.95, confidence + 0.1)
                        
                        signal = BuyingSignal(
                            phrase=match.group(),
                            timestamp=segment.absolute_start_time,
                            speaker=segment.speaker or "Unknown",
                            signal_type=signal_type,
                            points=config["points"],
                            confidence=confidence
                        )
                        signals.append(signal)
                        signals_by_type[signal_type] += config["points"]
                        total_score += config["points"]
        
        # ⭐ FIX: Use timezone-aware datetime
        now = datetime.now(timezone.utc)
        last_10_min = now - timedelta(minutes=10)
        prev_10_min = now - timedelta(minutes=20)
        
        try:
            recent_signals = [s for s in signals if datetime.fromisoformat(s.timestamp.replace('Z', '+00:00')) > last_10_min]
            previous_signals = [s for s in signals if prev_10_min < datetime.fromisoformat(s.timestamp.replace('Z', '+00:00')) <= last_10_min]
        except ValueError:
            # Fallback if timestamp parsing fails
            recent_signals = signals[-5:] if len(signals) > 5 else signals
            previous_signals = signals[-10:-5] if len(signals) > 10 else []
        
        recent_score = sum(s.points for s in recent_signals)
        previous_score = sum(s.points for s in previous_signals)
        
        if previous_score == 0:
            trend = "neutral" if recent_score == 0 else "increasing"
        else:
            trend = "increasing" if recent_score > previous_score else "decreasing" if recent_score < previous_score else "stable"
        
        return {
            "total_score": total_score,
            "signals_by_type": dict(signals_by_type),
            "trend": trend,
            "recent_signals": [s.dict() for s in signals[-5:]],  # Last 5 signals
            "signal_count": len(signals)
        }

    def detect_participant_role(self, speaker: str, segments: List[TranscriptSegment]) -> str:
        """Detect participant role based on name and speech patterns"""
        if not speaker or speaker == "Unknown":
            return "Unknown"
        
        speaker_lower = speaker.lower()
        
        # Check for role keywords in speaker name or their speech
        speaker_segments = [s for s in segments if s.speaker == speaker]
        combined_text = " ".join([s.text.lower() for s in speaker_segments])
        
        for role, keywords in ROLE_KEYWORDS.items():
            if any(keyword in speaker_lower for keyword in keywords):
                return role.upper()
            if any(keyword in combined_text for keyword in keywords):
                return role.upper()
        
        # Default role detection based on speech patterns
        if len(speaker_segments) > 20:  # Very active speaker
            return "DECISION_MAKER"
        elif any(word in combined_text for word in ["technical", "integration", "system", "api"]):
            return "TECHNICAL"
        elif any(word in combined_text for word in ["budget", "cost", "price", "financial"]):
            return "FINANCIAL"
        else:
            return "STAKEHOLDER"

    def analyze_participant_sentiment(self, speaker: str, segments: List[TranscriptSegment]) -> Dict[str, Any]:
        """Analyze individual participant sentiment and concerns"""
        speaker_segments = [s for s in segments if s.speaker == speaker]
        
        if not speaker_segments:
            return {
                "sentiment_score": 0,
                "buying_signals": 0,
                "concerns": [],
                "last_activity": "",
                "dominant_sentiment": "neutral"
            }
        
        # Calculate sentiment metrics
        buying_signals = 0
        concerns = []
        sentiment_score = 0
        
        for segment in speaker_segments:
            text = segment.text.lower()
            
            # Check for buying signals
            for signal_type, config in BUYING_SIGNAL_PATTERNS.items():
                for pattern in config["patterns"]:
                    if re.search(pattern, text, re.IGNORECASE):
                        buying_signals += 1
            
            # Check for concerns/objections (using negative triggers)
            for severity, patterns in CRITICAL_TRIGGERS.items():
                if "negative" in severity:
                    for pattern in patterns:
                        matches = re.findall(pattern, text, re.IGNORECASE)
                        for match in matches:
                            concerns.append(match)
            
            # Simple sentiment scoring
            positive_words = sum(1 for word in POSITIVE_WORDS if word in text)
            negative_words = sum(1 for word in NEGATIVE_WORDS if word in text)
            sentiment_score += (positive_words - negative_words)
        
        # Determine dominant sentiment
        if sentiment_score > 2:
            dominant_sentiment = "positive"
        elif sentiment_score < -2:
            dominant_sentiment = "negative"
        else:
            dominant_sentiment = "neutral"
        
        return {
            "sentiment_score": sentiment_score,
            "buying_signals": buying_signals,
            "concerns": list(set(concerns))[:3],  # Top 3 unique concerns
            "last_activity": speaker_segments[-1].absolute_start_time if speaker_segments else "",
            "dominant_sentiment": dominant_sentiment
        }

    def analyze_participant_cards(self, segments: List[TranscriptSegment]) -> List[ParticipantCard]:
        """Generate participant status cards"""
        # Get engagement scores first
        engagement_scores = self.analyze_engagement_scores(segments)
        
        participant_cards = []
        
        for engagement in engagement_scores:
            speaker = engagement.speaker
            
            # Skip AI bot
            if 'spiked' in speaker.lower():
                continue
            
            # Detect role
            role = self.detect_participant_role(speaker, segments)
            
            # Analyze sentiment
            sentiment_data = self.analyze_participant_sentiment(speaker, segments)
            
            # Determine status and color
            concerns_count = len(sentiment_data["concerns"])
            buying_signals_count = sentiment_data["buying_signals"]
            speaking_percentage = engagement.speaking_percentage
            
            # Status logic
            if buying_signals_count >= 2 and concerns_count == 0 and speaking_percentage > 15:
                status = "champion"
                status_color = "green"
                action_needed = "Keep engaging - they're your advocate!"
            elif concerns_count >= 2 or speaking_percentage < 10:
                status = "blocker" if concerns_count >= 3 else "skeptical"
                status_color = "red"
                if speaking_percentage < 10:
                    action_needed = f"Get them talking - only {speaking_percentage:.1f}% engagement"
                else:
                    action_needed = f"Address their concerns: {', '.join(sentiment_data['concerns'][:2])}"
            elif concerns_count == 1 or (speaking_percentage < 20 and buying_signals_count == 0):
                status = "neutral"
                status_color = "yellow"
                action_needed = "Need to engage more - unclear position"
            else:
                status = "positive"
                status_color = "green"
                action_needed = "Maintain momentum"
            
            participant_card = ParticipantCard(
                speaker=speaker,
                role=role,
                status=status,
                status_color=status_color,
                speaking_percentage=speaking_percentage,
                total_words=engagement.total_words,
                buying_signals_count=buying_signals_count,
                concerns_count=concerns_count,
                concerns_list=sentiment_data["concerns"],
                action_needed=action_needed,
                last_activity=sentiment_data["last_activity"]
            )
            
            participant_cards.append(participant_card)
        
        # Sort by risk level (red first, then yellow, then green)
        color_priority = {"red": 0, "yellow": 1, "green": 2}
        participant_cards.sort(key=lambda x: color_priority.get(x.status_color, 3))
        
        return participant_cards

    def analyze_conversation_health(self, segments: List[TranscriptSegment], participant_cards: List[ParticipantCard]) -> ConversationHealth:
        """Analyze overall conversation health"""
        if not segments:
            return ConversationHealth(
                overall_score=50.0,
                health_status="neutral",
                risk_factors=[],
                positive_indicators=[],
                recommendation="Start the conversation",
                trend="stable"
            )
        
        # Calculate health metrics
        risk_factors = []
        positive_indicators = []
        score = 50.0  # Start neutral
        
        # Analyze participant distribution
        red_participants = [p for p in participant_cards if p.status_color == "red"]
        green_participants = [p for p in participant_cards if p.status_color == "green"]
        
        # Risk factors
        if len(red_participants) > len(green_participants):
            risk_factors.append("More skeptical than positive participants")
            score -= 15
        
        if any(p.speaking_percentage < 5 for p in participant_cards):
            risk_factors.append("Key participants not engaging")
            score -= 10
        
        total_concerns = sum(p.concerns_count for p in participant_cards)
        if total_concerns > 3:
            risk_factors.append(f"{total_concerns} concerns raised")
            score -= 10
        
        # Check for decision maker engagement
        decision_makers = [p for p in participant_cards if p.role in ["CEO", "DECISION_MAKER", "MANAGER"]]
        if decision_makers and all(p.speaking_percentage < 15 for p in decision_makers):
            risk_factors.append("Decision makers not actively participating")
            score -= 20
        
        # Positive indicators
        if len(green_participants) > 1:
            positive_indicators.append("Multiple champions identified")
            score += 15
        
        total_buying_signals = sum(p.buying_signals_count for p in participant_cards)
        if total_buying_signals > 2:
            positive_indicators.append(f"{total_buying_signals} buying signals detected")
            score += 10
        
        if any(p.speaking_percentage > 30 for p in participant_cards if p.status_color == "green"):
            positive_indicators.append("Champions are actively engaged")
            score += 10
        
        # Determine health status
        if score >= 70:
            health_status = "healthy"
            recommendation = "Deal progressing well - maintain momentum"
        elif score >= 40:
            health_status = "concerning"
            recommendation = "Address key concerns and engage quiet participants"
        else:
            health_status = "critical"
            recommendation = "Deal at risk - immediate intervention needed"
        
        # Simple trend calculation (would be more sophisticated with historical data)
        recent_segments = segments[-10:] if len(segments) > 10 else segments
        recent_positive = sum(1 for s in recent_segments if any(word in s.text.lower() for word in POSITIVE_WORDS))
        recent_negative = sum(1 for s in recent_segments if any(word in s.text.lower() for word in NEGATIVE_WORDS))
        
        if recent_positive > recent_negative:
            trend = "improving"
        elif recent_negative > recent_positive:
            trend = "declining"
        else:
            trend = "stable"
        
        return ConversationHealth(
            overall_score=round(max(0, min(100, score)), 1),
            health_status=health_status,
            risk_factors=risk_factors,
            positive_indicators=positive_indicators,
            recommendation=recommendation,
            trend=trend
        )

    # 🆕 NEW: Engagement Score Analysis
    def analyze_engagement_scores(self, segments: List[TranscriptSegment]) -> List[ParticipantEngagement]:
        """Analyze speaking time percentage for each participant"""
        if not segments:
            return []
        
        speaker_stats = defaultdict(lambda: {
            'total_time': 0.0,
            'word_count': 0,
            'segment_count': 0
        })
        
        total_meeting_time = 0.0
        
        for segment in segments:
            # Skip AI bot messages
            if segment.speaker and 'spiked' in segment.speaker.lower():
                continue
                
            speaker = segment.speaker or "Unknown"
            segment_duration = segment.end - segment.start
            word_count = len(segment.text.split())
            
            speaker_stats[speaker]['total_time'] += segment_duration
            speaker_stats[speaker]['word_count'] += word_count
            speaker_stats[speaker]['segment_count'] += 1
            total_meeting_time += segment_duration
        
        # Calculate percentages
        engagement_scores = []
        for speaker, stats in speaker_stats.items():
            if total_meeting_time > 0:
                speaking_percentage = (stats['total_time'] / total_meeting_time) * 100
            else:
                speaking_percentage = 0.0
                
            engagement = ParticipantEngagement(
                speaker=speaker,
                speaking_time_seconds=round(stats['total_time'], 2),
                speaking_percentage=round(speaking_percentage, 1),
                total_words=stats['word_count'],
                segment_count=stats['segment_count']
            )
            engagement_scores.append(engagement)
        
        # Sort by speaking percentage (highest first)
        return sorted(engagement_scores, key=lambda x: x.speaking_percentage, reverse=True)

    def _detect_medpic_qna(self, segments: List[TranscriptSegment], category: str) -> Optional[MedpicQnA]:
        """🆕 NEW: Detect proper Q&A for MEDPIC categories"""
        patterns = MEDPIC_PATTERNS.get(category, {})
        question_patterns = patterns.get("question_patterns", [])
        answer_patterns = patterns.get("answer_patterns", [])
        
        # Look for question-answer pairs
        for i, segment in enumerate(segments):
            if segment.speaker and 'spiked' in segment.speaker.lower():
                continue
                
            text = segment.text.lower()
            
            # Check if this segment contains a question
            question_found = False
            for q_pattern in question_patterns:
                if re.search(q_pattern, text, re.IGNORECASE):
                    question_found = True
                    break
            
            if question_found:
                # Look for an answer in the next few segments
                for j in range(i + 1, min(i + 5, len(segments))):  # Check next 4 segments
                    answer_segment = segments[j]
                    if answer_segment.speaker and 'spiked' in answer_segment.speaker.lower():
                        continue
                    
                    # Skip if same speaker (continuing question)
                    if answer_segment.speaker == segment.speaker:
                        continue
                    
                    answer_text = answer_segment.text.lower()
                    
                    # Check if this contains an answer
                    for a_pattern in answer_patterns:
                        if re.search(a_pattern, answer_text, re.IGNORECASE):
                            # Found a proper Q&A pair!
                            return MedpicQnA(
                                question=segment.text[:200] + "..." if len(segment.text) > 200 else segment.text,
                                answer=answer_segment.text[:200] + "..." if len(answer_segment.text) > 200 else answer_segment.text,
                                timestamp=segment.absolute_start_time,
                                speakers=[segment.speaker or "Unknown", answer_segment.speaker or "Unknown"]
                            )
        
        return None

    # 🆕 MODIFIED: MEDPIC Progress Analysis
    def analyze_medpic_progress(self, segments: List[TranscriptSegment]) -> MedpicProgress:
        """🔧 FIXED: Analyze MEDPIC coverage based on proper Q&A pairs"""
        if not segments:
            return MedpicProgress(
                metrics=False,
                economic_buyer=False,
                decision_criteria=False,
                decision_process=False,
                identify_pain=False,
                champion=False
            )
        
        # Detect Q&A for each MEDPIC category
        medpic_data = {}
        
        for category in ["metrics", "economic_buyer", "decision_criteria", "decision_process", "identify_pain", "champion"]:
            qna = self._detect_medpic_qna(segments, category)
            medpic_data[category] = qna is not None
            medpic_data[f"{category}_qna"] = qna
        
        return MedpicProgress(
            metrics=medpic_data["metrics"],
            economic_buyer=medpic_data["economic_buyer"],
            decision_criteria=medpic_data["decision_criteria"],
            decision_process=medpic_data["decision_process"],
            identify_pain=medpic_data["identify_pain"],
            champion=medpic_data["champion"],
            metrics_qna=medpic_data["metrics_qna"],
            economic_buyer_qna=medpic_data["economic_buyer_qna"],
            decision_criteria_qna=medpic_data["decision_criteria_qna"],
            decision_process_qna=medpic_data["decision_process_qna"],
            identify_pain_qna=medpic_data["identify_pain_qna"],
            champion_qna=medpic_data["champion_qna"]
        )


# Initialize analyzer
analyzer = SentimentAnalyzer()
acknowledged_alerts = set()

@app.get("/sentiment/analysis/{platform}/{meeting_id}", response_model=SentimentAnalysisResponse, tags=["Sentiment Analysis"])
async def get_sentiment_analysis(platform: str, meeting_id: str):
    """
    Get comprehensive sentiment analysis for a meeting
    
    This endpoint analyzes the real-time transcript and provides:
    - Critical alerts for concerning phrases
    - Buying signals with scoring
    - Participant status cards with individual sentiment
    - Overall conversation health score
    - Engagement scores showing % speaking time per participant
    - MEDPIC progress tracking with Q&A pairs
    """
    try:
        # Get transcript data
        transcript_data = await analyzer.get_transcript_data(platform, meeting_id)
        
        if not transcript_data.segments:
            logger.warning(f"No transcript segments found for {platform}/{meeting_id}")
            return SentimentAnalysisResponse(
                critical_alerts=[],
                buying_signals={"total_score": 0, "signals_by_type": {}, "trend": "neutral", "recent_signals": [], "signal_count": 0},
                participant_cards=[],
                conversation_health=ConversationHealth(
                    overall_score=50.0, health_status="neutral", risk_factors=[], 
                    positive_indicators=[], recommendation="Start the conversation", trend="stable"
                ),
                engagement_scores=[],
                medpic_progress=MedpicProgress(
                    metrics=False, economic_buyer=False, decision_criteria=False,
                    decision_process=False, identify_pain=False, champion=False
                ),
                last_updated=datetime.now().isoformat()
            )
        
        # Run all analyses
        logger.info(f"Analyzing {len(transcript_data.segments)} segments for {platform}/{meeting_id}")
        
        critical_alerts = analyzer.analyze_critical_alerts(transcript_data.segments)
        buying_signals = analyzer.analyze_buying_signals(transcript_data.segments)
        participant_cards = analyzer.analyze_participant_cards(transcript_data.segments)
        conversation_health = analyzer.analyze_conversation_health(transcript_data.segments, participant_cards)
        engagement_scores = analyzer.analyze_engagement_scores(transcript_data.segments)
        medpic_progress = analyzer.analyze_medpic_progress(transcript_data.segments)
        
        logger.info(f"Analysis complete: {len(critical_alerts)} alerts, {buying_signals['signal_count']} signals, {len(participant_cards)} participants")
        
        return SentimentAnalysisResponse(
            critical_alerts=critical_alerts,
            buying_signals=buying_signals,
            participant_cards=participant_cards,
            conversation_health=conversation_health,
            engagement_scores=engagement_scores,
            medpic_progress=medpic_progress,
            last_updated=datetime.now().isoformat()
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in sentiment analysis: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Internal error: {str(e)}")

# 🆕 NEW INDIVIDUAL ENDPOINTS
@app.get("/sentiment/participants/{platform}/{meeting_id}", tags=["Sentiment Analysis"])
async def get_participant_cards_only(platform: str, meeting_id: str):
    """Get only participant status cards"""
    transcript_data = await analyzer.get_transcript_data(platform, meeting_id)
    participant_cards = analyzer.analyze_participant_cards(transcript_data.segments)
    return {"participant_cards": participant_cards}

@app.get("/sentiment/health/{platform}/{meeting_id}", tags=["Sentiment Analysis"])
async def get_conversation_health_only(platform: str, meeting_id: str):
    """Get only conversation health score"""
    transcript_data = await analyzer.get_transcript_data(platform, meeting_id)
    participant_cards = analyzer.analyze_participant_cards(transcript_data.segments)
    health = analyzer.analyze_conversation_health(transcript_data.segments, participant_cards)
    return {"conversation_health": health}

# Optional: Additional endpoints for individual features
@app.get("/sentiment/alerts/{platform}/{meeting_id}", tags=["Sentiment Analysis"])
async def get_critical_alerts_only(platform: str, meeting_id: str):
    """Get only critical alerts"""
    transcript_data = await analyzer.get_transcript_data(platform, meeting_id)
    alerts = analyzer.analyze_critical_alerts(transcript_data.segments)
    return {"critical_alerts": alerts}

@app.get("/sentiment/engagement/{platform}/{meeting_id}", tags=["Sentiment Analysis"])
async def get_engagement_scores_only(platform: str, meeting_id: str):
    """Get only engagement scores"""
    transcript_data = await analyzer.get_transcript_data(platform, meeting_id)
    engagement = analyzer.analyze_engagement_scores(transcript_data.segments)
    return {"engagement_scores": engagement}

@app.get("/sentiment/medpic/{platform}/{meeting_id}", tags=["Sentiment Analysis"])
async def get_medpic_progress_only(platform: str, meeting_id: str):
    """Get only MEDPIC progress"""
    transcript_data = await analyzer.get_transcript_data(platform, meeting_id)
    medpic = analyzer.analyze_medpic_progress(transcript_data.segments)
    return {"medpic_progress": medpic}

@app.post("/sentiment/alerts/{alert_id}/acknowledge", tags=["Sentiment Analysis"])
async def acknowledge_alert(alert_id: str):
    """Acknowledge a critical alert"""
    acknowledged_alerts.add(alert_id)
    return {"status": "acknowledged", "alert_id": alert_id}

@app.get("/sentiment/alerts/{alert_id}/suggestion", tags=["Sentiment Analysis"])
async def get_alert_suggestion(alert_id: str):
    """Get AI suggestion for handling an alert - DEPRECATED: Suggestions now included in alert directly"""
    return {
        "alert_id": alert_id,
        "message": "Suggestions are now included directly in the alert object. Check the 'suggestion' field.",
        "suggestions": [
            "This endpoint is deprecated - suggestions are now in the alert.suggestion field"
        ]
    }

@app.get("/sentiment/buying-signals/{platform}/{meeting_id}", tags=["Sentiment Analysis"])
async def get_buying_signals_only(platform: str, meeting_id: str):
    """Get only buying signals"""
    transcript_data = await analyzer.get_transcript_data(platform, meeting_id)
    buying_signals = analyzer.analyze_buying_signals(transcript_data.segments)
    return {"buying_signals": buying_signals}

# --- Graph RAG --- #

# API Keys
COHERE_API_KEY="Irw89AunBE04841KAEnLp3TJH1Ubyrk72Uhe5qZY"

# Neo4j Database
NEO4J_URI="neo4j+s://e2885109.databases.neo4j.io"
NEO4J_USER="neo4j"
NEO4J_PASSWORD="aeGjnEVaBsRR3v78ZaWsvNFNjjoCqaEr8RO40o7XiWs"

from langchain_groq import ChatGroq
from langchain_openai import OpenAIEmbeddings
from langchain.schema import HumanMessage
from neo4j import GraphDatabase
import cohere

model_llama = ChatGroq(
    model=GROQ_MODEL, 
    groq_api_key=GROQ_API_KEY,
    streaming=True
)
embeddings = OpenAIEmbeddings(
    model="text-embedding-3-small",
    openai_api_key=OPENAI_API_KEY
)
co = cohere.Client(api_key=COHERE_API_KEY)

# Neo4j connection
driver = GraphDatabase.driver(
    NEO4J_URI, 
    auth=(NEO4J_USER, NEO4J_PASSWORD)
)

class QueryRequest(BaseModel):
    query: str

def retrieve_docs(query):
    """Retrieve documents from Neo4j using vector similarity"""
    query_embed = embeddings.embed_query(query)
    cypher_query = """
    MATCH (n:Chunk)
    WHERE n.embedding is NOT NULL
    WITH n, gds.similarity.cosine(n.embedding, $query_vector) AS score
    RETURN n, score
    ORDER BY score DESC
    limit 20
    """
    with driver.session() as session:
        result = session.run(cypher_query, query_vector=query_embed)
        results = result.data()
    return results

def rerank_docs(query, results_cypher):
    """Rerank documents using Cohere"""
    docs = []
    for doc in results_cypher:
        docs.append(doc['n']['text'])
    
    ranked_res = co.rerank(model='rerank-v3.5', query=query, documents=docs, top_n=7)
    final_docs = []
    for res in ranked_res.results:
        index = res.index
        final_docs.append(docs[index])
    return final_docs

@app.post("/graph/ask", summary="Get answers via Graph RAG (Testing)", tags=["External AI"])
async def stream_rag_response(request: QueryRequest):
    async def generate():
        # Retrieve documents
        results = retrieve_docs(request.query)
        
        
        reranked_docs = rerank_docs(request.query, results)
        
       
        context = '\n\n'.join(reranked_docs)
        prompt = f"""You are the rag agent for company KoreAI. Your application is customer facing. You are answering questions from the knowledge
      base of all of company's data. 
      Given the user query and the context answer the question\nquery: {request.query}\n\n
      ## context: \n {context} \n\n\n\n
      ## Important
      ### Give your answer in markdown format. give tables wherever necessary. \n
      ### highlight keywords(as markdown bold) that are important and might help in answering the question
      ### If the question is not relevant to sales or koreai or related subjects, don't answer.
      
      """
        
       
        messages = [HumanMessage(content=prompt)]
        async for chunk in model_llama.astream(messages):
            if chunk.content:
                yield chunk.content
    
    return StreamingResponse(generate(), media_type="text/plain")

# --- Ask Beyond Documents --- #

OPENAI_CHAT_MODEL = "gpt-4o"

class AskResponse(BaseModel):
    answer: str
    question: str
    sources: List[dict]
    client_followups: List[str] = Field(default_factory=list)
    sales_followups: List[str] = Field(default_factory=list)

class AskBeyondResponse(BaseModel):
    answer: str
    question: str

def _initialize_client(client_name: str, init_func, *args, **kwargs):
    """Generic client initializer to reduce code duplication."""
    logger.info(f"Initializing {client_name} client...")
    try:
        client = init_func(*args, **kwargs)
        logger.info(f"{client_name} client initialized successfully.")
        return client
    except Exception as e:
        logger.critical(f"FATAL: Failed to initialize {client_name} client: {e}", exc_info=True)
        # This will stop the application startup if a critical client fails.
        raise RuntimeError(f"Could not initialize {client_name}: {e}") from e

def get_openai_client() -> openai.OpenAI:
    global openai_client
    if openai_client is None:
        if not OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is not configured.")
        openai_client = _initialize_client("OpenAI", openai.OpenAI, api_key=OPENAI_API_KEY)
    return openai_client

@app.post("/askBeyond", response_model=AskBeyondResponse, summary="Ask a question with web search capabilities", tags=["External AI"])
async def ask_beyond(request: AskRequestTrain):
    """Answers a question using a powerful external AI model with web search."""
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    
    client = get_openai_client()
    try:
        completion = await asyncio.to_thread(
            client.chat.completions.create,
            model=OPENAI_CHAT_MODEL,
            messages=[
                {"role": "system", "content": "You are a helpful assistant with access to real-time information. Provide clear, concise, and accurate answers."},
                {"role": "user", "content": question}
            ]
        )
        answer = completion.choices[0].message.content
        if not answer:
             raise HTTPException(status_code=500, detail="AI model returned an empty answer.")
        return AskBeyondResponse(answer=answer.strip(), question=question)
    except openai.APIError as e:
        logger.error(f"OpenAI API call failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"Failed to get a response from the AI model: {e}")
    except Exception as e:
        logger.error(f"An unexpected error occurred in ask_beyond: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

