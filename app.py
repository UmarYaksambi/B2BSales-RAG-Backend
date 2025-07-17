import os
import sys
import asyncio
import logging
from pathlib import Path
from typing import List, Optional, Any
from contextlib import asynccontextmanager
import json
from datetime import datetime
import traceback
import pickle
from fpdf import FPDF
import io
import tempfile
import re
import difflib
from urllib.parse import quote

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
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
import httpx
from google.cloud import storage
from google.api_core.exceptions import GoogleAPIError, NotFound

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
VECTOR_DB_DIR = Path("./vector_db_local_cache") # Use a local dir as a temporary cache

# Ensure necessary local cache directory exists at startup
VECTOR_DB_DIR.mkdir(exist_ok=True)

# Define local and GCS paths for the vector store
FAISS_INDEX_PATH = VECTOR_DB_DIR / "faiss_index.bin"
METADATA_PATH = VECTOR_DB_DIR / "metadata.pkl"
GCS_INDEX_BLOB_NAME = "vector_store/faiss_index.bin"
GCS_METADATA_BLOB_NAME = "vector_store/metadata.pkl"
GCS_DOCS_PREFIX = "documents/"
BASE_URL = "https://sales-assistant-service-822359826336.asia-south1.run.app"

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
    """Generates embeddings for a list of texts."""
    if embedding_model is None or embedding_tokenizer is None:
        raise HTTPException(status_code=500, detail="Embedding model not initialized.")
    if not texts:
        return np.array([])
    
    prefixed_texts = [f"passage: {text.strip()}" for text in texts if text and text.strip()]
    if not prefixed_texts:
        return np.array([])
        
    batch_dict = embedding_tokenizer(prefixed_texts, max_length=512, padding=True, truncation=True, return_tensors='pt').to(device)
    with torch.no_grad():
        outputs = embedding_model(**batch_dict)
    embeddings = average_pool(outputs.last_hidden_state, batch_dict['attention_mask'])
    embeddings = torch.nn.functional.normalize(embeddings, p=2, dim=1)
    return embeddings.cpu().numpy().astype(np.float32)

def initialize_index():
    """Creates a new, empty FAISS index."""
    global faiss_index, chunks, metadata
    logger.info("Initializing new, empty FAISS index.")
    faiss_index = faiss.IndexFlatIP(1024)
    faiss_index = faiss.IndexIDMap(faiss_index) # Use IndexIDMap to allow deletion by ID
    chunks = []
    metadata = []

def save_vector_db_to_gcs():
    """Saves the current index and metadata to local files, then uploads to GCS."""
    logger.info("Attempting to save vector database to GCS...")
    
    if faiss_index is None or faiss_index.ntotal == 0:
        logger.warning("Skipping save to GCS because index is empty.")
        # Optional: could delete the blobs from GCS here to reflect the empty state
        return

    try:
        logger.info(f"Saving FAISS index with {faiss_index.ntotal} vectors locally.")
        faiss.write_index(faiss_index, str(FAISS_INDEX_PATH))

        logger.info(f"Saving metadata for {len(metadata)} chunks locally.")
        with open(METADATA_PATH, "wb") as f:
            pickle.dump({"chunks": chunks, "metadata": metadata}, f)
        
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
        with open(METADATA_PATH, "rb") as f:
            data = pickle.load(f)
            chunks = data.get("chunks", [])
            metadata = data.get("metadata", [])
        
        if faiss_index is not None and faiss_index.ntotal == len(chunks) and len(chunks) == len(metadata):
            logger.info(f"Successfully loaded FAISS index with {faiss_index.ntotal} vectors from GCS.")
            return True
        else:
            logger.error("GCS vector DB is inconsistent. Index and metadata do not match. Starting fresh.")
            return False
            
    except Exception as e:
        logger.error(f"Failed to load vector DB from GCS: {e}", exc_info=True)
        return False

