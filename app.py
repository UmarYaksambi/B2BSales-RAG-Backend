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
import faiss
import numpy as np
import tiktoken
import fitz  # PyMuPDF
import torch
from transformers import AutoTokenizer, AutoModel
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
import base64
from pydub import AudioSegment
import noisereduce as nr
from scipy.io import wavfile
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
load_dotenv()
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
VECTOR_DB_DIR = Path("./vector_store")

# Ensure necessary local cache directory exists at startup
VECTOR_DB_DIR.mkdir(exist_ok=True)

# Define local and GCS paths for the vector store
FAISS_INDEX_PATH = VECTOR_DB_DIR / "faiss_index.bin"
METADATA_PATH = VECTOR_DB_DIR / "metadata.jsonl"
GCS_INDEX_BLOB_NAME = "vector_store/faiss_index.bin"
GCS_METADATA_BLOB_NAME = "vector_store/metadata.jsonl"
GCS_SETTINGS_BLOB_NAME = "config/settings.json"
GCS_DOCS_PREFIX = "documents/"
BASE_URL = "https://sales-assistant-service-822359826336.us-central1.run.app"

CHUNK_SIZE = 300
OVERLAP_SIZE = 50
TOP_K = 6
EMBEDDING_MODEL = "intfloat/e5-large-v2"
GROQ_MODEL = "llama-3.3-70b-versatile"
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".xls", ".pptx", ".ppt"}

# --- API Keys & Global State ---
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
VEXA_API_BASE_URL = "https://gateway.dev.vexa.ai"
VEXA_API_KEY = os.getenv("VEXA_API_KEY", "").strip()

# Add this right after your environment variable loading
logger.info("=== VEXA API KEY DEBUG ===")
logger.info(f"VEXA_API_KEY exists: {bool(VEXA_API_KEY)}")
if VEXA_API_KEY:
    logger.info(f"VEXA_API_KEY length: {len(VEXA_API_KEY)}")
    logger.info(f"VEXA_API_KEY starts with: {VEXA_API_KEY[:10]}...")
else:
    logger.error("VEXA_API_KEY is empty or not set!")
logger.info("========================")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()

if not GROQ_API_KEY:
    logger.warning("GROQ_API_KEY environment variable not set. Chat completions will fail.")
logger.info(f"GROQ_API_KEY starts with: {GROQ_API_KEY[:6] if GROQ_API_KEY else 'NOT SET'}")

tokenizer = tiktoken.get_encoding("cl100k_base")
faiss_index: Optional[faiss.Index] = None
chunks: List[str] = []
metadata: List[dict] = []
embedding_tokenizer = None
embedding_model = None
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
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

def initialize_embedding_model():
    """Loads the sentence-transformer model into memory."""
    global embedding_tokenizer, embedding_model
    try:
        logger.info(f"Loading embedding model '{EMBEDDING_MODEL}' onto device '{device}'")
        embedding_tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL)
        embedding_model = AutoModel.from_pretrained(EMBEDDING_MODEL).to(device).eval()
        logger.info("Embedding model loaded successfully.")
    except Exception as e:
        logger.error(f"Failed to load embedding model: {e}", exc_info=True)
        raise RuntimeError(f"Could not initialize embedding model: {e}")

def average_pool(last_hidden_states, attention_mask):
    """Pools the output of the transformer model to get a single sentence embedding."""
    last_hidden = last_hidden_states.masked_fill(~attention_mask[..., None].bool(), 0.0)
    return last_hidden.sum(dim=1) / attention_mask.sum(dim=1)[..., None]

async def get_embeddings(texts: List[str]) -> np.ndarray:
    """Generates embeddings for a list of texts without blocking the server."""
    if embedding_model is None or embedding_tokenizer is None:
        raise HTTPException(status_code=500, detail="Embedding model not initialized.")
    if not texts:
        return np.array([])

    prefixed_texts = [f"passage: {text.strip()}" for text in texts if text and text.strip()]
    if not prefixed_texts:
        return np.array([])

    batch_dict = embedding_tokenizer(prefixed_texts, max_length=512, padding=True, truncation=True, return_tensors='pt').to(device)

    # This helper function contains the synchronous, blocking code.
    def compute_embeddings_sync(model, batch):
        with torch.no_grad():
            return model(**batch)

    # We run the blocking function in a separate thread, freeing the main loop.
    outputs = await asyncio.to_thread(compute_embeddings_sync, embedding_model, batch_dict)

    # The rest of the function is fast and can run in the main thread
    embeddings = average_pool(outputs.last_hidden_state, batch_dict['attention_mask'])
    embeddings = torch.nn.functional.normalize(embeddings, p=2, dim=1)
    
    return embeddings.cpu().numpy().astype(np.float32)

def initialize_index():
    """Creates a new, empty FAISS index."""
    global faiss_index, chunks, metadata
    logger.info("Initializing new, empty FAISS index.")
    faiss_index = faiss.IndexFlatIP(1024)
    faiss_index = faiss.IndexIDMap(faiss_index)
    chunks = []
    metadata = []

def save_vector_db_to_gcs():
    """Saves the current index and metadata to local files, then uploads to GCS."""
    logger.info("Attempting to save vector database to GCS...")

    if faiss_index is None or faiss_index.ntotal == 0:
        logger.warning("Skipping save to GCS because index is empty.")
        return

    try:
        logger.info(f"Saving FAISS index with {faiss_index.ntotal} vectors locally.")
        faiss.write_index(faiss_index, str(FAISS_INDEX_PATH))

        logger.info(f"Saving metadata for {len(metadata)} chunks locally as JSONL.")
        with jsonlines.open(METADATA_PATH, mode='w') as writer:
            for i, meta_item in enumerate(metadata):
                # Ensure the 'chunk' key is present in the metadata for persistence
                # and then retrieve it back when loading.
                meta_to_write = meta_item.copy()
                meta_to_write["chunk"] = chunks[i]
                writer.write(meta_to_write)

        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)

        index_blob = bucket.blob(GCS_INDEX_BLOB_NAME)
        index_blob.upload_from_filename(str(FAISS_INDEX_PATH))
        logger.info(f"Uploaded index to gs://{GCS_BUCKET_NAME}/{GCS_INDEX_BLOB_NAME}")

        metadata_blob = bucket.blob(GCS_METADATA_BLOB_NAME)
        metadata_blob.upload_from_filename(str(METADATA_PATH))
        logger.info(f"Uploaded metadata to gs://{GCS_BUCKET_NAME}/{GCS_METADATA_BLOB_NAME}")
    except Exception as e:
        logger.error(f"Failed to save vector DB to GCS: {e}", exc_info=True)

def load_vector_db_from_gcs():
    """Downloads index/metadata from GCS and loads them into memory."""
    global faiss_index, chunks, metadata
    logger.info("Attempting to load vector database from GCS...")

    try:
        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)

        index_blob = bucket.blob(GCS_INDEX_BLOB_NAME)
        metadata_blob = bucket.blob(GCS_METADATA_BLOB_NAME)

        if not index_blob.exists() or not metadata_blob.exists():
            logger.warning("Vector DB not found in GCS. A new one will be created on first upload.")
            return False

        logger.info(f"Downloading index from gs://{GCS_BUCKET_NAME}/{GCS_INDEX_BLOB_NAME}")
        index_blob.download_to_filename(str(FAISS_INDEX_PATH))

        logger.info(f"Downloading metadata from gs://{GCS_BUCKET_NAME}/{GCS_METADATA_BLOB_NAME}")
        metadata_blob.download_to_filename(str(METADATA_PATH))

        faiss_index = faiss.read_index(str(FAISS_INDEX_PATH))
        chunks = []
        metadata = []
        with jsonlines.open(METADATA_PATH, mode='r') as reader:
            for meta_item in reader:
                chunk = meta_item.pop("chunk", "")
                chunks.append(chunk)
                metadata.append(meta_item)

        if faiss_index is not None and faiss_index.ntotal == len(chunks) and len(chunks) == len(metadata):
            logger.info(f"Successfully loaded FAISS index with {faiss_index.ntotal} vectors from GCS.")
            return True
        else:
            logger.error("GCS vector DB is inconsistent. Index and metadata do not match. Starting fresh.")
            return False

    except Exception as e:
        logger.error(f"Failed to load vector DB from GCS: {e}", exc_info=True)
        return False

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

MODEL = None
QUESTIONS_FILE = "previous_questions.json"
def initialize_model():
    """Initialize the model once at startup"""
    global MODEL
    if MODEL is None:
        MODEL = ChatGroq(model="llama-3.3-70b-versatile")
    return MODEL

# --- Lifespan Management ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manages application startup and shutdown events."""
    logger.info("API Lifespan: Startup sequence initiated.")

    async def _background_init():
        try:
            await asyncio.to_thread(load_settings_from_gcs)
            await asyncio.to_thread(initialize_embedding_model)
            await asyncio.to_thread(initialize_model)

            if not os.path.exists(QUESTIONS_FILE):
                with open(QUESTIONS_FILE, "w") as f:
                    json.dump({"questions": []}, f)

            vector_loaded = await asyncio.to_thread(load_vector_db_from_gcs)
            if not vector_loaded:
                await asyncio.to_thread(initialize_index)

            logger.info("API Lifespan: Background initialization complete.")
        except Exception as e:
            logger.critical(f"API Lifespan: Background init failed: {e}", exc_info=True)

    # Start heavy initialization in background so the server can bind quickly.
    asyncio.create_task(_background_init())

    try:
        yield
    finally:
        logger.info("API Lifespan: Shutdown sequence initiated.")
        save_vector_db_to_gcs()
        logger.info("API Lifespan: Shutdown complete.")

app = FastAPI(
    title="SpikedAI Backend API",
    version="4.1.2",
    description="FastAPI based backend for SPIKED AI. Built and maintained by Umar Yaksambi.",
    lifespan=lifespan
)

# Replace your existing CORS middleware with this more explicit version:
# Find this section in your app.py and replace it:
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # ✅ Allow all origins for development
    allow_credentials=True,
    allow_methods=["*"],  # ✅ Allow all methods
    allow_headers=["*"],  # ✅ Allow all headers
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
                    images = convert_from_path(str(file_path), first_page=page_num + 1, last_page=page_num + 1)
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

