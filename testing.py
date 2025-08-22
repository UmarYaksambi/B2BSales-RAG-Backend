import os
import sys
import asyncio
import logging
import tempfile
import traceback
import re
import json
from pathlib import Path
from typing import List, Optional, Dict, AsyncGenerator
from contextlib import asynccontextmanager
from urllib.parse import urlparse, quote
from uuid import uuid4

import fitz  # PyMuPDF
import docx
import openpyxl
from pptx import Presentation
import pytesseract
from pdf2image import convert_from_path
import numpy as np
import tiktoken
import torch
from transformers import AutoTokenizer, AutoModel
from fastapi import FastAPI, HTTPException, UploadFile, File, BackgroundTasks, Depends, Header, Request, Form
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, HttpUrl
import openai
from supabase import create_client, Client
from dotenv import load_dotenv
from trafilatura import extract
from google.cloud import storage
from bs4 import BeautifulSoup
import httpx

# --- Basic Setup ---
load_dotenv()
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    stream=sys.stdout
)
logger = logging.getLogger(__name__)

# --- Configuration ---
CHUNK_SIZE = 300
OVERLAP_SIZE = 50
TOP_K = 6
EMBEDDING_MODEL_NAME = "intfloat/e5-large-v2"
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".xls", ".pptx", ".ppt", ".html"}
GCS_BUCKET_NAME = os.getenv("GCS_BUCKET_NAME")
GCS_DOCS_PREFIX = "testing/"
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama-3.3-70b-versatile"
OPENAI_CHAT_MODEL = "gpt-4o-search-preview"
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")
CHUNK_INSERT_BATCH_SIZE = 100 

# --- Default Test User (for development/testing) ---

DEFAULT_TEST_USER_ID = "fd3ff615-b248-4e8f-84f1-ff458bf30d48"

# --- Global State & Clients ---
openai_client = None
embedding_tokenizer = None
embedding_model = None
supabase: Optional[Client] = None
gcs_client: Optional[storage.Client] = None
tokenizer = tiktoken.get_encoding("cl100k_base")
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# --- Pydantic Models ---
class UploadResponse(BaseModel):
    message: str
    source_id: str
    filename: str

class CrawlResponse(BaseModel):
    message: str
    source_id: str
    url: str

class StatusResponse(BaseModel):
    source_id: str = Field(..., alias="id")
    status: str = Field(..., alias="ingestion_status")
    filename: Optional[str] = None
    url: Optional[str] = None
    error_message: Optional[str] = None
    created_at: str
    updated_at: str

    class Config:
        populate_by_name = True

class DocumentResponse(BaseModel):
    id: str
    filename: str
    url: str
    created_at: str
    description: Optional[str] = None
    spaces: Optional[List[str]] = Field(default_factory=list)

class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)

class AskResponse(BaseModel):
    answer: str
    sources: List[Dict[str, str]]

class SettingsModel(BaseModel):
    bot_name: str = Field(default="SpikedAI", alias="botName")
    selected_persona: str = Field(default="balanced", alias="selectedPersona")
    custom_prompt: Optional[str] = Field(default="", alias="customPrompt")

class UpdateSourceRequest(BaseModel):
    description: Optional[str] = None
    spaces: Optional[List[str]] = None 

class AskBeyondResponse(BaseModel):
    answer: str
    question: str

class CrawlRequest(BaseModel):
    url: HttpUrl
    description: Optional[str] = None
    spaces: Optional[List[str]] = Field(default_factory=list)

# --- Authentication & User Management ---
async def get_user_id_from_token(request: Request) -> str:
    """
    Validates the bearer token from the Authorization header and returns the user ID.
    Falls back to a default test user if no token is provided for easier development.
    """
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        logger.warning("No Authorization header found. Falling back to default test user.")
        return DEFAULT_TEST_USER_ID

    try:
        scheme, token = auth_header.split()
        if scheme.lower() != "bearer":
            raise HTTPException(status_code=401, detail="Invalid authentication scheme.")

        # In a real app, you would validate the token against your auth provider
        # For this example, we'll assume the token is the user_id or use a Supabase session
        user_response = await asyncio.to_thread(supabase.auth.get_user, token)
        if not user_response.user:
            raise HTTPException(status_code=401, detail="Invalid or expired token.")
        
        return user_response.user.id
    except Exception as e:
        logger.error(f"Authentication failed: {e}", exc_info=True)
        # Fallback for cases where the token might be invalid during testing
        # Or if the supabase client fails.
        logger.warning("Authentication failed. Falling back to default test user.")
        return DEFAULT_TEST_USER_ID