# --- Lifespan Management ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manages application startup and shutdown events."""
    logger.info("API Lifespan: Startup sequence initiated.")
    try:
        initialize_embedding_model()
        if not load_vector_db_from_gcs():
            initialize_index()
        logger.info("API Lifespan: Startup complete. Ready to serve requests.")
        yield
    except Exception as e:
        logger.critical(f"API Lifespan: FATAL STARTUP ERROR: {e}", exc_info=True)
        raise
    finally:
        logger.info("API Lifespan: Shutdown sequence initiated.")
        save_vector_db_to_gcs()
        logger.info("API Lifespan: Shutdown complete.")

app = FastAPI(
    title="Sales Assistant API",
    version="3.0.0",
    description="A robust, backend-only API for the Sales Assistant.",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Or specify your frontend domain(s) instead of "*"
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- At the top, after logger setup ---
def extract_questions_from_pdf_gcs(pdf_path: Path) -> list:
    """Downloads a PDF from GCS and extracts lines/questions from it."""
    import fitz  # PyMuPDF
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

# ... (Pydantic Models remain the same) ...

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
    follow_up_questions: List[str] = Field(default_factory=list)
    sales_followups: List[str] = Field(default_factory=list)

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
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported file format: {ext}")
        
        if not text.strip():
            raise HTTPException(status_code=400, detail=f"No extractable text found in {file_path.name}")
        return text.strip()

    except Exception as e:
        logger.error(f"Failed to extract text from {file_path.name}: {e}", exc_info=True)
        if isinstance(e, HTTPException): raise
        raise HTTPException(status_code=500, detail=f"Error processing file {file_path.name}")

async def query_groq(messages: List[dict]) -> str:
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                GROQ_API_URL,
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json={"model": GROQ_MODEL, "messages": messages, "temperature": 0.2}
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
        # Use difflib for fuzzy matching
        matches = difflib.get_close_matches(fq, question_bank, n=1, cutoff=threshold)
        if matches or fq in question_bank:
            golden.append(fq)
        else:
            others.append(fq)
    return golden, others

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

@app.post("/vexa/bots", summary="Request a Vexa bot for a meeting")
async def vexa_request_bot(payload: dict):
    """
    Proxy to Vexa: Request a transcription bot for a meeting.
    Payload should include: platform, native_meeting_id, language (optional), bot_name (optional)
    """
    return await vexa_request("POST", "/bots", json=payload)

@app.get("/vexa/transcripts/{platform}/{meeting_id}", summary="Get real-time meeting transcript from Vexa")
async def vexa_get_transcript(platform: str, meeting_id: str):
    endpoint = f"/transcripts/{platform}/{meeting_id}"
    return await vexa_request("GET", endpoint)

@app.get("/vexa/bots/status", summary="Get status of running Vexa bots")
async def vexa_bots_status():
    return await vexa_request("GET", "/bots/status")

@app.put("/vexa/bots/{platform}/{meeting_id}/config", summary="Update Vexa bot configuration")
async def vexa_update_bot_config(platform: str, meeting_id: str, payload: dict):
    endpoint = f"/bots/{platform}/{meeting_id}/config"
    return await vexa_request("PUT", endpoint, json=payload)

@app.delete("/vexa/bots/{platform}/{meeting_id}", summary="Stop a Vexa bot")
async def vexa_stop_bot(platform: str, meeting_id: str):
    endpoint = f"/bots/{platform}/{meeting_id}"
    return await vexa_request("DELETE", endpoint)

@app.get("/vexa/meetings", summary="List your Vexa meetings")
async def vexa_list_meetings():
    return await vexa_request("GET", "/meetings")

@app.patch("/vexa/meetings/{platform}/{meeting_id}", summary="Update Vexa meeting data")
async def vexa_update_meeting(platform: str, meeting_id: str, payload: dict):
    endpoint = f"/meetings/{platform}/{meeting_id}"
    return await vexa_request("PATCH", endpoint, json=payload)

@app.delete("/vexa/meetings/{platform}/{meeting_id}", summary="Delete Vexa meeting and transcripts")
async def vexa_delete_meeting(platform: str, meeting_id: str):
    endpoint = f"/meetings/{platform}/{meeting_id}"
    return await vexa_request("DELETE", endpoint)

@app.put("/vexa/user/webhook", summary="Set Vexa user webhook URL")
async def vexa_set_webhook(payload: dict):
    endpoint = "/user/webhook"
    return await vexa_request("PUT", endpoint, json=payload)

# --- API Endpoints ---
@app.get("/", summary="Health Check")
def read_root():
    """A simple endpoint to confirm the API is running."""
    return {"status": "Sales Assistant API is online and running."}

@app.post("/refresh", summary="Index any new documents from GCS")
async def refresh_index():
    client = get_gcs_client()
    bucket = client.bucket(GCS_BUCKET_NAME)
    blobs = bucket.list_blobs(prefix=GCS_DOCS_PREFIX)
    
    indexed_files = {meta["filename"] for meta in metadata}
    new_files = [blob for blob in blobs if not blob.name.endswith("/") and Path(blob.name).name not in indexed_files]

    if not new_files:
        return {"message": "All GCS documents already indexed."}
    
    new_count = 0
    for blob in new_files:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir) / Path(blob.name).name  # preserves extension
            blob.download_to_filename(str(temp_path))
            text = extract_text_from_file(temp_path)
            text_chunks = chunk_text(text)
            embeddings = await get_embeddings(text_chunks)
            start_index = len(chunks)
            ids = np.arange(start_index, start_index + len(text_chunks)).astype("int64")
            faiss_index.add_with_ids(embeddings, ids) # type: ignore
            for i, chunk in enumerate(text_chunks):
                chunks.append(chunk)
                metadata.append({"id": start_index + i, "filename": Path(blob.name).name})
            new_count += 1

    save_vector_db_to_gcs()
    return {"message": f"Indexed {new_count} new document(s)."}