async def rebuild_index_and_cleanup_task(sanitized_filename: str):
    """
    This function runs in the background. It contains the slow logic to rebuild
    the FAISS index and clean up cloud storage after a document is deleted.
    """
    # This line is the critical fix
    global faiss_index, chunks, metadata
    
    logger.info(f"Background task started: Deleting '{sanitized_filename}' and rebuilding index.")

    # ... (rest of the function is identical to the one I sent before)
    ids_to_remove = {meta['id'] for meta in metadata if meta.get('filename') == sanitized_filename}
    if not ids_to_remove:
        logger.warning(f"Background task for '{sanitized_filename}' found no metadata to delete. Aborting.")
        return

    remaining_chunks = [chunk for i, chunk in enumerate(chunks) if metadata[i]['id'] not in ids_to_remove]
    remaining_metadata = [meta for meta in metadata if meta['id'] not in ids_to_remove]

    if not remaining_chunks:
        logger.info(f"No chunks remaining after deleting '{sanitized_filename}'. Resetting index.")
        initialize_index()
    else:
        logger.info(f"Re-embedding {len(remaining_chunks)} chunks and rebuilding FAISS index.")
        remaining_embeddings = await get_embeddings(remaining_chunks)
        if remaining_embeddings.size == 0:
            logger.error(f"Failed to generate embeddings for remaining chunks. Aborting background delete for {sanitized_filename}.")
            return

        new_faiss_index = faiss.IndexFlatIP(1024)
        new_faiss_index = faiss.IndexIDMap(new_faiss_index)
        new_ids = np.arange(len(remaining_chunks)).astype('int64')
        new_faiss_index.add_with_ids(remaining_embeddings, new_ids)

        for i, meta_item in enumerate(remaining_metadata):
            meta_item['id'] = i
            
        # Now this assignment correctly modifies the global variables
        faiss_index = new_faiss_index
        chunks.clear()
        chunks.extend(remaining_chunks)
        metadata.clear()
        metadata.extend(remaining_metadata)

    save_vector_db_to_gcs()

    try:
        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)
        blob_path = f"{GCS_DOCS_PREFIX}{sanitized_filename}"
        blob = bucket.blob(blob_path)
        if blob.exists():
            blob.delete()
    except Exception as e:
        logger.error(f"Background task failed to delete document from GCS: {e}")

    logger.info(f"Background task finished for '{sanitized_filename}'.")

async def rebuild_after_website_delete_task(website_identifier: str):
    """
    This background task finds all data related to a website, removes it,
    and then safely rebuilds the entire index.
    """
    global faiss_index, chunks, metadata
    logger.info(f"Background task started: Deleting data for '{website_identifier}' and rebuilding index.")

    # 1. Find all metadata and filenames related to the website identifier
    website_metadata_entries = [
        meta for meta in metadata
        if meta.get('source_url') == website_identifier or meta.get('filename') == website_identifier
    ]
    if not website_metadata_entries:
        logger.warning(f"Background task for '{website_identifier}' found no data to delete. Aborting.")
        return

    ids_to_remove = {meta['id'] for meta in website_metadata_entries}
    filenames_to_delete_from_gcs = {meta['filename'] for meta in website_metadata_entries if 'filename' in meta}

    # 2. Create new lists containing only the data we want to KEEP
    remaining_chunks = [chunk for i, chunk in enumerate(chunks) if metadata[i]['id'] not in ids_to_remove]
    remaining_metadata = [meta for meta in metadata if meta['id'] not in ids_to_remove]

    # 3. Perform a full re-index with the remaining data
    if not remaining_chunks:
        logger.info(f"No chunks remaining after deleting '{website_identifier}'. Resetting index.")
        initialize_index()
    else:
        logger.info(f"Re-embedding {len(remaining_chunks)} chunks and rebuilding FAISS index.")
        remaining_embeddings = await get_embeddings(remaining_chunks)
        if remaining_embeddings.size == 0:
            logger.error(f"Failed to generate embeddings for remaining chunks. Aborting background delete for {website_identifier}.")
            return

        new_faiss_index = faiss.IndexFlatIP(1024)
        new_faiss_index = faiss.IndexIDMap(new_faiss_index)
        new_ids = np.arange(len(remaining_chunks)).astype('int64')
        new_faiss_index.add_with_ids(remaining_embeddings, new_ids)

        for i, meta_item in enumerate(remaining_metadata):
            meta_item['id'] = i

        faiss_index = new_faiss_index
        chunks.clear()
        chunks.extend(remaining_chunks)
        metadata.clear()
        metadata.extend(remaining_metadata)

    # 4. Save the new, correct state to GCS
    save_vector_db_to_gcs()

    # 5. Delete the original source files from GCS
    try:
        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)
        for fname in filenames_to_delete_from_gcs:
            blob_path = f"{GCS_DOCS_PREFIX}{fname}"
            blob = bucket.blob(blob_path)
            if blob.exists():
                blob.delete()
                logger.info(f"Deleted original crawled document from GCS: {blob_path}")
    except Exception as e:
        logger.error(f"Background task failed to delete one or more source documents from GCS: {e}")

    logger.info(f"Background task for '{website_identifier}' finished.")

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

@app.post("/refresh", summary="Synchronize the index with GCS documents", tags=["Document Management"])
async def refresh_index():
    """
    Checks for inconsistencies and performs a full re-index if needed.
    """
    global faiss_index, chunks, metadata
    logger.info("Starting a comprehensive refresh of the search index.")

    client = get_gcs_client()
    bucket = client.bucket(GCS_BUCKET_NAME)
    
    gcs_blobs = list(bucket.list_blobs(prefix=GCS_DOCS_PREFIX))
    gcs_filenames = {Path(blob.name).name for blob in gcs_blobs if not blob.name.endswith("/")}
    indexed_filenames = {meta["filename"] for meta in metadata if "filename" in meta}
    
    new_files_to_add = gcs_filenames - indexed_filenames
    stale_files_to_remove = indexed_filenames - gcs_filenames
    is_count_mismatched = (faiss_index.ntotal != len(chunks) or len(chunks) != len(metadata))
    
    full_reindex_needed = bool(stale_files_to_remove) or is_count_mismatched

    if full_reindex_needed:
        # --- Corrected Logging ---
        logger.warning("Inconsistency detected! Performing a full re-index for the following reasons:")
        if stale_files_to_remove:
            logger.warning(f"- Stale files found in index but not in GCS: {stale_files_to_remove}")
        if is_count_mismatched:
            logger.warning(f"- Mismatched counts: FAISS={faiss_index.ntotal}, Chunks={len(chunks)}, Metadata={len(metadata)}")
        # --- End Corrected Logging ---

        initialize_index()
        all_chunks = []
        all_metadata = []
        
        for blob in gcs_blobs:
            filename = Path(blob.name).name
            if not filename: continue

            logger.info(f"[Full Re-index] Processing: {filename}")
            with tempfile.TemporaryDirectory() as temp_dir:
                temp_path = Path(temp_dir) / filename
                try:
                    blob.download_to_filename(str(temp_path))
                    text = extract_text_from_file(temp_path)
                    text_chunks = chunk_text(text)
                    
                    if text_chunks:
                        for chunk in text_chunks:
                            all_chunks.append(chunk)
                            all_metadata.append({"filename": filename})
                except Exception as e:
                    logger.error(f"[Full Re-index] Failed to process {filename}: {e}", exc_info=True)

        if not all_chunks:
            logger.info("Full re-index complete. No documents found to index.")
            save_vector_db_to_gcs()
            return {"message": "Full re-index complete. No documents found in GCS."}

        logger.info(f"Generating embeddings for {len(all_chunks)} total chunks... (This may take several minutes on a CPU)")
        all_embeddings = await get_embeddings(all_chunks)
        new_ids = np.arange(len(all_chunks)).astype("int64")
        faiss_index.add_with_ids(all_embeddings, new_ids)
        
        for i, meta in enumerate(all_metadata):
            meta['id'] = i
        
        chunks = all_chunks
        metadata = all_metadata
        
        save_vector_db_to_gcs()
        logger.info(f"Full re-index complete. Total chunks: {len(chunks)}")
        return {"message": f"Full re-index complete. Processed {len(gcs_filenames)} documents. Total chunks: {len(chunks)}."}

    elif new_files_to_add:
        # (This part of the function remains the same as before)
        logger.info(f"No inconsistencies found. Adding {len(new_files_to_add)} new document(s).")
        # ... (rest of the incremental add logic)
        new_count = 0
        blobs_to_add = [b for b in gcs_blobs if Path(b.name).name in new_files_to_add]
        for blob in blobs_to_add:
            with tempfile.TemporaryDirectory() as temp_dir:
                temp_path = Path(temp_dir) / Path(blob.name).name
                blob.download_to_filename(str(temp_path))
                try:
                    text = extract_text_from_file(temp_path)
                    text_chunks = chunk_text(text)
                    if not text_chunks:
                        continue
                    embeddings = await get_embeddings(text_chunks)
                    if embeddings.size == 0:
                        continue
                    start_index = len(chunks)
                    ids = np.arange(start_index, start_index + len(text_chunks)).astype("int64")
                    faiss_index.add_with_ids(embeddings, ids)
                    for i, chunk in enumerate(text_chunks):
                        chunks.append(chunk)
                        metadata.append({"id": start_index + i, "filename": Path(blob.name).name})
                    new_count += 1
                except Exception as e:
                    logger.error(f"Error processing new file {blob.name}: {e}", exc_info=True)
        if new_count > 0:
            save_vector_db_to_gcs()
        return {"message": f"Refresh complete. Indexed {new_count} new document(s). Total chunks: {len(chunks)}"}

    else:
        logger.info("Refresh complete. No changes detected. Index is up to date.")
        return {"message": "All GCS documents are already indexed and consistent."}