async def get_current_user_settings(user_id: str = Depends(get_user_id_from_token)) -> SettingsModel:
    """Retrieves settings for the current user from Supabase."""
    try:
        response = supabase.table("user_configs").select("bot_name, selected_persona, custom_prompt").eq("user_id", user_id).single().execute()
        if response.data:
            return SettingsModel(
                botName=response.data.get("bot_name", "SpikedAI"),
                selectedPersona=response.data.get("selected_persona", "balanced"),
                customPrompt=response.data.get("custom_prompt", "")
            )
        return SettingsModel() # Return default if no settings found
    except Exception:
        # This can happen if .single() finds no record.
        return SettingsModel()

# --- FastAPI Lifespan (Startup/Shutdown) ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manages application startup and shutdown events."""
    global supabase, embedding_tokenizer, embedding_model, gcs_client
    logger.info("API Lifespan: Startup sequence initiated.")
    try:
        supabase_url = os.getenv("SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_KEY")
        if not supabase_url or not supabase_key:
            raise ValueError("SUPABASE_URL and SUPABASE_KEY must be set.")
        supabase = create_client(supabase_url, supabase_key)
        logger.info("Supabase client initialized.")

        if not GCS_BUCKET_NAME:
            raise ValueError("GCS_BUCKET_NAME must be set.")
        gcs_client = storage.Client()
        logger.info("Google Cloud Storage client initialized.")

        logger.info(f"Loading embedding model '{EMBEDDING_MODEL_NAME}' onto device '{device}'")
        embedding_tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL_NAME)
        embedding_model = AutoModel.from_pretrained(EMBEDDING_MODEL_NAME).to(device).eval()
        logger.info("Embedding model loaded successfully.")

        tesseract_cmd = os.getenv("TESSERT_CMD")
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
            logger.info(f"Tesseract executable path set to: {tesseract_cmd}")

        yield
    except Exception as e:
        logger.critical(f"API Lifespan: FATAL STARTUP ERROR: {e}", exc_info=True)
        raise
    finally:
        logger.info("API Lifespan: Shutdown complete.")

app = FastAPI(
    title="Vector Store API with Supabase",
    version="2.1.0",
    description="Refactored API with robust auth and batch processing.",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Sources"],
)

# --- Core Helper Functions ---
def average_pool(last_hidden_states, attention_mask):
    last_hidden = last_hidden_states.masked_fill(~attention_mask[..., None].bool(), 0.0)
    return last_hidden.sum(dim=1) / attention_mask.sum(dim=1)[..., None]

async def get_embeddings(texts: List[str]) -> np.ndarray:
    if not texts: return np.array([])
    prefixed_texts = [f"passage: {text.strip()}" for text in texts if text and text.strip()]
    if not prefixed_texts: return np.array([])
    batch_dict = embedding_tokenizer(prefixed_texts, max_length=512, padding=True, truncation=True, return_tensors='pt').to(device)
    
    def compute_embeddings_sync(model, batch):
        with torch.no_grad():
            return model(**batch)
            
    outputs = await asyncio.to_thread(compute_embeddings_sync, embedding_model, batch_dict)
    embeddings = average_pool(outputs.last_hidden_state, batch_dict['attention_mask'])
    embeddings = torch.nn.functional.normalize(embeddings, p=2, dim=1)
    return embeddings.cpu().numpy().astype(np.float32)

def chunk_text(text: str) -> List[str]:
    if not text: return []
    tokens = tokenizer.encode(text)
    chunks_by_tokens = [tokens[i:i + CHUNK_SIZE] for i in range(0, len(tokens), CHUNK_SIZE - OVERLAP_SIZE)]
    return [tokenizer.decode(chunk) for chunk in chunks_by_tokens]

def extract_text_from_file(file_path: Path) -> str:
    ext = file_path.suffix.lower()
    text = ""
    try:
        if ext == ".pdf":
            doc = fitz.open(str(file_path))
            for page_num, page in enumerate(doc):
                page_text = page.get_text("text")
                if page_text.strip():
                    text += f"\n--- Page {page_num + 1} ---\n{page_text}"
                else: # Attempt OCR for image-based pages
                    images = convert_from_path(str(file_path), first_page=page_num + 1, last_page=page_num + 1)
                    if images:
                        ocr_text = pytesseract.image_to_string(images[0])
                        if ocr_text.strip():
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
                    shape.text_frame.text for shape in slide.shapes
                    if hasattr(shape, "text_frame") and shape.text_frame and shape.text_frame.text.strip()
                ]
                if slide_text: text += "\n".join(slide_text) + "\n"
        elif ext == ".html":
            html_content = file_path.read_text(encoding='utf-8')
            extracted_text = extract(html_content, include_comments=False, include_tables=True)
            if extracted_text:
                text = extracted_text
            else: # Fallback to BeautifulSoup
                soup = BeautifulSoup(html_content, 'html.parser')
                text = soup.get_text(separator='\n', strip=True)
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported file format: {ext}")

        if not text.strip():
            logger.warning(f"No extractable text found in {file_path.name}")
        return text.strip()

    except Exception as e:
        logger.error(f"Failed to extract text from {file_path.name}: {e}", exc_info=True)
        if isinstance(e, HTTPException): raise
        raise HTTPException(status_code=500, detail=f"Error processing file {file_path.name}")