@app.post("/upload", response_model=UploadResponse, summary="Upload and Process a Document")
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

@app.post("/ask", response_model=AskResponse, summary="Ask a Question")
async def ask_question(request: AskRequest):
    """Searches for relevant context and uses an LLM to answer a question, and returns follow-up questions."""

    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    if faiss_index is None or faiss_index.ntotal == 0:
        raise HTTPException(status_code=404, detail="No documents uploaded.")
    
    query_embedding = await get_embeddings([f"query: {question}"])
    if query_embedding.size == 0:
        raise HTTPException(status_code=500, detail="Could not generate embedding for the question.")
        
    k = min(TOP_K, faiss_index.ntotal)
    distances, labels = faiss_index.search(query_embedding, k)  # type: ignore

    relevant_chunks, sources = [], set()
    for i, chunk_id in enumerate(labels[0]):
        if chunk_id != -1 and distances[0][i] > 0.3:  # Using a score threshold
            relevant_chunks.append(chunks[chunk_id])
            sources.add(metadata[chunk_id]["filename"])

    if not relevant_chunks:
        answer = "I couldn't find relevant information in the uploaded documents to answer your question."
        sales_followups = []
        client_followups = []
    else:
        context = "\n\n".join(relevant_chunks)
        messages = [
            {"role": "system", "content": """
You are a sales expert assistant.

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
5. Never hallucinate. If information is missing, say so.
6. If no context is provided, respond accordingly.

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
"""            },
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"}
        ]

        raw_response = await query_groq(messages)

        # --- Parse follow-up questions ---
        import re

        # Extract answer section
        answer_match = re.split(r"(?i)sales follow[- ]?up questions[:\-]?", raw_response)
        clean_answer = answer_match[0].strip() if answer_match else raw_response.strip()

        # Extract sales follow-ups
        sales_followups = []
        client_followups = []
        sales_match = re.search(r"(?i)sales follow[- ]?up questions[:\-]?\s*(.*?)(?:(?:client follow[- ]?up questions[:\-]?)|$)", raw_response, re.DOTALL)
        if sales_match:
            sales_lines = sales_match.group(1).strip().splitlines()
            sales_followups = [line.strip(" -•1234567890.").strip() for line in sales_lines if line.strip()]

        # Extract client follow-ups
        client_match = re.search(r"(?i)client follow[- ]?up questions[:\-]?\s*(.*)", raw_response, re.DOTALL)
        if client_match:
            client_lines = client_match.group(1).strip().splitlines()
            client_followups = [line.strip(" -•1234567890.").strip() for line in client_lines if line.strip()]

        # Limit to 3 each
        sales_followups = sales_followups[:3]
        client_followups = client_followups[:3]

        # Golden question logic (optional, for client followups)
        golden, others = find_golden_questions(client_followups, QUESTION_BANK)
        ordered_client_followups = golden + [q for q in others if q not in golden]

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
        follow_up_questions=ordered_client_followups,
        sales_followups=sales_followups
    )