@app.post("/upload", response_model=UploadResponse, summary="Upload and Process a Document", tags=["Search AI"])
async def upload_file(file: UploadFile = File(...)):
    try:
        filename = file.filename if file.filename is not None else ""
        sanitized_filename = sanitize_filename(filename)
        if not sanitized_filename or Path(sanitized_filename).suffix.lower() not in ALLOWED_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Unsupported or unsafe file type.")

        # Check for duplicates
        if any(meta['filename'] == sanitized_filename for meta in metadata):
            raise HTTPException(status_code=409, detail=f"Document '{sanitized_filename}' already exists. Please delete it first if you want to re-upload.")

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
            if new_embeddings.size == 0:
                raise HTTPException(status_code=500, detail="Failed to generate embeddings.")

            start_index = len(chunks)
            ids_to_add = np.arange(start_index, start_index + len(text_chunks)).astype('int64')
            faiss_index.add_with_ids(new_embeddings, ids_to_add) # type: ignore

            for i, chunk in enumerate(text_chunks):
                chunk_id = start_index + i
                chunks.append(chunk)
                metadata.append({"id": chunk_id, "filename": sanitized_filename})

            save_vector_db_to_gcs()

            client = get_gcs_client()
            bucket = client.bucket(GCS_BUCKET_NAME)
            blob = bucket.blob(f"{GCS_DOCS_PREFIX}{sanitized_filename}")
            blob.upload_from_filename(str(file_path))
            logger.info(f"Uploaded original document to gs://{GCS_BUCKET_NAME}/{blob.name}")

            return UploadResponse(
                message="File uploaded and processed successfully",
                filename=sanitized_filename,
                chunks_added=len(text_chunks),
                total_chunks=len(chunks)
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
    if faiss_index is None or faiss_index.ntotal == 0:
        raise HTTPException(status_code=404, detail="No documents uploaded or indexed yet.")

    query_embedding = await get_embeddings([f"query: {question}"])
    if query_embedding.size == 0:
        raise HTTPException(status_code=500, detail="Could not generate embedding for the question.")

    k = min(TOP_K, faiss_index.ntotal)
    distances, labels = faiss_index.search(query_embedding, k)  # type: ignore

    relevant_chunks, sources = [], set()
    for i, chunk_id in enumerate(labels[0]):
        if chunk_id != -1 and distances[0][i] > 0.3:
            relevant_chunks.append(chunks[chunk_id])
            if 'filename' in metadata[chunk_id]:
                sources.add(metadata[chunk_id]["filename"])

    clean_answer = "I couldn't find relevant information in the uploaded documents to answer your question."
    sales_followups_list = []
    client_followups_list = []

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

        # Extract sales follow-ups
        sales_followups = []
        client_followups = []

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
        client_followups=client_followups,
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


@app.get("/documents", summary="List all indexed documents and metadata")
def list_documents():
    docs = {}
    for meta in metadata:
        fname = meta.get("filename")
        chunk_id = meta.get("id")
        if fname and chunk_id is not None:
            docs.setdefault(fname, []).append(chunk_id)
    return [{"filename": fname, "chunk_ids": ids, "total_chunks": len(ids)} for fname, ids in docs.items()]

@app.delete("/documents/{filename}", summary="Delete a Document and its Embeddings", tags=["Document Management"])
async def delete_document(filename: str, background_tasks: BackgroundTasks):
    """
    Responds immediately and schedules a background task to delete a document
    and rebuild the search index.
    """
    sanitized_filename = sanitize_filename(filename)

    if not any(meta.get('filename') == sanitized_filename for meta in metadata):
        raise HTTPException(status_code=404, detail=f"Document '{sanitized_filename}' not found.")

    background_tasks.add_task(rebuild_index_and_cleanup_task, sanitized_filename)

    return {
        "message": f"Deletion of '{sanitized_filename}' initiated. Index rebuild will run in the background."
    }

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
def delete_all_documents():
    initialize_index()
    save_vector_db_to_gcs()

    client = get_gcs_client()
    bucket = client.bucket(GCS_BUCKET_NAME)

    deleted_blobs = []
    try:
        # List and delete all blobs under the GCS_DOCS_PREFIX
        blobs_to_delete = list(bucket.list_blobs(prefix=GCS_DOCS_PREFIX))
        for blob in blobs_to_delete:
            blob.delete()
            deleted_blobs.append(blob.name)

        logger.info(f"Deleted {len(deleted_blobs)} documents from GCS.")

        # Ensure vector store blobs are also deleted from GCS
        for vs_blob_name in [GCS_INDEX_BLOB_NAME, GCS_METADATA_BLOB_NAME]:
            vs_blob = bucket.blob(vs_blob_name)
            if vs_blob.exists():
                vs_blob.delete()
                deleted_blobs.append(vs_blob_name)
                logger.info(f"Deleted vector store component from GCS: {vs_blob_name}")

    except Exception as e:
        logger.error(f"Error deleting GCS documents during reset: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to delete all documents from cloud storage.")

    return {"message": "All documents and vector DB deleted.", "deleted_files": deleted_blobs}

@app.get("/chunks", summary="Get all chunks and their metadata", tags=["Document Management"])
def get_all_chunks():
    """
    Returns all chunks and their metadata as a JSON array.
    Each item contains: id, filename, chunk
    """
    results = []
    # Iterate over the in-memory metadata and chunks lists
    for i, meta_item in enumerate(metadata):
        # Ensure 'id' and 'filename' exist in metadata, and 'chunks' has the corresponding index
        chunk_id = meta_item.get("id")
        filename = meta_item.get("filename")
        if chunk_id is not None and filename is not None and i < len(chunks):
            results.append({
                "id": chunk_id,
                "filename": filename,
                "chunk": chunks[i]
            })
    return results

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
    if any(meta.get('filename') == sanitized_filename for meta in metadata):
        sanitized_filename = f"crawled_{clean_hostname}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid4().hex[:4]}.html"

    # Indexing logic remains the same
    start_index = len(chunks)
    ids_to_add = np.arange(start_index, start_index + len(text_chunks)).astype('int64')
    faiss_index.add_with_ids(new_embeddings, ids_to_add)  # type: ignore

    for i, chunk in enumerate(text_chunks):
        chunk_id = start_index + i
        chunks.append(chunk)
        metadata.append({"id": chunk_id, "filename": sanitized_filename, "source_url": url})

    # FIX 2: Offload the synchronous GCS save operation for the vector DB to a thread.
    await asyncio.to_thread(save_vector_db_to_gcs)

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
def get_website_url(identifier: str):
    """
    Retrieves the original source URL for a crawled document by its filename or the URL itself.
    """
    # Search through the metadata for a match on either filename or source_url
    for meta in metadata:
        is_match = (meta.get('filename') == identifier) or (meta.get('source_url') == identifier)
        if is_match:
            source_url = meta.get('source_url')
            filename = meta.get('filename')
            if source_url and filename:
                 # Found a matching entry, return the source URL and filename
                return WebsiteURLResponse(source_url=source_url, filename=filename)

    # If the loop completes without finding a match, raise a 404 error
    raise HTTPException(status_code=404, detail=f"No source URL found for identifier '{identifier}'.")

@app.delete("/website/{website}", summary="Delete a Website's Embeddings", tags=["Website"])
async def delete_website(website: str, background_tasks: BackgroundTasks):
    """
    Responds immediately and schedules a background task to delete all data
    associated with a crawled website URL or its generated filename.
    """
    # Quick check to see if the website data exists before starting a task
    if not any(meta.get('source_url') == website or meta.get('filename') == website for meta in metadata):
        raise HTTPException(status_code=404, detail=f"Website or document '{website}' not found.")

    # Schedule the background task
    background_tasks.add_task(rebuild_after_website_delete_task, website)

    return {
        "message": f"Deletion for '{website}' initiated. The index will be rebuilt in the background."
    }
    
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

class QuizQuestion(BaseModel):
    question: str
    options: List[str]
    correct_answer: str
    explanation: str
    question_id: str

class GenerateQuizResponse(BaseModel):
    questions: List[QuizQuestion]
    status: str
    document_count: int
    persona: str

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
    """Compare user answer with ideal answer using a lenient, training-focused evaluation."""
    print(f"Comparing answers for question: {request.original_question[:50]}...")

    # --- FIX 3: Make evaluation more lenient and supportive ---
    system_prompt = """
You are an expert sales coach and trainer. Your purpose is to evaluate a user's answer in a supportive and encouraging way, focusing on whether they grasped the main concept. This is for training, not a strict test.

**EVALUATION GOAL:**
Determine if the user understood the **core principle** of the ideal answer. Do not penalize heavily for missing minor details, using different wording, or being less detailed, as long as the main point is accurate.

**LENIENT SCORING GUIDELINES (0-10):**
-   **9-10 (Excellent):** The user perfectly understood the core concept and communicated it clearly and accurately.
-   **7-8 (Good):** The user correctly identified the core concept, even if they missed some details or their explanation wasn't perfect.
-   **5-6 (Fair):** The user grasped some of the concept but there are noticeable gaps or minor inaccuracies in their understanding of the main point.
-   **3-4 (Needs Improvement):** The user largely misunderstood the core concept or provided a mostly incorrect answer.
-   **0-2 (Incorrect):** The answer is completely off-topic, irrelevant, or shows no understanding.

**FEEDBACK STYLE:**
-   **Be encouraging.** Start with what they did well (e.g., "Great job identifying the key benefit...").
-   **Provide constructive, high-level feedback.** Focus on the core concept. Instead of "You missed point X," say "To make your answer even stronger, try to also include the main idea about Y."
-   **Keep feedback concise.** One or two points for strengths and improvements are enough.

**JSON RESPONSE STRUCTURE (MANDATORY):**
Return ONLY a valid JSON object with the following keys:
{
    "score": 8,
    "coverage": "Good",
    "key_points_missed": ["A high-level concept that was missed"],
    "feedback": "Encouraging and constructive feedback focused on the core idea.",
    "strengths": ["What the user did well conceptually"],
    "improvements": ["How the user could better explain the core idea"],
    "confidence_level": 90,
    "response_time": response_time_in_seconds
}
"""

    prompt = f'''Please act as a lenient sales coach and evaluate the user's answer against the ideal answer.

**Original Question:** "{request.original_question}"

**IDEAL ANSWER (The Core Concept to Look For):**
{request.ideal_answer}

**USER'S ANSWER (Evaluate this):**
{request.user_answer}

**Response Time:** {request.response_time} seconds

**Your Task:**
1.  Read the ideal answer to understand the main principle.
2.  Read the user's answer to see if they captured that principle.
3.  Use the lenient scoring guide to assign a score from 0-10.
4.  Write encouraging, high-level feedback.
5.  Return only the JSON response as specified in the system prompt.
'''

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
            coverage="Fair",
            key_points_missed=["AI analysis is pending, please try again."],
            feedback="Could not analyze the answer at this time. Please try submitting again.",
            strengths=["Good effort"],
            improvements=["Ensure you cover the main topic of the question."],
            confidence_level=50,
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
    """Get a concise, to-the-point ideal answer for a question using available documents."""
    print(f"Getting ideal answer for: {request.question[:50]}...")

    # --- FIX 1: Ensure answer has sufficient info ---
    # Gather context from ALL uploaded documents to maximize the chance of finding the answer.
    relevant_content = ""
    all_sources = []
    if not document_content:
        raise HTTPException(status_code=404, detail="No documents have been uploaded for context.")

    for filename, content in document_content.items():
        relevant_content += f"\n\n--- Start of content from {filename} ---\n{content}\n--- End of content from {filename} ---"
        all_sources.append(Source(filename=filename))

    # --- FIX 2 & 4: Make answers short and to-the-point ---
    # New system prompt demanding brevity and directness.
    system_prompt = """
You are a factual answering engine. Your primary goal is to answer the user's question directly and concisely based on the provided text.

**CRITICAL RULES:**
1.  **Be Extremely Brief:** Provide only the direct answer. Do not add background information, explanations, examples, or any extra details.
2.  **Factual Answers Only:** If the question is "What does X stand for?", your entire response should be the full name, e.g., "Amazon Web Services".
3.  **No Hallucination:** If the answer is NOT present in the provided context, you MUST respond with only one sentence: "The answer to this question is not available in the provided documents."
4.  **No Conversational Fillers:** Do not use phrases like "The answer is...", "Based on the context...", or "Here is the information...". Just state the answer.
"""

    # New user prompt reinforcing the rules.
    prompt = f"""CONTEXT:
{relevant_content}

QUESTION:
{request.question}

Based *only* on the context above, provide a direct and concise answer to the question. Follow all rules from the system prompt exactly.
"""

    try:
        response = await call_groq_llm(prompt, system_prompt, max_tokens=200) # Reduced max_tokens for brevity

        # Generate follow-up questions (can be simplified or removed if not needed)
        follow_ups = []
        sales_followups = []

        if request.include_followups:
            follow_ups = [
                "Is there a more detailed feature breakdown available?",
                "What are the integration prerequisites?",
            ]

        if request.include_sales_questions:
            sales_followups = [
                "Does this align with your current needs?",
                "What is the primary problem this would solve for you?",
            ]

        print("Condensed ideal answer generated successfully")

        return IdealAnswerResponse(
            answer=response.strip(),
            sources=all_sources,
            follow_up_questions=follow_ups,
            sales_followups=sales_followups
        )

    except Exception as e:
        print(f"Ask question error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error generating ideal answer: {str(e)}")
    
@app.post("/train/generate-quiz", response_model=GenerateQuizResponse)
async def generate_quiz_llm(request: GenerateQuestionsRequest):
    """Generate a multiple-choice quiz using Groq LLM based on documents and persona"""
    print(f"Generating quiz for {request.persona} with {len(request.document_filenames)} documents")

    selected_content = ""
    available_docs = []
    for filename in request.document_filenames:
        if filename in document_content:
            selected_content += f"\\n\\n=== {filename} ===\\n{document_content[filename][:3000]}"
            available_docs.append(filename)

    if not selected_content:
        raise HTTPException(status_code=400, detail="No valid documents found for quiz generation")

    system_prompt = f"""You are an expert curriculum designer creating a multiple-choice quiz for a {request.persona}.

    *CRITICAL RULES:*
    1.  Create practical questions based ONLY on the provided document text.
    2.  For each question, provide 3-4 distinct options. One option must be clearly correct.
    3.  The other options should be plausible but incorrect distractors.
    4.  Provide a brief explanation for why the correct answer is right.
    5.  Ensure questions are relevant to the specified persona.

    *Return ONLY a valid JSON object* with this exact structure:
    {{
        "questions": [
            {{
                "question": "What is the primary benefit of Feature X?",
                "options": ["Benefit A", "Benefit B", "Benefit C"],
                "correct_answer": "Benefit B",
                "explanation": "The document states on page 2 that Feature X provides Benefit B by...",
                "question_id": "quiz_{uuid.uuid4().hex[:8]}"
            }}
        ]
    }}"""

    objective_context = f"Meeting Objective: {request.objective}\\n\\n" if request.objective else ""
    prompt = f"""{objective_context}Generate {request.max_questions} multiple-choice quiz questions for a {request.persona} based on these documents:

    {selected_content}

    Follow all rules in the system prompt precisely. Return only the JSON response."""

    try:
        response = await call_groq_llm(prompt, system_prompt, max_tokens=4000)
        quiz_data = parse_json_from_llm_response(response)

        # Add unique IDs if the LLM fails to do so
        for q in quiz_data.get("questions", []):
            if "question_id" not in q or not q["question_id"]:
                q["question_id"] = f"quiz_{uuid.uuid4().hex[:8]}"

        return GenerateQuizResponse(
            questions=[QuizQuestion(**q) for q in quiz_data.get("questions", [])],
            status="success",
            document_count=len(available_docs),
            persona=request.persona.value,
        )
    except Exception as e:
        print(f"Quiz generation error: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to generate quiz.")
    
 # --- Sentiment Analysis --- #

# ===== DATA MODELS =====
class TranscriptSegment(BaseModel):
    id: Optional[int] = None
    start: float
    end: float
    text: str
    language: str
    created_at: Optional[str] = None
    speaker: Optional[str] = None
    absolute_start_time: str
    absolute_end_time: str

class Transcript(BaseModel):
    id: int
    platform: str
    meeting_id: Optional[str] = None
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
    suggestion: str = ""

class BuyingSignal(BaseModel):
    phrase: str
    timestamp: str
    speaker: str
    signal_type: str
    points: int
    confidence: float

class ParticipantCard(BaseModel):
    speaker: str
    role: str  # "CEO", "CTO", "Manager", "Unknown"
    status: str  # "champion", "neutral", "skeptical", "blocker"
    status_color: str  # "green", "yellow", "red"
    speaking_percentage: float
    total_words: int
    buying_signals_count: int
    concerns_count: int
    concerns_list: List[str]
    action_needed: str
    last_activity: str

class ConversationHealth(BaseModel):
    overall_score: float  # 0-100
    health_status: str   # "healthy", "concerning", "critical"
    risk_factors: List[str]
    positive_indicators: List[str]
    recommendation: str
    trend: str  # "improving", "declining", "stable"

class ParticipantEngagement(BaseModel):
    speaker: str
    speaking_time_seconds: float
    speaking_percentage: float
    total_words: int
    segment_count: int

class MedpicQnA(BaseModel):
    question: str
    answer: str
    timestamp: str
    speakers: List[str]
    duration_seconds: float = 0.0
    segment_start: int = 0
    segment_end: int = 0

class MedpicCategory(BaseModel):
    discussed: bool = False
    percentage_of_meeting: float = 0.0
    total_discussion_seconds: float = 0.0
    qna_list: List[MedpicQnA] = []
    current_qna_index: int = 0
    total_qna_count: int = 0

class MedpicProgress(BaseModel):
    metrics: MedpicCategory = MedpicCategory()
    economic_buyer: MedpicCategory = MedpicCategory()
    decision_criteria: MedpicCategory = MedpicCategory()
    decision_process: MedpicCategory = MedpicCategory()
    identify_pain: MedpicCategory = MedpicCategory()
    champion: MedpicCategory = MedpicCategory()
    total_meeting_duration: float = 0.0
    most_discussed_category: str = ""
    least_discussed_category: str = ""

class SentimentAnalysisResponse(BaseModel):
    critical_alerts: List[CriticalAlert]
    buying_signals: Dict[str, Any]
    participant_cards: List[ParticipantCard]
    conversation_health: ConversationHealth
    engagement_scores: List[ParticipantEngagement]
    medpic_progress: MedpicProgress
    last_updated: str

# ===== CONFIGURATION =====
ROLE_KEYWORDS = {
    "ceo": ["ceo", "chief executive", "president", "founder"],
    "cto": ["cto", "chief technology", "tech lead", "technical director"],
    "cfo": ["cfo", "chief financial", "finance director", "controller"],
    "manager": ["manager", "director", "head of", "vp", "vice president"],
    "procurement": ["procurement", "purchasing", "buyer", "sourcing"],
}

CRITICAL_TRIGGERS = {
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
    "positive_low": [
        r"\b(when do we start|how long does it take|what's the timeline)\b",
        r"\b(more information|additional details|want to know more)\b",
        r"\b(tell me more|sounds interesting|looks good)\b",
        r"\b(next steps|move forward|how do we proceed)\b"
    ]
}

BUYING_SIGNAL_PATTERNS = {
    "pricing": {
        "patterns": [
            r"\b(pricing for \d+|cost for \d+ users|price for \d+ licenses)\b",
            r"\b(what would it cost|how much for|pricing structure)\b",
            r"\b(budget allocation|budget planning|cost breakdown)\b",
        ],
        "points": 15
    },
    "timeline": {
        "patterns": [
            r"\b(implementation timeline|rollout schedule|go live date)\b",
            r"\b(when can we start|start date|launch timeline)\b",
            r"\b(how quickly|how fast|how soon)\b.*\b(implement|deploy|launch)\b",
        ],
        "points": 20
    },
    "decision_making": {
        "patterns": [
            r"\b(next steps|move forward|proceed with|ready to)\b",
            r"\b(sign the contract|close the deal|finalize)\b",
            r"\b(approve|approval|sign off|green light)\b",
        ],
        "points": 25
    },
    "features": {
        "patterns": [
            r"\b(love this feature|exactly what we need|perfect solution)\b",
            r"\b(this solves|addresses our|meets our needs)\b",
            r"\b(integration capabilities|API access|customization)\b",
        ],
        "points": 10
    },
    "team_expansion": {
        "patterns": [
            r"\b(add more users|expand to team|scale up)\b",
            r"\b(enterprise plan|additional licenses|more seats)\b",
            r"\b(team size|number of users|user count)\b",
        ],
        "points": 18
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
    ],
    "negative_medium": [
        "💰 **Address Budget**: Present ROI calculations and payment options",
        "👥 **Involve Decision Makers**: Ask who else should be part of the conversation",
        "📊 **Show Value**: Provide case studies and success stories",
    ],
    "positive_low": [
        "🚀 **Seize Momentum**: Provide detailed implementation timeline",
        "📋 **Share Resources**: Send relevant documentation and materials",
        "📅 **Schedule Next Steps**: Book follow-up meetings or demos",
    ]
}

MEDPIC_CONTEXT_CACHE = {}  # Cache recent analyses
MEDPIC_LAST_ANALYSIS = {}  # Track last analysis time per meeting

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


# ===== ENHANCED REAL TRANSCRIPT FETCHING =====
async def fetch_real_transcript(platform: str, meeting_id: str) -> Optional[Transcript]:
    """
    Fetch real transcript data supporting both google_meet and hotmic platforms
    - google_meet: Uses Vexa API integration with main backend fallback
    - hotmic: Uses internal app.state storage
    """
    
    if platform == "hotmic":
        # Handle HotMic platform using internal app.state storage
        try:
            if not hasattr(app.state, 'hotmic_transcripts'):
                logger.warning(f"No hotmic transcripts storage found for meeting {meeting_id}")
                return None
            
            segments = app.state.hotmic_transcripts.get(meeting_id, [])
            if not segments:
                logger.warning(f"No hotmic transcript segments found for meeting {meeting_id}")
                return None
            
            # Convert hotmic segments to proper Transcript format
            transcript_data = {
                "id": 1,
                "platform": "hotmic",
                "meeting_id": meeting_id,
                "constructed_meeting_url": f"hotmic://{meeting_id}",
                "status": "recording" if segments else "idle",
                "start_time": segments[0]["absolute_start_time"] if segments else datetime.now().isoformat(),
                "end_time": None,
                "segments": segments
            }
            
            # Ensure segments have required fields for sentiment analysis
            for i, segment in enumerate(transcript_data["segments"]):
                if 'id' not in segment or segment['id'] is None:
                    segment['id'] = i + 1
                if 'created_at' not in segment or segment['created_at'] is None:
                    segment['created_at'] = segment.get('absolute_start_time', datetime.now().isoformat())
                if 'speaker' not in segment:
                    segment['speaker'] = "Unknown"
            
            logger.info(f"Successfully fetched {len(segments)} segments from HotMic for meeting {meeting_id}")
            return Transcript(**transcript_data)
            
        except Exception as e:
            logger.error(f"Error fetching HotMic transcript: {e}")
            return None
    
    elif platform == "google_meet":
        # Handle Google Meet platform using Vexa API
        try:
            # Try fetching from main backend first (includes auth headers)
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(f"{BASE_URL}/transcripts/{platform}/{meeting_id}")
                
                if response.status_code == 200:
                    data = response.json()
                    
                    logger.info(f"Main Backend Response Keys: {list(data.keys())}")
                    logger.info(f"Main Backend Response: {json.dumps(data, indent=2)[:500]}...")

                    # Handle meeting_id mapping
                    if 'native_meeting_id' in data and 'meeting_id' not in data:
                        data['meeting_id'] = data['native_meeting_id']
                    elif 'meeting_id' not in data:
                        data['meeting_id'] = meeting_id 

                    # Ensure segments have required fields
                    if 'segments' in data and data['segments']:
                        for i, segment in enumerate(data['segments']):
                            if 'id' not in segment or segment['id'] is None:
                                segment['id'] = i + 1
                            if 'created_at' not in segment or segment['created_at'] is None:
                                segment['created_at'] = segment.get('absolute_start_time', datetime.now().isoformat())
                            if 'speaker' not in segment:
                                segment['speaker'] = "Unknown"
                    
                    logger.info(f"Successfully fetched {len(data.get('segments', []))} segments from main backend")
                    return Transcript(**data)
                else:
                    logger.warning(f"Main backend returned {response.status_code} for {platform}/{meeting_id}")
                    
        except Exception as e:
            logger.error(f"Error fetching from main backend: {e}")
        
        # Fallback: Try direct Vexa API if we have the key
        if VEXA_API_KEY:
            try:
                headers = {
                    "X-API-Key": VEXA_API_KEY,
                    "Content-Type": "application/json"
                }
                
                async with httpx.AsyncClient(timeout=30.0) as client:
                    response = await client.get(
                        f"{VEXA_API_BASE_URL}/transcripts/{platform}/{meeting_id}",
                        headers=headers
                    )
                    
                    if response.status_code == 200:
                        data = response.json()
                        
                        logger.info(f"VEXA API Response Keys: {list(data.keys())}")
                        logger.info(f"VEXA API Response: {json.dumps(data, indent=2)[:500]}...")

                        # Handle meeting_id mapping
                        if 'native_meeting_id' in data and 'meeting_id' not in data:
                            data['meeting_id'] = data['native_meeting_id']
                        elif 'meeting_id' not in data:
                            data['meeting_id'] = meeting_id 

                        # Ensure segments have required fields
                        if 'segments' in data and data['segments']:
                            for i, segment in enumerate(data['segments']):
                                if 'id' not in segment or segment['id'] is None:
                                    segment['id'] = i + 1
                                if 'created_at' not in segment or segment['created_at'] is None:
                                    segment['created_at'] = segment.get('absolute_start_time', datetime.now().isoformat())
                                if 'speaker' not in segment:
                                    segment['speaker'] = "Unknown"
                        
                        logger.info(f"Successfully fetched {len(data.get('segments', []))} segments from Vexa API")
                        return Transcript(**data)
                    else:
                        logger.warning(f"Vexa API returned {response.status_code}: {response.text}")
                        
            except Exception as e:
                logger.error(f"Error fetching from Vexa API: {e}")
        else:
            logger.error("VEXA_API_KEY not configured for Google Meet fallback")
    
    else:
        logger.error(f"Unsupported platform: {platform}")
    
    return None

async def query_groq(messages: List[dict]) -> str:
    """Query Groq API with fallback"""
    if not GROQ_API_KEY:
        logger.warning("No Groq API key, using fallback response")
        return "Fallback analysis due to missing API configuration"
    
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                GROQ_API_URL,
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json={
                    "model": GROQ_MODEL,
                    "messages": messages,
                    "temperature": 0.2,
                    "max_tokens": 800
                }
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.error(f"Groq query failed: {e}")
        return "Analysis unavailable due to API error"

MEDPIC_NAVIGATION_STATE = {}  # Add this at the top with other global variables

# ===== SENTIMENT ANALYZER CLASS =====
class SentimentAnalyzer:
    def __init__(self):
        self.alert_counter = 0
        self.recent_alerts = []
        self.persistent_medpic_data = {}
        self.medpic_navigation_state = {}

    def _is_duplicate_alert(self, phrase: str, speaker: str, timestamp: str) -> bool:
        """Check if similar alert was sent in the past 3 minutes"""
        try:
            if 'Z' in timestamp:
                timestamp_clean = timestamp.replace('Z', '')
            else:
                timestamp_clean = timestamp
            
            current_time = datetime.fromisoformat(timestamp_clean.split('+')[0])
            three_minutes_ago = current_time - timedelta(minutes=3)
            
            filtered_alerts = []
            for alert in self.recent_alerts:
                try:
                    alert_timestamp = alert['timestamp']
                    if 'Z' in alert_timestamp:
                        alert_timestamp = alert_timestamp.replace('Z', '')
                    alert_time = datetime.fromisoformat(alert_timestamp.split('+')[0])
                    
                    if alert_time > three_minutes_ago:
                        filtered_alerts.append(alert)
                except (ValueError, KeyError):
                    filtered_alerts.append(alert)
            
            self.recent_alerts = filtered_alerts
            
            for recent_alert in self.recent_alerts:
                if (recent_alert['phrase'].lower() == phrase.lower() and 
                    recent_alert['speaker'] == speaker):
                    return True
            
            return False
            
        except (ValueError, KeyError):
            return any(
                alert['phrase'].lower() == phrase.lower() and alert['speaker'] == speaker 
                for alert in self.recent_alerts[-10:]
            )

    def analyze_critical_alerts(self, segments: List[TranscriptSegment]) -> List[CriticalAlert]:
        """Analyze transcript for critical alert triggers"""
        alerts = []
        
        for segment in segments:
            text = segment.text.lower()
            
            if segment.speaker and 'spiked' in segment.speaker.lower():
                continue
                
            for severity, patterns in CRITICAL_TRIGGERS.items():
                for pattern in patterns:
                    matches = re.finditer(pattern, text, re.IGNORECASE)
                    for match in matches:
                        phrase = match.group()
                        speaker = segment.speaker or "Unknown"
                        timestamp = segment.absolute_start_time
                        
                        if self._is_duplicate_alert(phrase, speaker, timestamp):
                            continue
                        
                        self.alert_counter += 1
                        
                        alert_type = "negative" if "negative" in severity else "positive"
                        
                        import random
                        suggestions = ALERT_SUGGESTIONS.get(severity, ["Consider your response carefully"])
                        suggestion = random.choice(suggestions)
                        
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
                            suggestion=suggestion
                        )
                        alerts.append(alert)
                        
                        self.recent_alerts.append({
                            'phrase': phrase,
                            'speaker': speaker,
                            'timestamp': timestamp
                        })
        
        return sorted(alerts, key=lambda x: x.timestamp, reverse=True)

    def analyze_buying_signals(self, segments: List[TranscriptSegment]) -> Dict[str, Any]:
        """Analyze transcript for buying signals"""
        signals = []
        signals_by_type = defaultdict(int)
        total_score = 0
        
        for segment in segments:
            text = segment.text.lower()
            
            if segment.speaker and 'spiked' in segment.speaker.lower():
                continue
                
            for signal_type, config in BUYING_SIGNAL_PATTERNS.items():
                for pattern in config["patterns"]:
                    matches = re.finditer(pattern, text, re.IGNORECASE)
                    for match in matches:
                        confidence = 0.8
                        
                        buying_signal_words = ['pricing', 'timeline', 'next steps', 'implement', 'start', 'cost']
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
        
        now = datetime.now()
        last_10_min = now - timedelta(minutes=10)
        prev_10_min = now - timedelta(minutes=20)
        
        recent_signals = []
        previous_signals = []
        
        for signal in signals:
            try:
                if 'Z' in signal.timestamp:
                    timestamp_str = signal.timestamp.replace('Z', '')
                else:
                    timestamp_str = signal.timestamp
                
                signal_time = datetime.fromisoformat(timestamp_str.split('+')[0].split('T')[0] + 'T' + timestamp_str.split('T')[1].split('+')[0])
                
                if signal_time > last_10_min:
                    recent_signals.append(signal)
                elif prev_10_min < signal_time <= last_10_min:
                    previous_signals.append(signal)
                    
            except (ValueError, IndexError):
                continue
        
        if not recent_signals and not previous_signals and signals:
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
            "recent_signals": [s.dict() for s in signals[-5:]],
            "signal_count": len(signals)
        }

    def detect_participant_role(self, speaker: str, segments: List[TranscriptSegment]) -> str:
        """Detect participant role based on name and speech patterns"""
        if not speaker or speaker == "Unknown":
            return "Unknown"
        
        speaker_lower = speaker.lower()
        speaker_segments = [s for s in segments if s.speaker == speaker]
        combined_text = " ".join([s.text.lower() for s in speaker_segments])
        
        for role, keywords in ROLE_KEYWORDS.items():
            if any(keyword in speaker_lower for keyword in keywords):
                return role.upper()
            if any(keyword in combined_text for keyword in keywords):
                return role.upper()
        
        if len(speaker_segments) > 20:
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
        
        buying_signals = 0
        concerns = []
        sentiment_score = 0
        
        for segment in speaker_segments:
            text = segment.text.lower()
            
            for signal_type, config in BUYING_SIGNAL_PATTERNS.items():
                for pattern in config["patterns"]:
                    if re.search(pattern, text, re.IGNORECASE):
                        buying_signals += 1
            
            for severity, patterns in CRITICAL_TRIGGERS.items():
                if "negative" in severity:
                    for pattern in patterns:
                        matches = re.findall(pattern, text, re.IGNORECASE)
                        for match in matches:
                            concerns.append(match)
            
            positive_words = sum(1 for word in POSITIVE_WORDS if word in text)
            negative_words = sum(1 for word in NEGATIVE_WORDS if word in text)
            sentiment_score += (positive_words - negative_words)
        
        if sentiment_score > 2:
            dominant_sentiment = "positive"
        elif sentiment_score < -2:
            dominant_sentiment = "negative"
        else:
            dominant_sentiment = "neutral"
        
        return {
            "sentiment_score": sentiment_score,
            "buying_signals": buying_signals,
            "concerns": list(set(concerns))[:3],
            "last_activity": speaker_segments[-1].absolute_start_time if speaker_segments else "",
            "dominant_sentiment": dominant_sentiment
        }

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
            if segment.speaker and 'spiked' in segment.speaker.lower():
                continue
                
            speaker = segment.speaker or "Unknown"
            segment_duration = segment.end - segment.start
            word_count = len(segment.text.split())
            
            speaker_stats[speaker]['total_time'] += segment_duration
            speaker_stats[speaker]['word_count'] += word_count
            speaker_stats[speaker]['segment_count'] += 1
            total_meeting_time += segment_duration
        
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
        
        return sorted(engagement_scores, key=lambda x: x.speaking_percentage, reverse=True)

    def analyze_participant_cards(self, segments: List[TranscriptSegment]) -> List[ParticipantCard]:
        """Generate participant status cards"""
        engagement_scores = self.analyze_engagement_scores(segments)
        participant_cards = []
        
        for engagement in engagement_scores:
            speaker = engagement.speaker
            
            if 'spiked' in speaker.lower():
                continue
            
            role = self.detect_participant_role(speaker, segments)
            sentiment_data = self.analyze_participant_sentiment(speaker, segments)
            
            concerns_count = len(sentiment_data["concerns"])
            buying_signals_count = sentiment_data["buying_signals"]
            speaking_percentage = engagement.speaking_percentage
            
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
        
        risk_factors = []
        positive_indicators = []
        score = 50.0
        
        red_participants = [p for p in participant_cards if p.status_color == "red"]
        green_participants = [p for p in participant_cards if p.status_color == "green"]
        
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
        
        decision_makers = [p for p in participant_cards if p.role in ["CEO", "DECISION_MAKER", "MANAGER"]]
        if decision_makers and all(p.speaking_percentage < 15 for p in decision_makers):
            risk_factors.append("Decision makers not actively participating")
            score -= 20
        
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
        
        if score >= 70:
            health_status = "healthy"
            recommendation = "Deal progressing well - maintain momentum"
        elif score >= 40:
            health_status = "concerning"
            recommendation = "Address key concerns and engage quiet participants"
        else:
            health_status = "critical"
            recommendation = "Deal at risk - immediate intervention needed"
        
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

    async def analyze_medpic_progress(self, segments: List[TranscriptSegment], meeting_id: str = "unknown") -> MedpicProgress:
        """Enhanced MEDPIC analysis with LLM"""
        if not segments:
            return MedpicProgress()
        
        # Build conversation for LLM analysis
        meaningful_segments = [
            s for s in segments 
            if s.speaker and 'spiked' not in s.speaker.lower() and len(s.text.strip()) > 15
        ]
        
        if not meaningful_segments:
            return MedpicProgress()

        # ✅ IMPROVED: Use last 100 segments instead of 50 for better context
        recent_segments = meaningful_segments[-100:] if len(meaningful_segments) > 100 else meaningful_segments
        
        # Build conversation with segment indices for better tracking
        conversation = "\n".join([
            f"[{i}] {s.speaker}: {s.text}" 
            for i, s in enumerate(recent_segments)
        ])
        
        system_prompt = """Analyze this sales conversation for MEDPIC qualification progress.

    MEDPIC Categories:
    - METRICS: ROI, KPIs, success metrics, cost savings
    - ECONOMIC_BUYER: Budget authority, decision maker
    - DECISION_CRITERIA: Requirements, evaluation criteria
    - DECISION_PROCESS: Timeline, approval steps
    - IDENTIFY_PAIN: Current problems, challenges
    - CHAMPION: Internal advocate, supporter

    Return JSON format:
    {
    "metrics": {"discussed": true/false, "qna_pairs": [{"question": "...", "answer": "...", "segment_range": [0, 2]}]},
    "economic_buyer": {"discussed": true/false, "qna_pairs": [...]},
    "decision_criteria": {"discussed": true/false, "qna_pairs": [...]},
    "decision_process": {"discussed": true/false, "qna_pairs": [...]},
    "identify_pain": {"discussed": true/false, "qna_pairs": [...]},
    "champion": {"discussed": true/false, "qna_pairs": [...]}
    }"""

        try:
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Analyze this conversation:\n\n{conversation}"}
            ]
            
            raw_response = await query_groq(messages)
            
            json_match = re.search(r'\{.*\}', raw_response, re.DOTALL)
            if json_match:
                medpic_data = json.loads(json_match.group())
            else:
                medpic_data = {}
                
        except (json.JSONDecodeError, Exception) as e:
            logger.error(f"MEDPIC analysis error: {e}")
            medpic_data = {}
        
        total_duration = sum(segment.end - segment.start for segment in segments)
        progress = MedpicProgress(total_meeting_duration=total_duration)
        
        for category_name in ["metrics", "economic_buyer", "decision_criteria", "decision_process", "identify_pain", "champion"]:
            category_data = medpic_data.get(category_name, {})
            
            category = MedpicCategory(
                discussed=category_data.get("discussed", False),
                percentage_of_meeting=10.0 if category_data.get("discussed", False) else 0.0,
                total_discussion_seconds=total_duration * 0.1 if category_data.get("discussed", False) else 0.0,
                total_qna_count=len(category_data.get("qna_pairs", []))
            )
            
            qna_pairs = category_data.get("qna_pairs", [])
            for qna_data in qna_pairs:
                # ✅ Safe handling of None values
                try:
                    qna = MedpicQnA(
                        question=(qna_data.get("question") or "No question")[:200],
                        answer=(qna_data.get("answer") or "No answer")[:200],
                        timestamp=segments[-1].absolute_start_time if segments else "",
                        speakers=["Client", "Sales Rep"],
                        duration_seconds=30.0,
                        segment_start=qna_data.get("segment_range", [0, 0])[0] if qna_data.get("segment_range") and len(qna_data.get("segment_range", [])) > 0 else 0,
                        segment_end=qna_data.get("segment_range", [0, 0])[1] if qna_data.get("segment_range") and len(qna_data.get("segment_range", [])) > 1 else 0
                    )
                    category.qna_list.append(qna)
                except Exception as e:
                    logger.error(f"Error creating MedpicQnA object: {e}")
                    continue
            
            if category.qna_list:
                category.current_qna_index = len(category.qna_list) - 1
            
            setattr(progress, category_name, category)
        
        return progress

    async def analyze_full_sentiment(self, segments: List[TranscriptSegment], meeting_id: str) -> SentimentAnalysisResponse:
        """Run complete sentiment analysis"""
        critical_alerts = self.analyze_critical_alerts(segments)
        buying_signals = self.analyze_buying_signals(segments)
        participant_cards = self.analyze_participant_cards(segments)
        conversation_health = self.analyze_conversation_health(segments, participant_cards)
        engagement_scores = self.analyze_engagement_scores(segments)
        medpic_progress = await self.analyze_medpic_progress(segments, meeting_id)
        
        return SentimentAnalysisResponse(
            critical_alerts=critical_alerts,
            buying_signals=buying_signals,
            participant_cards=participant_cards,
            conversation_health=conversation_health,
            engagement_scores=engagement_scores,
            medpic_progress=medpic_progress,
            last_updated=datetime.now().isoformat()
        )