async def stream_groq_response(messages: List[dict]) -> AsyncGenerator[str, None]:
    """Queries the Groq API and streams the response."""
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST",
                GROQ_API_URL,
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json={"model": GROQ_MODEL, "messages": messages, "temperature": 0.2, "max_tokens": 4096, "stream": True}
            ) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes():
                    if chunk:
                        chunk_str = chunk.decode('utf-8')
                        for line in chunk_str.splitlines():
                            if line.startswith("data:"):
                                data = line[len("data: "):]
                                if data.strip() == "[DONE]": break
                                try:
                                    delta = json.loads(data)
                                    content = delta['choices'][0]['delta'].get('content')
                                    if content: yield content
                                except json.JSONDecodeError: continue
    except Exception as e:
        logger.error(f"Groq stream failed: {e}", exc_info=True)
        yield "Error: Failed to get response from language model."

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
    except httpx.RequestError as e:
        logger.error(f"Network error fetching {url}: {e}")
        raise HTTPException(status_code=400, detail=f"Could not fetch the URL: {e}")

def extract_text_from_html(html: str) -> str:
    """Extracts clean text from HTML content."""
    extracted_text = extract(html, include_comments=False, include_tables=True)
    if extracted_text:
        return extracted_text.strip()
    # Fallback to BeautifulSoup if trafilatura fails
    soup = BeautifulSoup(html, 'html.parser')
    return soup.get_text(separator='\n', strip=True)

def get_openai_client() -> openai.OpenAI:
    """Initializes and returns a thread-safe OpenAI client."""
    global openai_client
    if openai_client is None:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY environment variable is not set.")
        openai_client = openai.OpenAI(api_key=api_key)
    return openai_client

# --- Background Processing Functions ---
async def process_document_background(source_id: str, user_id: str, file_path_str: str, gcs_object_name: str):
    """
    Background task to process a document: upload to GCS, extract text,
    create chunks, generate embeddings, and insert into Supabase in batches.
    """
    file_path = Path(file_path_str)
    try:
        logger.info(f"[{source_id}] Starting background processing for user '{user_id}'.")
        supabase.table("sources").update({"ingestion_status": "PROCESSING"}).eq("id", source_id).execute()

        # 1. Upload to GCS
        bucket = gcs_client.bucket(GCS_BUCKET_NAME)
        blob = bucket.blob(gcs_object_name)
        await asyncio.to_thread(blob.upload_from_filename, file_path_str)
        logger.info(f"[{source_id}] File uploaded to GCS at '{gcs_object_name}'.")

        # 2. Extract Text
        full_text = extract_text_from_file(file_path)
        if not full_text:
            raise ValueError("Document yielded no text after extraction.")
        
        # 3. Create Chunks
        text_chunks = chunk_text(full_text)
        if not text_chunks:
            raise ValueError("Document yielded no text chunks.")
        logger.info(f"[{source_id}] Text extracted and split into {len(text_chunks)} chunks.")

        # 4. Generate Embeddings and Insert in Batches
        total_chunks = len(text_chunks)
        for i in range(0, total_chunks, CHUNK_INSERT_BATCH_SIZE):
            batch_chunks = text_chunks[i:i + CHUNK_INSERT_BATCH_SIZE]
            embeddings = await get_embeddings(batch_chunks)
            
            chunks_to_insert = [
                {
                    "source_id": source_id,
                    "content": chunk,
                    "embedding": embedding.tolist(),
                    "chunk_metadata": {},  
                    "retrieval_count": 0  
                } for chunk, embedding in zip(batch_chunks, embeddings)
            ]
            
            supabase.table("chunks").insert(chunks_to_insert).execute()
            logger.info(f"[{source_id}] Inserted batch {i//CHUNK_INSERT_BATCH_SIZE + 1}/{(total_chunks + CHUNK_INSERT_BATCH_SIZE - 1)//CHUNK_INSERT_BATCH_SIZE}")

        supabase.table("sources").update({"ingestion_status": "COMPLETED", "updated_at": "now()"}).eq("id", source_id).execute()
        logger.info(f"[{source_id}] Processing completed successfully.")

    except Exception as e:
        logger.error(f"[{source_id}] Background processing failed: {e}", exc_info=True)
        error_message = f"An unexpected error occurred: {traceback.format_exc()}"
        supabase.table("sources").update({"ingestion_status": "FAILED", "error_message": error_message}).eq("id", source_id).execute()
    finally:
        if os.path.exists(file_path_str):
            os.remove(file_path_str)
            logger.info(f"[{source_id}] Cleaned up temporary file: {file_path_str}")