@app.get("/documents", summary="List all indexed documents and metadata")
def list_documents():
    docs = {}
    for meta in metadata:
        fname = meta["filename"]
        docs.setdefault(fname, []).append(meta["id"])
    return [{"filename": fname, "chunk_ids": ids, "total_chunks": len(ids)} for fname, ids in docs.items()]

@app.delete("/documents/{filename}", summary="Delete a Document and its Embeddings")
async def delete_document(filename: str):
    try:
        sanitized_filename = sanitize_filename(filename)
        if not any(meta['filename'] == sanitized_filename for meta in metadata):
            raise HTTPException(status_code=404, detail=f"Document '{sanitized_filename}' not found.")

        ids_to_remove = np.array([meta['id'] for meta in metadata if meta['filename'] == sanitized_filename], dtype='int64')
        if ids_to_remove.size > 0 and faiss_index is not None:
            faiss_index.remove_ids(ids_to_remove)
            logger.info(f"Removed {ids_to_remove.size} vectors from FAISS index for document '{sanitized_filename}'.")

        new_chunks, new_metadata = [], []
        for i in range(len(chunks)):
            if metadata[i]['filename'] != sanitized_filename:
                new_chunks.append(chunks[i])
                new_metadata.append(metadata[i])
        chunks[:], metadata[:] = new_chunks, new_metadata

        save_vector_db_to_gcs()

        try:
            client = get_gcs_client()
            bucket = client.bucket(GCS_BUCKET_NAME)
            blob_path = f"{GCS_DOCS_PREFIX}{sanitized_filename}"
            bucket.blob(blob_path).delete()
            logger.info(f"Deleted original document from GCS: {blob_path}")
        except NotFound:
            logger.warning(f"Original document not found in GCS for deletion: {blob_path}")
        except Exception as e:
            logger.error(f"Failed to delete document from GCS: {e}")
            raise HTTPException(status_code=500, detail="Failed to delete document from cloud storage.")

        return {"message": f"Document '{sanitized_filename}' and its associated data have been successfully deleted."}
    except HTTPException as e:
        logger.error(f"HTTP exception during deletion: {e.detail}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error during deletion: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred.")
    
from fastapi.responses import StreamingResponse

@app.get("/download/{filename}", summary="Download a document from GCS")
async def download_document(filename: str):
    """Streams a file from GCS for download."""
    sanitized_filename = sanitize_filename(filename)
    blob_path = f"{GCS_DOCS_PREFIX}{sanitized_filename}"
    try:
        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)
        blob = bucket.blob(blob_path)
        if not blob.exists():
            raise HTTPException(status_code=404, detail=f"File '{sanitized_filename}' not found in GCS.")

        # Download to a temporary file and stream it
        with tempfile.NamedTemporaryFile(delete=False) as tmp:
            blob.download_to_filename(tmp.name)
            tmp.seek(0)
            file_like = open(tmp.name, "rb")
            return StreamingResponse(
                file_like,
                media_type="application/octet-stream",
                headers={"Content-Disposition": f"attachment; filename={sanitized_filename}"}
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to download file {sanitized_filename} from GCS: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to download file from cloud storage.")

@app.delete("/reset", summary="Delete all documents and vector DB")
def delete_all_documents():
    initialize_index()
    save_vector_db_to_gcs()

    client = get_gcs_client()
    bucket = client.bucket(GCS_BUCKET_NAME)

    deleted = []
    for blob in bucket.list_blobs(prefix=GCS_DOCS_PREFIX):
        blob.delete()
        deleted.append(blob.name)

    return {"message": "All documents and vector DB deleted.", "deleted_files": deleted}

def sanitize_filename(filename: str) -> str:
    # Remove path traversal and keep only safe characters
    filename = os.path.basename(filename)
    filename = re.sub(r'[^a-zA-Z0-9_\-.]', '_', filename)
    return filename