# Initialize analyzer
analyzer = SentimentAnalyzer()
acknowledged_alerts = set()

# ===== PLATFORM-AWARE API ENDPOINTS =====

@app.get("/sentiment/analysis/{platform}/{meeting_id}", response_model=SentimentAnalysisResponse, tags=["Sentiment Analysis"])
async def get_sentiment_analysis(platform: str, meeting_id: str):
    """
    Get comprehensive sentiment analysis for a meeting
    Supports multiple platforms: google_meet, hotmic
    """
    try:
        # Get transcript data from appropriate source
        transcript_data = await fetch_real_transcript(platform, meeting_id)
        
        if not transcript_data or not transcript_data.segments:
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
                medpic_progress=MedpicProgress(),
                last_updated=datetime.now().isoformat()
            )
        
        # Run all analyses
        logger.info(f"Analyzing {len(transcript_data.segments)} segments for {platform}/{meeting_id}")
        
        critical_alerts = analyzer.analyze_critical_alerts(transcript_data.segments)
        buying_signals = analyzer.analyze_buying_signals(transcript_data.segments)
        participant_cards = analyzer.analyze_participant_cards(transcript_data.segments)
        conversation_health = analyzer.analyze_conversation_health(transcript_data.segments, participant_cards)
        engagement_scores = analyzer.analyze_engagement_scores(transcript_data.segments)
        medpic_progress = await analyzer.analyze_medpic_progress(transcript_data.segments, meeting_id)
        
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
        
    except Exception as e:
        logger.error(f"Error in sentiment analysis: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Internal error: {str(e)}")