async def delete_source_background(source_id: str, user_id: str):
    """Background task to delete a source and its associated file from GCS."""
    try:
        # First, verify the user owns the source
        source_res = supabase.table("sources").select("id, url, user_id").eq("id", source_id).single().execute()
        if not source_res.data or source_res.data['user_id'] != user_id:
            logger.warning(f"User '{user_id}' attempted to delete unowned source '{source_id}'.")
            return

        source_url = source_res.data.get('url')
        if source_url and source_url.startswith(f"gcs://{GCS_BUCKET_NAME}/"):
            object_name = source_url.replace(f"gcs://{GCS_BUCKET_NAME}/", "")
            bucket = gcs_client.bucket(GCS_BUCKET_NAME)
            blob = bucket.blob(object_name)
            if await asyncio.to_thread(blob.exists):
                await asyncio.to_thread(blob.delete)
                logger.info(f"[{source_id}] Deleted GCS object '{object_name}'.")

        # Note: Supabase cascade delete should handle chunks.
        supabase.table("sources").delete().eq("id", source_id).eq("user_id", user_id).execute()
        logger.info(f"[{source_id}] Deleted source record from database for user '{user_id}'.")
    except Exception as e:
        logger.error(f"[{source_id}] An error occurred during background deletion: {e}", exc_info=True)

async def process_website_background(source_id: str, user_id: str, url: str, text_content: str):
    """
    Background task to process a crawled website: create chunks, generate embeddings,
    and insert into Supabase.
    """
    try:
        logger.info(f"[{source_id}] Starting background processing for URL '{url}' for user '{user_id}'.")
        supabase.table("sources").update({"ingestion_status": "PROCESSING"}).eq("id", source_id).execute()

        # 1. Create Chunks
        text_chunks = chunk_text(text_content)
        if not text_chunks:
            raise ValueError("Crawled content yielded no text chunks.")
        logger.info(f"[{source_id}] Text from {url} split into {len(text_chunks)} chunks.")

        # 2. Generate Embeddings and Insert in Batches
        total_chunks = len(text_chunks)
        for i in range(0, total_chunks, CHUNK_INSERT_BATCH_SIZE):
            batch_chunks = text_chunks[i:i + CHUNK_INSERT_BATCH_SIZE]
            embeddings = await get_embeddings(batch_chunks)
            
            chunks_to_insert = [
                {
                    "source_id": source_id,
                    "content": chunk,
                    "embedding": embedding.tolist()
                } for chunk, embedding in zip(batch_chunks, embeddings)
            ]
            
            supabase.table("chunks").insert(chunks_to_insert).execute()
            logger.info(f"[{source_id}] Inserted batch {i//CHUNK_INSERT_BATCH_SIZE + 1}/{(total_chunks + CHUNK_INSERT_BATCH_SIZE - 1)//CHUNK_INSERT_BATCH_SIZE}")

        supabase.table("sources").update({"ingestion_status": "COMPLETED", "updated_at": "now()"}).eq("id", source_id).execute()
        logger.info(f"[{source_id}] Processing for {url} completed successfully.")

    except Exception as e:
        logger.error(f"[{source_id}] Background processing failed for {url}: {e}", exc_info=True)
        error_message = f"An unexpected error occurred: {traceback.format_exc()}"
        supabase.table("sources").update({"ingestion_status": "FAILED", "error_message": error_message}).eq("id", source_id).execute()

# --- API Endpoints --- #

@app.get("/", summary="Health Check", tags=["System"])
def read_root():
    """Provides a simple health check endpoint."""
    return {"status": "SpikedAI backend API is online and running."}

# --- Document Management --- #

