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

CHUNK_SIZE = 500
OVERLAP_SIZE = 50
TOP_K = 4
EMBEDDING_MODEL = "intfloat/e5-small-v2"
GROQ_MODEL = "llama-3.3-70b-versatile"
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".xls", ".pptx", ".ppt"}

# --- API Keys & Global State ---
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()

if not GROQ_API_KEY:
    logger.warning("GROQ_API_KEY environment variable not set. Chat completions will fail.")
logger.info(f"GROQ_API_KEY starts with: {GROQ_API_KEY[:6] if GROQ_API_KEY else 'NOT SET'}")

tokenizer = tiktoken.get_encoding("cl100k_base")
faiss_index: Optional[faiss.IndexFlatIP] = None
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
    faiss_index = faiss.IndexFlatIP(384)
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
    sources: List[str]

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
                    shape.text_frame.text
                    for shape in slide.shapes
                    if hasattr(shape, "text_frame") and shape.text_frame is not None and hasattr(shape.text_frame, "text") and shape.text_frame.text and shape.text_frame.text.strip()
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

# --- API Endpoints ---
@app.get("/", summary="Health Check")
def read_root():
    """A simple endpoint to confirm the API is running."""
    return {"status": "Sales Assistant API is online and running."}

@app.post("/upload", response_model=UploadResponse, summary="Upload and Process a Document")
async def upload_file(file: UploadFile = File(...)):
    """Handles document upload, processing, embedding, and indexing."""
    if not file.filename or Path(file.filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type.")
    
    # Check if a document with the same name already exists in the vector store
    if any(meta['filename'] == file.filename for meta in metadata):
        raise HTTPException(status_code=409, detail=f"Document '{file.filename}' already exists. Please delete it first if you want to re-upload.")

    with tempfile.TemporaryDirectory() as temp_dir:
        file_path = Path(temp_dir) / file.filename
        try:
            with open(file_path, "wb") as f:
                f.write(await file.read())
            
            logger.info(f"Temporarily saved uploaded file to {file_path}")

            # 1. Extract text
            text = extract_text_from_file(file_path)
            
            # 2. Chunk text
            text_chunks = chunk_text(text)
            if not text_chunks:
                raise HTTPException(status_code=400, detail="Failed to create text chunks from document.")
            
            # 3. Get embeddings
            new_embeddings = await get_embeddings(text_chunks)
            if new_embeddings.size == 0:
                raise HTTPException(status_code=500, detail="Failed to generate embeddings.")

            # 4. Update index and metadata
            start_index = len(chunks)
            ids_to_add = np.arange(start_index, start_index + len(text_chunks)).astype('int64')
            
            faiss_index.add_with_ids(new_embeddings, ids_to_add)
            
            for i, chunk in enumerate(text_chunks):
                chunk_id = start_index + i
                chunks.append(chunk)
                metadata.append({"id": chunk_id, "filename": file.filename})

            # 5. Persist the new state to GCS
            save_vector_db_to_gcs()

            # 6. Upload the original document to GCS for backup
            client = get_gcs_client()
            bucket = client.bucket(GCS_BUCKET_NAME)
            blob = bucket.blob(f"{GCS_DOCS_PREFIX}{file.filename}")
            blob.upload_from_filename(str(file_path))
            logger.info(f"Uploaded original document to gs://{GCS_BUCKET_NAME}/{blob.name}")

            return UploadResponse(
                message="File uploaded and processed successfully",
                filename=file.filename,
                chunks_added=len(text_chunks),
                total_chunks=len(chunks)
            )

        except HTTPException as e:
            logger.error(f"HTTP exception during upload of {file.filename}: {e.detail}")
            raise e
        except Exception as e:
            logger.error(f"An unexpected error occurred during upload of {file.filename}: {e}", exc_info=True)
            raise HTTPException(status_code=500, detail="An internal server error occurred.")

@app.post("/ask", response_model=AskResponse, summary="Ask a Question")
async def ask_question(request: AskRequest):
    """Searches for relevant context and uses an LLM to answer a question."""
    question = request.question.strip()
    if not question: raise HTTPException(status_code=400, detail="Question cannot be empty.")
    if faiss_index is None or faiss_index.ntotal == 0: raise HTTPException(status_code=404, detail="No documents uploaded.")
    
    query_embedding = await get_embeddings([f"query: {question}"])
    if query_embedding.size == 0: raise HTTPException(status_code=500, detail="Could not generate embedding for the question.")
        
    k = min(TOP_K, faiss_index.ntotal)
    scores, ids = faiss_index.search(query_embedding, k)
    
    relevant_chunks, sources = [], set()
    for i, chunk_id in enumerate(ids[0]):
        if chunk_id != -1 and scores[0][i] > 0.3: # Using a score threshold
             relevant_chunks.append(chunks[chunk_id])
             sources.add(metadata[chunk_id]["filename"])

    if not relevant_chunks:
        answer = "I couldn't find relevant information in the uploaded documents to answer your question."
    else:
        context = "\n\n".join(relevant_chunks)
        messages = [
            {"role": "system", "content": "You are a helpful assistant. Answer questions based on the provided context only. Be concise and accurate. If the answer is not in the context, clearly state that."},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"}
        ]
        answer = await query_groq(messages)

    return AskResponse(answer=answer, question=question, sources=list(sources))

@app.delete("/documents/{filename}", summary="Delete a Document and its Embeddings")
async def delete_document(filename: str):
    """Removes a document and its associated vectors from the system."""
    global faiss_index, chunks, metadata
    
    if not any(meta['filename'] == filename for meta in metadata):
        raise HTTPException(status_code=404, detail=f"Document '{filename}' not found.")

    # Identify IDs of chunks to remove
    ids_to_remove = np.array([meta['id'] for meta in metadata if meta['filename'] == filename], dtype='int64')
    
    if ids_to_remove.size > 0 and faiss_index is not None:
        faiss_index.remove_ids(ids_to_remove)
        logger.info(f"Removed {ids_to_remove.size} vectors from FAISS index for document '{filename}'.")

    # Rebuild the metadata and chunk lists
    new_chunks, new_metadata = [], []
    for i in range(len(chunks)):
        if metadata[i]['filename'] != filename:
            new_chunks.append(chunks[i])
            new_metadata.append(metadata[i])
    chunks, metadata = new_chunks, new_metadata
    
    # Persist the new, smaller state to GCS
    save_vector_db_to_gcs()

    # Delete the original document from GCS
    try:
        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)
        blob_path = f"{GCS_DOCS_PREFIX}{filename}"
        bucket.blob(blob_path).delete()
        logger.info(f"Deleted original document from GCS: {blob_path}")
    except NotFound:
        logger.warning(f"Original document not found in GCS for deletion: {blob_path}")
    except Exception as e:
        logger.error(f"Failed to delete document from GCS: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete document from cloud storage.")

    return {"message": f"Document '{filename}' and its associated data have been successfully deleted."}

# --- Main Execution Guard ---
if __name__ == "__main__":
    # This block is for local development only and will not run in Cloud Run.
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=True, log_level="info")