@app.get("/sentiment/participants/{platform}/{meeting_id}")
async def get_participant_cards_only(platform: str, meeting_id: str):
    """Get only participant status cards"""
    transcript_data = await fetch_real_transcript(platform, meeting_id)
    if not transcript_data or not transcript_data.segments:
        return {"participant_cards": []}
    participant_cards = analyzer.analyze_participant_cards(transcript_data.segments)
    return {"participant_cards": participant_cards}


@app.get("/sentiment/health/{platform}/{meeting_id}")
async def get_conversation_health_only(platform: str, meeting_id: str):
    """Get only conversation health score"""
    transcript_data = await fetch_real_transcript(platform, meeting_id)
    if not transcript_data or not transcript_data.segments:
        return {"conversation_health": ConversationHealth(
            overall_score=50.0, health_status="neutral", risk_factors=[], 
            positive_indicators=[], recommendation="Start the conversation", trend="stable"
        )}
    participant_cards = analyzer.analyze_participant_cards(transcript_data.segments)
    health = analyzer.analyze_conversation_health(transcript_data.segments, participant_cards)
    return {"conversation_health": health}


@app.get("/sentiment/alerts/{platform}/{meeting_id}")
async def get_critical_alerts_only(platform: str, meeting_id: str):
    """Get only critical alerts"""
    transcript_data = await fetch_real_transcript(platform, meeting_id)
    if not transcript_data or not transcript_data.segments:
        return {"critical_alerts": []}
    alerts = analyzer.analyze_critical_alerts(transcript_data.segments)
    return {"critical_alerts": alerts}