@app.post("/upload", response_model=UploadResponse, status_code=202, tags=["Document Management"])
async def upload_document(
    background_tasks: BackgroundTasks,  
    user_id: str = Depends(get_user_id_from_token),
    file: UploadFile = File(...),
    description: Optional[str] = Form(None),
    spaces: Optional[str] = Form(None) 
):
    """
    Accepts a file upload with optional description and spaces (as a comma-separated string).
    It associates the file with a user and starts background processing.
    """
    original_filename = file.filename or "document"
    if Path(original_filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type.")

    # Check for existing file for this user
    response = supabase.table("sources").select("id").eq("filename", original_filename).eq("user_id", user_id).execute()
    if response.data:
        raise HTTPException(status_code=409, detail=f"Document '{original_filename}' already exists for this user.")

    spaces_list = [s.strip() for s in spaces.split(',')] if spaces else []

    gcs_object_name = f"{GCS_DOCS_PREFIX}{user_id}/{uuid4()}_{original_filename}"
    gcs_url = f"gcs://{GCS_BUCKET_NAME}/{gcs_object_name}"
    
    source_record = supabase.table("sources").insert({
        "filename": original_filename,
        "url": gcs_url,
        "source_type": "document",
        "ingestion_status": "PENDING",
        "user_id": user_id,
        "description": description,
        "spaces": spaces_list  
    }).execute()
    source_id = source_record.data[0]['id']

    with tempfile.NamedTemporaryFile(delete=False, suffix=f"_{original_filename}") as tmp:
        tmp.write(await file.read())
        temp_file_path = tmp.name
    
    background_tasks.add_task(process_document_background, source_id, user_id, temp_file_path, gcs_object_name)
    
    return UploadResponse(message="File upload accepted.", source_id=source_id, filename=original_filename)

@app.get("/status/{source_id}", response_model=StatusResponse, tags=["Document Management"])
async def get_ingestion_status(source_id: str, user_id: str = Depends(get_user_id_from_token)):
    """Gets the ingestion status of a specific source for the current user."""
    response = supabase.table("sources").select("*").eq("id", source_id).eq("user_id", user_id).single().execute()
    if not response.data:
        raise HTTPException(status_code=404, detail="Source ID not found for this user.")
    return StatusResponse(**response.data)

@app.get("/documents", response_model=List[DocumentResponse], tags=["Document Management"])
async def list_user_documents(user_id: str = Depends(get_user_id_from_token)):
    """Lists all completed and indexed uploaded documents for the current user."""
    response = supabase.table("sources").select("id, filename, url, created_at, description, spaces") \
        .eq("user_id", user_id) \
        .eq("source_type", "document") \
        .eq("ingestion_status", "COMPLETED") \
        .execute()
    return [DocumentResponse(**doc) for doc in response.data]

@app.delete("/documents/{source_id}", status_code=202, tags=["Document Management"])
async def delete_document(source_id: str, background_tasks: BackgroundTasks, user_id: str = Depends(get_user_id_from_token)):
    """Initiates the deletion of a document for the current user."""
    # Check if the source exists for the user before dispatching the task
    check_res = supabase.table("sources").select("id").eq("id", source_id).eq("user_id", user_id).single().execute()
    if not check_res.data:
        raise HTTPException(status_code=404, detail=f"Source with ID '{source_id}' not found for this user.")
    
    background_tasks.add_task(delete_source_background, source_id, user_id)
    return {"message": f"Deletion for source '{source_id}' has been initiated."}

@app.patch("/sources/{source_id}", status_code=200, tags=["Document Management"])
async def update_source_metadata(
    source_id: str,
    request: UpdateSourceRequest,
    user_id: str = Depends(get_user_id_from_token)
):
    """
    Updates the description and/or spaces for a specific source.
    The user must be the owner of the source.
    """
    # Create a dictionary with only the fields the user wants to update
    update_data = request.dict(exclude_unset=True)

    if not update_data:
        raise HTTPException(status_code=400, detail="No update information provided. Please provide a 'description' or 'spaces'.")

    # Automatically update the 'updated_at' timestamp
    update_data["updated_at"] = "now()"

    response = supabase.table("sources").update(update_data) \
        .eq("id", source_id) \
        .eq("user_id", user_id) \
        .execute()

    if not response.data:
        raise HTTPException(status_code=404, detail="Source not found or you do not have permission to update it.")

    return {"message": "Source updated successfully.", "updated_fields": response.data[0]}

# --- Search AI --- #

@app.post("/ask", tags=["Search AI"])
async def ask_question(request: AskRequest, user_id: str = Depends(get_user_id_from_token), settings: SettingsModel = Depends(get_current_user_settings)):
    """
    Answers a question using context from the user's documents.
    Streams the answer and includes sources in a header.
    """
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    query_embedding = await get_embeddings([f"query: {question}"])
    if query_embedding.size == 0:
        raise HTTPException(status_code=500, detail="Could not generate query embedding.")

    db_response = supabase.rpc('match_chunks', {
        'query_embedding': query_embedding[0].tolist(),
        'match_threshold': 0.3,
        'match_count': TOP_K
    }).execute()

    if not db_response.data:
        async def no_docs_stream(): yield "I could not find any relevant documents to answer your question."
        return StreamingResponse(no_docs_stream(), media_type="text/event-stream")

    context_text = ""
    sources_dict = {}
    for item in db_response.data:
        context_text += f"Source File: {item['filename']}\nContent: {item['content']}\n\n"
        if item['filename'] not in sources_dict:
            # This assumes a /download/{filename} endpoint exists or is handled client-side
            sources_dict[item['filename']] = f"{BASE_URL}/download/{quote(item['filename'])}"
    
    sources_json = json.dumps([{"filename": fname, "url": url} for fname, url in sources_dict.items()])

    system_prompt = (
        "You are an AI assistant. Provide a direct, detailed answer to the user's question using ONLY the provided context. "
        "Structure the response clearly. If the context is insufficient, state that clearly. "
        "Do not make up information."
    )
    
    if settings.custom_prompt:
        system_prompt = f"**User's Custom Instructions:**\n{settings.custom_prompt}\n\n**Core Task:**\n{system_prompt}"


    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Context:\n{context_text}\n\nQuestion: {question}"}
    ]

    return StreamingResponse(
        stream_groq_response(messages),
        media_type="text/event-stream",
        headers={"X-Sources": sources_json}
    )