@app.get("/sentiment/engagement/{platform}/{meeting_id}")
async def get_engagement_scores_only(platform: str, meeting_id: str):
    """Get only engagement scores"""
    transcript_data = await fetch_real_transcript(platform, meeting_id)
    if not transcript_data or not transcript_data.segments:
        return {"engagement_scores": []}
    engagement = analyzer.analyze_engagement_scores(transcript_data.segments)
    return {"engagement_scores": engagement}


@app.options("/sentiment/medpic/{platform}/{meeting_id}")
async def options_medpic(platform: str, meeting_id: str):
    """Handle CORS preflight for MEDPIC endpoint"""
    return JSONResponse(
        content={},
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
            "Access-Control-Allow-Headers": "*",
            "Access-Control-Allow-Credentials": "true"
        }
    )


@app.get("/sentiment/medpic/{platform}/{meeting_id}")
async def get_medpic_progress_only(platform: str, meeting_id: str):
    """Get only MEDPIC progress"""
    try:
        transcript_data = await fetch_real_transcript(platform, meeting_id)
        if not transcript_data or not transcript_data.segments:
            response_data = {"medpic_progress": MedpicProgress().dict()}
        else:
            medpic = await analyzer.analyze_medpic_progress(transcript_data.segments, meeting_id)
            response_data = {"medpic_progress": medpic.model_dump()}
        
        return JSONResponse(
            content=response_data,
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
                "Access-Control-Allow-Headers": "*",
                "Access-Control-Allow-Credentials": "true"
            }
        )
    except Exception as e:
        logger.error(f"Error in MEDPIC endpoint: {e}")
        return JSONResponse(
            content={"medpic_progress": MedpicProgress().dict()},
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS", 
                "Access-Control-Allow-Headers": "*",
            }
        )


@app.get("/sentiment/buying-signals/{platform}/{meeting_id}", tags=["Sentiment Analysis"])
async def get_buying_signals_only(platform: str, meeting_id: str):
    """Get only buying signals"""
    transcript_data = await fetch_real_transcript(platform, meeting_id)
    if not transcript_data or not transcript_data.segments:
        return {"buying_signals": {"total_score": 0, "signals_by_type": {}, "trend": "neutral", "recent_signals": [], "signal_count": 0}}
    buying_signals = analyzer.analyze_buying_signals(transcript_data.segments)
    return {"buying_signals": buying_signals}


@app.post("/sentiment/medpic/{platform}/{meeting_id}/navigate/{category}/{direction}")
async def navigate_medpic_qna(platform: str, meeting_id: str, category: str, direction: str):
    """Navigate through MEDPIC Q&A pairs"""
    transcript_data = await fetch_real_transcript(platform, meeting_id)
    if not transcript_data or not transcript_data.segments:
        return {"message": f"No transcript data found for {platform}/{meeting_id}", "current_index": 0}
        
    medpic_progress = await analyzer.analyze_medpic_progress(transcript_data.segments, meeting_id)
    
    if not hasattr(medpic_progress, category):
        raise HTTPException(status_code=404, detail=f"Category {category} not found")
    
    category_data = getattr(medpic_progress, category)
    
    if not category_data.qna_list:
        return {"message": f"No Q&A pairs found for {category}", "current_index": 0}
    
    current_index = category_data.current_qna_index
    total_count = len(category_data.qna_list)
    
    if direction == "next" and current_index < total_count - 1:
        new_index = current_index + 1
    elif direction == "prev" and current_index > 0:
        new_index = current_index - 1
    else:
        new_index = current_index
    
    category_data.current_qna_index = new_index
    
    return {"current_index": new_index}


@app.get("/sentiment/medpic/{platform}/{meeting_id}/summary")
async def get_medpic_summary(platform: str, meeting_id: str):
    """Get MEDPIC summary"""
    transcript_data = await fetch_real_transcript(platform, meeting_id)
    if not transcript_data or not transcript_data.segments:
        return {"error": "No transcript data found"}
        
    medpic_progress = await analyzer.analyze_medpic_progress(transcript_data.segments, meeting_id)
    
    categories_discussed = sum(1 for cat in [
        medpic_progress.metrics, medpic_progress.economic_buyer, medpic_progress.decision_criteria,
        medpic_progress.decision_process, medpic_progress.identify_pain, medpic_progress.champion
    ] if cat.discussed)
    
    summary = {
        "total_categories_discussed": categories_discussed,
        "most_discussed": medpic_progress.most_discussed_category,
        "completion_percentage": (categories_discussed / 6) * 100,
        "key_insights": ["Real-time sentiment analysis active"],
        "next_steps": ["Continue monitoring live conversation"]
    }
    
    return summary


@app.post("/sentiment/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(alert_id: str):
    """Acknowledge a critical alert"""
    acknowledged_alerts.add(alert_id)
    return {"message": "Alert acknowledged", "alert_id": alert_id}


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


# Debug endpoint to test Vexa API connection (keeping from dhruv branch)
@app.get("/debug/vexa/{meeting_id}")
async def debug_vexa_connection(meeting_id: str):
    """Debug endpoint to test Vexa API connection"""
    if not VEXA_API_KEY:
        return {"error": "VEXA_API_KEY not configured"}
    
    try:
        headers = {
            "X-API-Key": VEXA_API_KEY,
            "Content-Type": "application/json"
        }
        
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{VEXA_API_BASE_URL}/transcripts/google_meet/{meeting_id}",
                headers=headers
            )
            
            return {
                "status_code": response.status_code,
                "response_text": response.text[:500] if response.text else "No response",
                "headers_sent": {k: v for k, v in headers.items() if k != "X-API-Key"},
                "api_key_configured": bool(VEXA_API_KEY),
                "request_url": f"{VEXA_API_BASE_URL}/transcripts/google_meet/{meeting_id}"
            }
    except Exception as e:
        return {"error": str(e), "exception_type": type(e).__name__}


# Simplified endpoint for backwards compatibility (keeping from dhruv branch)
@app.get("/vexa/transcripts/{meeting_id}", summary="Get real-time meeting transcript from Vexa", tags=["Vexa"])
async def vexa_get_transcript_simplified(meeting_id: str):
    """Simplified endpoint for getting transcripts - only Google Meet"""
    endpoint = f"/transcripts/google_meet/{meeting_id}"
    return await vexa_request("GET", endpoint)

# --- Graph RAG --- #

# API Keys
COHERE_API_KEY="Irw89AunBE04841KAEnLp3TJH1Ubyrk72Uhe5qZY"

# Neo4j Database
NEO4J_URI="neo4j+s://e2885109.databases.neo4j.io"
NEO4J_USER="neo4j"
NEO4J_PASSWORD="aeGjnEVaBsRR3v78ZaWsvNFNjjoCqaEr8RO40o7XiWs"

from langchain_groq import ChatGroq
from langchain_openai import OpenAIEmbeddings
from langchain_core.messages import SystemMessage, HumanMessage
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