@app.post("/askBeyond", response_model=AskBeyondResponse, summary="Ask a question with web search capabilities", tags=["Search AI"])
async def ask_beyond(
    request: AskRequest,
    settings: SettingsModel = Depends(get_current_user_settings)
):
    """Answers a question using a powerful external AI model with web search."""
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    client = get_openai_client()
    try:
        # --- Fetch custom prompt from global settings ---
        custom_prompt_section = settings.custom_prompt or ""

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

# --- Settings --- #

@app.get("/settings", response_model=SettingsModel, tags=["Settings"])
async def get_settings(settings: SettingsModel = Depends(get_current_user_settings)):
    """Retrieves the current settings for the authenticated user."""
    return settings

@app.post("/settings", response_model=SettingsModel, tags=["Settings"])
async def update_settings(
    settings: SettingsModel,
    user_id: str = Depends(get_user_id_from_token)
):
    """Updates or creates settings for the authenticated user."""
    update_data = {
        "user_id": user_id,
        "bot_name": settings.bot_name,
        "selected_persona": settings.selected_persona,
        "custom_prompt": settings.custom_prompt,
        "updated_at": "now()"
    }
    
    # Use upsert to handle both insert and update cases atomically
    supabase.table("user_configs").upsert(update_data, on_conflict="user_id").execute()
    
    return settings

# --- Web Crawlers --- #

@app.post("/crawl", response_model=CrawlResponse, status_code=202, tags=["Website Management"])
async def crawl_website(
    request: CrawlRequest,
    background_tasks: BackgroundTasks,
    user_id: str = Depends(get_user_id_from_token)
):
    """
    Accepts a URL with optional description and spaces. It fetches the content and 
    starts background processing to chunk and embed the text.
    """
    url_str = str(request.url)

    # Check if this URL has already been crawled by the user
    response = supabase.table("sources").select("id").eq("url", url_str).eq("user_id", user_id).execute()
    if response.data:
        raise HTTPException(status_code=409, detail=f"URL '{url_str}' has already been indexed for this user.")

    try:
        html_content = await fetch_html(url_str)
        if not html_content:
            raise HTTPException(status_code=400, detail="Could not retrieve content from the URL.")
        
        text_content = extract_text_from_html(html_content)
        if not text_content:
            raise HTTPException(status_code=400, detail="No extractable text found at the URL.")

        filename = urlparse(url_str).netloc
        source_record = supabase.table("sources").insert({
            "filename": filename,
            "url": url_str,
            "source_type": "website",
            "ingestion_status": "PENDING",
            "user_id": user_id,
            "description": request.description,
            "spaces": request.spaces      
        }).execute()
        source_id = source_record.data[0]['id']

        background_tasks.add_task(process_website_background, source_id, user_id, url_str, text_content)
        
        return CrawlResponse(message="Website crawl accepted and is being processed.", source_id=source_id, url=url_str)

    except HTTPException as e:
        raise e
    except Exception as e:
        logger.error(f"Failed to initiate crawl for {url_str}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred while trying to crawl the URL.")

@app.get("/websites", response_model=List[DocumentResponse], tags=["Website Management"])
async def list_user_websites(user_id: str = Depends(get_user_id_from_token)):
    """Lists all completed and indexed crawled websites for the current user."""
    response = supabase.table("sources").select("id, filename, url, created_at, description, spaces") \
        .eq("user_id", user_id) \
        .eq("source_type", "website") \
        .eq("ingestion_status", "COMPLETED") \
        .execute()
    return [DocumentResponse(**doc) for doc in response.data]

# --- AI Training --- #

from enum import Enum
from fastapi import Body

# --- Pydantic Models ---

class DocumentType(str, Enum):
    proposal = "proposal"
    technical = "technical"
    presentation = "presentation"
    general = "general"

class DifficultyLevel(str, Enum):
    easy = "Easy"
    medium = "Medium"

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
    content: str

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
    content: str
    document_references: List[str]
    persona: Persona
    objective: str
    max_questions: int = 15
    difficulty_levels: List[DifficultyLevel] = [DifficultyLevel.easy, DifficultyLevel.medium]
    ai_mode: AIMode = AIMode.auto
    custom_instructions: Optional[str] = None

class GenerateQuestionsResponse(BaseModel):
    questions: List[GeneratedQuestion]
    status: str
    document_count: int
    persona: str
    total_available: int

class IdealAnswerRequest(BaseModel):
    question: str
    content: str

class IdealAnswerResponse(BaseModel):
    answer: str

# --- Core Helper Functions --- #