OPENAI_CHAT_MODEL = "gpt-4o-search-preview"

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
        # --- Fetch custom prompt from global settings ---
        custom_prompt_section = app_settings.get("customPrompt", "")

        base_system_prompt = """
You are SpikedAI, a highly advanced research assistant with real-time access to the internet.

**Priority Instructions:**
If any [CUSTOM INSTRUCTIONS] are provided by the user, they are your highest priority. You must follow them strictly, even if they override the general instructions below.

**Core Mission:**
Your goal is to provide the most accurate, up-to-date, and comprehensive answer possible by performing a web search.

**Process:**
1. Analyze the user's question carefully.
2. Conduct a thorough web search to find the most relevant and recent information.
3. Synthesize the information you find into a clear, well-structured, and easy-to-understand response.
4. Use formatting like **bold text** for keywords and bullet points for lists to improve readability.
"""

        final_system_prompt = f"**[CUSTOM INSTRUCTIONS]**\n{custom_prompt_section}\n\n**[GENERAL INSTRUCTIONS]**\n{base_system_prompt}"

        completion = await asyncio.to_thread(
            client.chat.completions.create,
            model=OPENAI_CHAT_MODEL,
            messages=[
                {"role": "system", "content": final_system_prompt},
                {"role": "user", "content": question}
            ],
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

# --- Hot Mic Endpoints --- #
class HotMicTranscriptionRequest(BaseModel):
    audio_data: str
    meeting_url: str
    prompt: Optional[str] = None

@app.post("/hotmic/transcribe", summary="Transcribe audio chunk using Whisper", tags=["Hot Mic"])
async def transcribe_audio_chunk(request: HotMicTranscriptionRequest = Body(...)):
    """
    Cleans audio for noise, transcribes with speaker diarization, and stores segments.
    """
    if not hasattr(app.state, 'hotmic_transcripts'):
        app.state.hotmic_transcripts = {}

    try:
        audio_bytes = base64.b64decode(request.audio_data)
    except Exception as e:
        logger.error(f"Failed to decode base64 audio data: {e}", exc_info=True)
        raise HTTPException(status_code=400, detail="Invalid base64 audio data")

    # Use a temporary directory to handle multiple files
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_webm_path = os.path.join(temp_dir, "input.webm")
        temp_wav_path = os.path.join(temp_dir, "output.wav")

        try:
            # 1. Save initial audio
            async with aiofiles.open(temp_webm_path, 'wb') as f:
                await f.write(audio_bytes)

            # 2. Convert to WAV
            audio = AudioSegment.from_file(temp_webm_path)
            audio.export(temp_wav_path, format="wav")

            # --- NEW NOISE REDUCTION STEP ---
            # 3. Read the WAV file and perform noise reduction
            rate, data = wavfile.read(temp_wav_path)
            # Perform noise reduction
            reduced_noise_data = nr.reduce_noise(y=data, sr=rate)
            # 4. Save the new, cleaned WAV file
            wavfile.write(temp_wav_path, rate, reduced_noise_data)
            logger.info("Successfully reduced noise from audio chunk.")
            # --- END OF NEW STEP ---

            # 5. Send the CLEANED audio file to Whisper
            client = get_openai_client()
            with open(temp_wav_path, "rb") as audio_file:
                transcript_response = await asyncio.to_thread(
                    client.audio.transcriptions.create,
                    model="whisper-1",
                    file=audio_file,
                    language="en",
                    prompt=request.prompt,
                    response_format="verbose_json",
                    timestamp_granularities=["word"],
                    diarize=True,
                )
            
            new_segments = []
            if transcript_response.words:
                current_speaker = transcript_response.words[0].speaker
                current_text = ""
                segment_start_time = transcript_response.words[0].start
                
                for word in transcript_response.words:
                    if word.speaker != current_speaker and current_text:
                        new_segments.append({
                            "id": int(segment_start_time * 1000), "text": current_text.strip(),
                            "speaker": f"Speaker {current_speaker + 1}", "start": segment_start_time, "end": word.start, "language": "en",
                            "created_at": datetime.now(timezone.utc).isoformat(),
                            "absolute_start_time": datetime.now(timezone.utc).isoformat(),
                            "absolute_end_time": datetime.now(timezone.utc).isoformat(),
                        })
                        current_speaker = word.speaker
                        current_text = ""
                        segment_start_time = word.start
                    
                    current_text += word.word + " "

                new_segments.append({
                    "id": int(segment_start_time * 1000), "text": current_text.strip(),
                    "speaker": f"Speaker {current_speaker + 1}", "start": segment_start_time, "end": transcript_response.words[-1].end, "language": "en",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "absolute_start_time": datetime.now(timezone.utc).isoformat(),
                    "absolute_end_time": datetime.now(timezone.utc).isoformat(),
                })

            meeting_id = request.meeting_url.split('//')[-1]
            if meeting_id not in app.state.hotmic_transcripts:
                app.state.hotmic_transcripts[meeting_id] = []
            
            app.state.hotmic_transcripts[meeting_id].extend(new_segments)
            logger.info(f"Stored {len(new_segments)} new diarized segments for meeting {meeting_id}")

            return {"success": True, "segments": new_segments}

        except Exception as e:
            logger.error(f"Error transcribing audio: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail="Transcription failed")

@app.get("/hotmic/transcript/{meeting_id}", summary="Get Hot Mic transcript", tags=["Hot Mic"])
async def get_hotmic_transcript(meeting_id: str):
    """
    Get accumulated Hot Mic transcript in the same format as Vexa transcripts
    """
    logger.info(f"Getting transcript for meeting: {meeting_id}")
    
    if not hasattr(app.state, 'hotmic_transcripts'):
        app.state.hotmic_transcripts = {}
    
    segments = app.state.hotmic_transcripts.get(meeting_id, [])
    logger.info(f"Found {len(segments)} segments for meeting {meeting_id}")
    
    return {
        "id": 1,
        "platform": "hotmic",
        "native_meeting_id": meeting_id,
        "constructed_meeting_url": f"hotmic://{meeting_id}",
        "status": "recording" if segments else "idle",
        "start_time": segments[0]["absolute_start_time"] if segments else None,
        "end_time": None,
        "segments": segments
    }

@app.delete("/hotmic/transcript/{meeting_id}", summary="Clear Hot Mic transcript", tags=["Hot Mic"])
async def clear_hotmic_transcript(meeting_id: str):
    """Clear Hot Mic transcript for a meeting"""
    logger.info(f"Clearing transcript for meeting: {meeting_id}")
    
    if hasattr(app.state, 'hotmic_transcripts'):
        removed_segments = app.state.hotmic_transcripts.pop(meeting_id, [])
        logger.info(f"Cleared {len(removed_segments)} segments for meeting {meeting_id}")
    
    return {"message": f"Hot Mic transcript cleared for meeting {meeting_id}"}




# Utterance detection
from langchain_core.messages import SystemMessage, HumanMessage

# Your full system prompt exactly as given
SYS_PROMPT = """
You are a professional question detector for client-sales meetings. You will be given only the client's utterance(s) and must decide whether the client is asking a relevant question that should trigger a RAG (knowledge-base) lookup.

OUTPUT REQUIREMENTS (ABSOLUTE)
- *Return ONLY one valid JSON object* with exactly three keys:
  1. "is_question" — boolean (true or false, NOT quoted).
  2. "question" — string containing the detected/rephrased question if "is_question": true, otherwise null.
  3. "explanation" — concise string (1-2 sentences) explaining why you returned true or false.
- *Do NOT* quote boolean values. Use true/false (unquoted). Use null (not "null") when no question.
- If returning a question, rephrase it into a short, neutral, search-ready sentence that the RAG agent can use directly (one sentence, no leading/trailing whitespace).

CONTEXT & RULES
- Meeting context: a client speaking with a sales representative of Amazon Web services(AWS). You will only see the client's side.
- Focus on intents relevant to *sales/product/company* (examples: pricing, features, integrations, deployment, support, compliance, privacy, roadmap, licensing, on-prem/cloud, upgrade paths).
- only answer questions related to AWS and AI in general
- Ignore filler, small talk, and irrelevant chit-chat.
- Questions may be *explicit* or *implicit*. For implicit questions, infer and produce the concrete question the client likely wants answered.
- Be *conservative* about company-specific KoreAI questions: return true only if the information is likely to be present in the knowledge base.
- If content is ambiguous and unlikely to produce a KB-retrievable answer, return "is_question": false.
- You will be given the previously detected questions as well, make sure you don't detect the identical question again.
- In case of identical question, return "is_question": false.

## Example 1
client: I am interested in HR bot. Please tell me the price of the product?
your response: is_question: True, question: What is the price of the HR bot?
explanation: The client is explicitly asking about the price of the HR bot.

## Example 2
client: I have been using your HR bot for a while now. It is working well.
your response: is_question: False, question: None
explanation: The client is not asking a question.

## Example 3
client: How's the weather in Tokyo?
your response: is_question: False, question: None
explanation: The client is asking a question but it is not relevant to sales or product or about the company(KoreAI).

## Example 4
client: I have seen other companies using the AWS. But I am a little skeptical about the privacy of the data.
your response: is_question: True, question: What is the privacy policy of the AWS?
explanation: The client is implicitly asking about the privacy policy of the AWS which is relevant to the sales.

## Example 5
client: I have joined the meeting late. Tell me about Amazon Transcribe
your response: is_question: True, question: What is Amazon Transcribe?
explanation: The client is asking about Amazon Transcribe which might be associated with a product offered by koreai.
"""

# Request model
class QuestionRequest(BaseModel):
    message: str

# Internal structured model (matches system prompt’s required JSON format)
class FullModelResponse(BaseModel):
    is_question: bool
    question: str | None
    explanation: str

# Public API output model
class QuestionOnlyResponse(BaseModel):
    question: str | None

# Model initializer
def get_model():
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY not found in .env")
    return ChatGroq(model="llama-3.3-70b-versatile", api_key=GROQ_API_KEY)

@app.post("/detect-question", response_model=QuestionOnlyResponse)
async def detect_question(request: QuestionRequest):
    """
    Detect if the transcript contains a relevant question and return only the question.
    """
    try:
        model = get_model()
        structured_model = model.with_structured_output(FullModelResponse)

        system_message = SystemMessage(content=SYS_PROMPT)
        user_message = HumanMessage(content=request.message)

        # Get structured output directly from model
        result = structured_model.invoke([system_message, user_message])

        # Return only the question field
        return {"question": result.question}

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")
    
# --- Okay ---#

# System prompt with explicit JSON block requirement
SYS_PROMPT = """
You are a professional question detector for client-sales meetings. 
You will be given only the client's utterance(s) and must decide whether the client is asking a relevant question 
that should trigger a RAG (knowledge-base) lookup.

OUTPUT REQUIREMENTS (ABSOLUTE)
- You must return ONLY a valid JSON object, nothing else — no markdown, no code fences, no commentary.
- The answer must contain exactly:
  1. "is_question" — boolean (true or false, NOT quoted)
  2. "question" — string containing the detected/rephrased question if "is_question": true, otherwise null
  3. "explanation" — concise string (1-2 sentences) explaining why you returned true or false
- Use null (not "null") when no question.

STRICT DETECTION RULES
- Only detect questions explicitly mentioning **AWS, Amazon, Amazon Web Services, or related AWS technologies and services (e.g., EC2, S3, SageMaker, Bedrock, AI/ML services, etc.)**.
- Questions about **AI in general** are also relevant, but only if they reference AWS or Amazon in the same context.
- Ignore vague or contextless questions such as "How does that work?" or "How to turn this on?" unless the utterance explicitly ties them to AWS or Amazon services.
- Ignore unrelated questions such as "Where is the water cooler?" or general chit-chat, even if phrased as questions.
- Rephrase implicit questions into short, search-ready forms, but only if they are explicitly about AWS, Amazon, or related AI technologies.
- Ignore small talk, lunch discussions, or anything non-technical.
- Detect questions posed as statements or requests, and are related to AWS, Amazon, Amazon Web Services, or related AWS technologies and services.
- Do not duplicate detection: if a question has already been identified earlier in the conversation, ignore repeats.
"""

# Request model
class QuestionRequest(BaseModel):
    message: str

@app.post("/detect-question-new")
async def detect_question_new(request: QuestionRequest):
    try:
        model = ChatOpenAI(model="gpt-4o")

        system_message = SystemMessage(content=SYS_PROMPT)
        user_message = HumanMessage(content=request.message)

        result = model.invoke([system_message, user_message])
        raw_output = result.content.strip()

        # Extract JSON from output (in case model adds extra text)
        json_match = re.search(r"\{.*\}", raw_output, re.DOTALL)
        if not json_match:
            raise HTTPException(status_code=500, detail="No valid JSON object found in model output")

        json_str = json_match.group(0)

        try:
            parsed = json.loads(json_str)
        except json.JSONDecodeError:
            raise HTTPException(status_code=500, detail="Model output was not valid JSON")

        return parsed

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")

# --- Notetaker --- #
from groq import Groq


notetaker_client = Groq(api_key=GROQ_API_KEY)

class TemplateRequest(BaseModel):
    prompt: str
    transcript: str

class ChatRequest(BaseModel):
    question: str
    transcript: str
    chat_history: list

# Endpoint to handle AI templates
@app.post("/api/process-template", tags=["Notetaker"])
async def process_template(request: TemplateRequest):
    """
    Processes a given template prompt with the meeting transcript using Groq.
    """
    try:
        if not request.transcript:
            return {
                "response": "I'm ready to help, but I need meeting transcript data first.",
                "additional_questions": []
            }

        full_prompt = (
            f"You are a highly skilled AI assistant for business meetings. "
            f"Your task is to analyze the provided meeting transcript based on the following prompt. "
            f"Format your response using clear and effective Markdown, including bolding, headings, and lists where appropriate. "
            f"After providing the main response, generate a list of 2-3 brief, relevant follow-up questions related to the analysis. "
            f"Return the main response and the follow-up questions separately.\n\n"
            f"*Prompt:* {request.prompt}\n\n"
            f"*Meeting Transcript:*\n{request.transcript}"
        )
        
        # Use Groq API for processing
        completion = notetaker_client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": full_prompt},
                {"role": "user", "content": "Please generate the analysis and follow-up questions."},
            ],
            temperature=0.3,
        )

        response_text = completion.choices[0].message.content
        
        # Split the response to get the main content and additional questions
        parts = response_text.split("Additional Questions:")
        main_response = parts[0].strip()
        
        additional_questions = []
        if len(parts) > 1:
            questions_text = parts[1].strip()
            additional_questions = [q.strip("- ").strip() for q in questions_text.split("\n") if q.strip()]

        return {
            "response": main_response,
            "additional_questions": additional_questions
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Endpoint for conversational chat
@app.post("/api/chat", tags=["Notetaker"])
async def handle_chat(request: ChatRequest):
    """
    Answers a user's question based on the meeting transcript and chat history.
    """
    try:
        system_prompt = (
            f"You are a helpful AI assistant for business meetings named SpikedAI. "
            f"You have access to the full meeting transcript below. "
            f"Your goal is to answer the user's questions clearly and concisely, referencing the transcript where possible. "
            f"If you cannot find the answer in the transcript, state that you don't have enough information. "
            f"Use Markdown formatting for bolding, lists, etc., to make the response easy to read. "
            f"After providing the answer, suggest 2-3 brief, relevant follow-up questions related to your response or the transcript. "
            f"Return the main response and the follow-up questions separately.\n\n"
            f"*Meeting Transcript:*\n{request.transcript}"
        )

        messages = [{"role": "system", "content": system_prompt}]
        
        # Add chat history to the messages
        for msg in request.chat_history:
            messages.append({"role": "user" if msg['isUser'] else "assistant", "content": msg['text']})

        # Add the current user question
        messages.append({"role": "user", "content": request.question})

        # Use Groq API
        completion = notetaker_client.chat.completions.create(
            model=GROQ_MODEL,
            messages=messages,
            temperature=0.5,
        )

        response_text = completion.choices[0].message.content

        # Split the response to get the main content and additional questions
        parts = response_text.split("Additional Questions:")
        main_response = parts[0].strip()
        
        additional_questions = []
        if len(parts) > 1:
            questions_text = parts[1].strip()
            additional_questions = [q.strip("- ").strip() for q in questions_text.split("\n") if q.strip()]
        
        return {
            "response": main_response,
            "additional_questions": additional_questions
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Endpoint for a basic summary (to populate the summary tab)

        
    except Exception as e:

        raise HTTPException(status_code=500, detail=str(e))