async def call_groq_llm(prompt: str, system_prompt: str = None, max_tokens: int = 2000, is_json: bool = False) -> str:
    """Generic function to call the Groq LLM API."""
    try:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        
        json_payload = {
            "model": GROQ_MODEL,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.3
        }
        if is_json:
            json_payload["response_format"] = {"type": "json_object"}

        async with httpx.AsyncClient() as client:
            response = await client.post(
                GROQ_API_URL,
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json=json_payload,
                timeout=90.0
            )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="The request to the AI model timed out.")
    except Exception as e:
        logger.error(f"Groq LLM call failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"The AI model service returned an error: {e}")

def parse_json_from_llm_response(response: str) -> dict:
    """Extracts a JSON object from a string, handling markdown code fences."""
    try:
        json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', response, re.DOTALL)
        if json_match:
            json_str = json_match.group(1)
        else:
            json_str = response[response.find('{'):response.rfind('}')+1]
        
        return json.loads(json_str)
    except (json.JSONDecodeError, AttributeError) as e:
        logger.error(f"Failed to parse JSON from LLM response. Error: {e}. Response: {response}")
        raise ValueError("The AI model returned a response that could not be parsed as JSON.")

# --- AI Training Endpoints ---

@app.post("/train/get-content-by-ids", tags=["AI Training - Utilities"])
async def get_content_by_ids(
    source_ids: List[str] = Body(..., embed=True),
    user_id: str = Depends(get_user_id_from_token)
) -> dict:
    """Fetches and combines the text content from a list of existing source IDs."""
    source_check_res = supabase.table("sources").select("id").in_("id", source_ids).eq("user_id", user_id).execute()
    if len(source_check_res.data) != len(source_ids):
        raise HTTPException(status_code=403, detail="One or more document IDs are invalid or not owned by the user.")

    chunks_res = supabase.table("chunks").select("content").in_("source_id", source_ids).execute()
    if not chunks_res.data:
        return {"content": ""}

    full_content = "\n\n".join([chunk['content'] for chunk in chunks_res.data])
    return {"content": full_content}

@app.post("/train/extract-text", tags=["AI Training - Utilities"])
async def extract_text_from_temporary_file(
    file: UploadFile = File(...),
    user_id: str = Depends(get_user_id_from_token) # Added for security
) -> dict:
    """Extracts text from a temporary, uploaded file without saving anything."""
    if Path(file.filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type.")

    try:
        with tempfile.NamedTemporaryFile(delete=True, suffix=Path(file.filename).name) as tmp:
            tmp.write(await file.read())
            tmp.seek(0)
            text_content = extract_text_from_file(Path(tmp.name))
    except Exception as e:
        logger.error(f"Failed to extract text from temporary file: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error processing file.")

    return {"content": text_content}

@app.post("/train/analyze-document", response_model=DocumentAnalysis, tags=["AI Training"])
async def analyze_document(
    request: AnalyzeDocumentRequest,
    user_id: str = Depends(get_user_id_from_token)
):
    """Analyzes raw text content to extract topics, features, and structure."""
    system_prompt = """You are a document analysis expert. Analyze the provided document and return a JSON object with this exact structure:
    {"extractedTopics": ["topic1", ...], "keyFeatures": ["feature1", ...], "documentType": "proposal|technical|presentation|general", "extractedHeadings": [{"section": "...", "title": "...", "content_summary": "..."}, ...]}"""

    prompt = f"Analyze this document:\n\n{request.content[:8000]}\n\nReturn only the JSON response."

    try:
        response = await call_groq_llm(prompt, system_prompt, is_json=True)
        analysis_data = json.loads(response)
        return DocumentAnalysis(**analysis_data)
    except (ValueError, json.JSONDecodeError) as e:
        raise HTTPException(status_code=500, detail=f"Error processing AI analysis: {e}")

@app.post("/train/generate-questions", response_model=GenerateQuestionsResponse, tags=["AI Training"])
async def generate_questions(
    request: GenerateQuestionsRequest,
    user_id: str = Depends(get_user_id_from_token)
):
    """Generates practice questions based on raw text content and a persona."""
    if not request.content.strip():
        raise HTTPException(status_code=400, detail="Content cannot be empty.")

    system_prompt = f"""You are an expert sales trainer creating practical questions for a {request.persona.value}.
    DIFFICULTY GUIDELINES (NO HARD QUESTIONS):
    - Easy: Direct facts, basic 'what is' questions.
    - Medium: Simple applications, comparisons.
    Return ONLY a JSON object with this structure: {{"questions": [{{"question": "...", "difficulty_level": "Easy|Medium", "focus_area": "...", "document_references": {json.dumps(request.document_references)}, "question_id": "unique_id"}}]}}"""

    prompt = f"Generate {request.max_questions} questions for a {request.persona.value} based on this content:\n\n{request.content}\n\nReturn only the JSON response."

    try:
        response = await call_groq_llm(prompt, system_prompt, max_tokens=4000, is_json=True)
        questions_data = json.loads(response)

        questions = questions_data.get("questions", [])
        # Add a check to ensure each item is a dictionary before processing
        for q in questions:
            if isinstance(q, dict):
                q.setdefault("question_id", f"q_{uuid4().hex[:8]}")

        return GenerateQuestionsResponse(
            questions=[GeneratedQuestion(**q) for q in questions if isinstance(q, dict)],
            status="success",
            document_count=len(request.document_references),
            persona=request.persona.value,
            total_available=len(questions)
        )
    except (ValueError, json.JSONDecodeError) as e:
        raise HTTPException(status_code=500, detail=f"Error generating questions: {e}")

@app.post("/train/ideal-answer", response_model=IdealAnswerResponse, tags=["AI Training"])
async def get_ideal_answer(
    request: IdealAnswerRequest,
    user_id: str = Depends(get_user_id_from_token)
):
    """Generates a concise, ideal answer to a question using provided raw text as context."""
    system_prompt = """You are a factual answering engine. Your goal is to answer the user's question directly and concisely based *only* on the provided text.
    If the answer is not in the text, you MUST respond with: 'The answer to this question is not available in the provided documents.'
    Do not add conversational fillers like 'The answer is...'."""

    prompt = f"CONTEXT:\n{request.content}\n\nQUESTION:\n{request.question}\n\nProvide a direct and concise answer."

    answer = await call_groq_llm(prompt, system_prompt, max_tokens=500)

    return IdealAnswerResponse(answer=answer.strip())

@app.post("/train/compare-answers", response_model=CompareResponse, tags=["AI Training"])
async def compare_answers(
    request: CompareAnswersRequest,
    user_id: str = Depends(get_user_id_from_token)
):
    """Compares a user's answer to an ideal answer using an LLM for lenient, supportive feedback."""
    system_prompt = """You are an expert sales coach. Your purpose is to evaluate a user's answer in a supportive, lenient way. Focus on whether they understood the main concept. This is for training, not a strict test.
    Return ONLY a valid JSON object with the keys: score, coverage, key_points_missed, feedback, strengths, improvements, confidence_level."""

    prompt = f'''Please act as a lenient sales coach and evaluate the user's answer against the ideal answer.

    Original Question: "{request.original_question}"
    IDEAL ANSWER (Core Concept): {request.ideal_answer}
    USER'S ANSWER (Evaluate this): {request.user_answer}

    Return only the JSON response.
    '''
    try:
        response = await call_groq_llm(prompt, system_prompt, max_tokens=1500, is_json=True)
        analysis_data = json.loads(response)
        analysis_data["response_time"] = request.response_time
        return CompareResponse(**analysis_data)
    except (ValueError, json.JSONDecodeError) as e:
        raise HTTPException(status_code=500, detail=f"Error during answer comparison: {e}")


# --- Sentiment Analysis --- #
# Need to mirgate sentiment analysis to recall 
# -------------------------- #


# --- Notetaker ---- #
# Need to migrate notetaker to recall
# ------------------ #
