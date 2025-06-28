import os
import asyncio
import logging
from pathlib import Path
from typing import List, Optional, Any
from contextlib import asynccontextmanager
import json
from datetime import datetime
import traceback
import pickle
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
from fastapi import FastAPI, HTTPException, UploadFile, File, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
import httpx
from google.cloud import storage
from google.api_core.exceptions import GoogleAPIError
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Configuration
GCS_BUCKET_NAME = "spikedai-bucket-one"
DOC_DIR = Path("./data")
VECTOR_DB_DIR = Path("./vector_db")
FAISS_INDEX_PATH = VECTOR_DB_DIR / "faiss_index.bin"
METADATA_PATH = VECTOR_DB_DIR / "metadata.pkl"
CHUNK_SIZE = 500
OVERLAP_SIZE = 50
TOP_K = 4
EMBEDDING_MODEL = "intfloat/e5-small-v2"
GROQ_MODEL = "llama-3.3-70b-versatile"
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# API Keys
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

if not GROQ_API_KEY:
    logger.warning("GROQ_API_KEY not set - chat completions will fail")

# Global variables
tokenizer = tiktoken.get_encoding("cl100k_base")
faiss_index: Optional[faiss.IndexFlatIP] = None
chunks: List[str] = []
metadata: List[dict] = []

# Initialize embedding model
embedding_tokenizer = None
embedding_model = None
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

def get_gcs_client():
    try:
        return storage.Client()
    except Exception as e:
        logger.error(f"Failed to initialize GCS client: {e}")
        raise

def upload_blob(bucket_name: str, source_file_path: str, destination_blob_name: str):
    client = get_gcs_client()
    try:
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(destination_blob_name)
        blob.upload_from_filename(source_file_path)
        logger.info(f"File {source_file_path} uploaded to gs://{bucket_name}/{destination_blob_name}.")
    except GoogleAPIError as e:
        logger.error(f"GCS upload error: {e}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error uploading to GCS: {e}")
        raise

def download_blob(bucket_name: str, blob_name: str, destination_file_path: str):
    client = get_gcs_client()
    try:
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(blob_name)
        blob.download_to_filename(destination_file_path)
        logger.info(f"Blob gs://{bucket_name}/{blob_name} downloaded to {destination_file_path}.")
    except GoogleAPIError as e:
        logger.error(f"GCS download error: {e}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error downloading from GCS: {e}")
        raise

def delete_blob(bucket_name: str, blob_name: str):
    client = get_gcs_client()
    try:
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(blob_name)
        blob.reload()
        blob.delete(if_generation_match=blob.generation)
        logger.info(f"Blob gs://{bucket_name}/{blob_name} deleted (generation {blob.generation}).")
    except GoogleAPIError as e:
        logger.error(f"GCS delete error: {e}")
        raise
    except Exception as e:
        logger.error(f"Unexpected error deleting from GCS: {e}")
        raise

def initialize_embedding_model():
    """Initialize the e5-small-v2 model for embeddings"""
    global embedding_tokenizer, embedding_model
    try:
        logger.info(f"Loading embedding model {EMBEDDING_MODEL} on {device}")
        embedding_tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL)
        embedding_model = AutoModel.from_pretrained(EMBEDDING_MODEL)
        embedding_model.to(device)
        embedding_model.eval()
        logger.info("Embedding model loaded successfully")
    except Exception as e:
        logger.error(f"Failed to load embedding model: {e}")
        raise RuntimeError(f"Could not initialize embedding model: {str(e)}")

def average_pool(last_hidden_states, attention_mask):
    """Average pooling for sentence embeddings"""
    last_hidden = last_hidden_states.masked_fill(~attention_mask[..., None].bool(), 0.0)
    return last_hidden.sum(dim=1) / attention_mask.sum(dim=1)[..., None]

async def get_embeddings(texts: List[str]) -> np.ndarray:
    """Generate embeddings using e5-small-v2 model"""
    if embedding_model is None or embedding_tokenizer is None:
        raise HTTPException(status_code=500, detail="Embedding model not initialized")
    
    if not texts or len(texts) == 0:
        raise HTTPException(status_code=400, detail="No texts provided for embedding")
    
    try:
        # Add instruction prefix for e5 models
        prefixed_texts = []
        for text in texts:
            if not text or not text.strip():
                continue
            # Use query prefix for single text (questions), passage prefix for multiple texts
            prefix = "query: " if len(texts) == 1 else "passage: "
            prefixed_texts.append(f"{prefix}{text.strip()}")
        
        if not prefixed_texts:
            raise HTTPException(status_code=400, detail="No valid texts after preprocessing")
        
        # Tokenize with proper error handling
        batch_dict = embedding_tokenizer(
            prefixed_texts, 
            max_length=512, 
            padding=True, 
            truncation=True, 
            return_tensors='pt'
        )
        
        # Move to device
        batch_dict = {k: v.to(device) for k, v in batch_dict.items()}
        
        # Generate embeddings
        with torch.no_grad():
            outputs = embedding_model(**batch_dict)
            embeddings = average_pool(outputs.last_hidden_state, batch_dict['attention_mask'])
            
        # Normalize embeddings
        embeddings = torch.nn.functional.normalize(embeddings, p=2, dim=1)
        
        # Convert to numpy
        embeddings_np = embeddings.cpu().numpy().astype(np.float32)
        
        logger.info(f"Generated embeddings shape: {embeddings_np.shape}")
        return embeddings_np
        
    except Exception as e:
        logger.error(f"Error generating embeddings: {e}")
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Failed to generate embeddings: {str(e)}")

# Pydantic models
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
    chunks_used: int
    sources: List[str]

class DocumentInfo(BaseModel):
    filename: str
    chunk_count: int
    upload_time: str

class DocumentsResponse(BaseModel):
    documents: List[DocumentInfo]
    total_chunks: int

class HealthResponse(BaseModel):
    status: str
    timestamp: str
    embedding_model: str
    device: str
    total_documents: int
    total_chunks: int

def count_tokens(text: str) -> int:
    """Count tokens in text"""
    try:
        return len(tokenizer.encode(text))
    except Exception as e:
        logger.warning(f"Error counting tokens: {e}")
        return len(text.split())  # Fallback to word count

def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = OVERLAP_SIZE) -> List[str]:
    """Split text into overlapping chunks"""
    if not text or not text.strip():
        return []
    
    try:
        tokens = tokenizer.encode(text)
        chunks = []
        start = 0
        
        while start < len(tokens):
            end = min(start + chunk_size, len(tokens))
            chunk_tokens = tokens[start:end]
            chunk_text = tokenizer.decode(chunk_tokens)
            
            # Only add non-empty chunks
            if chunk_text.strip():
                chunks.append(chunk_text.strip())
            
            if end >= len(tokens):
                break
            start = end - overlap
        
        return chunks
    except Exception as e:
        logger.error(f"Error chunking text: {e}")
        # Fallback to simple splitting
        words = text.split()
        chunks = []
        for i in range(0, len(words), chunk_size):
            chunk = " ".join(words[i:i + chunk_size])
            if chunk.strip():
                chunks.append(chunk.strip())
        return chunks
    
from fastapi import UploadFile, File

# Allowed file extensions for uploads and deletions
ALLOWED_EXTENSIONS = [".pdf", ".docx", ".xlsx", ".xls", ".pptx", ".ppt"]

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan management"""
    logger.info("Starting Sales Assistant API")
    try:
        # Initialize embedding model
        initialize_embedding_model()
        # Initialize FAISS index
        initialize_index()
        # Create directories
        DOC_DIR.mkdir(exist_ok=True)
        VECTOR_DB_DIR.mkdir(exist_ok=True)

        # --- Only process documents if vector DB does not exist ---
        if not load_vector_db():
            logger.info("No existing vector DB found, processing documents from GCS (without saving to disk)")
            try:
                client = get_gcs_client()
                bucket = client.bucket(GCS_BUCKET_NAME)
                blobs = list(bucket.list_blobs())
                for blob in blobs:
                    if Path(blob.name).suffix.lower() in ALLOWED_EXTENSIONS:
                        logger.info(f"Processing {blob.name} from GCS (in-memory)")
                        # Download blob to a temp file (not DOC_DIR)
                        with tempfile.NamedTemporaryFile(delete=False) as tmp:
                            blob.download_to_filename(tmp.name)
                            tmp_path = Path(tmp.name)
                        try:
                            await process_document_upload(tmp_path, blob.name)
                        except Exception as e:
                            logger.error(f"Failed to process {blob.name} from GCS: {e}")
                        finally:
                            tmp_path.unlink(missing_ok=True)
            except Exception as e:
                logger.error(f"Failed to process documents from GCS: {e}")
        else:
            logger.info("Loaded existing vector DB from disk, skipping document processing.")

        logger.info("API startup complete")
        yield
    except Exception as e:
        logger.error(f"Startup error: {e}")
        raise
    finally:
        logger.info("Shutting down Sales Assistant API")
        try:
            save_vector_db()
            logger.info("FAISS index and metadata saved to disk")
        except Exception as e:
            logger.error(f"Failed to save FAISS index and metadata: {e}")

# --- then create your app ---
app = FastAPI(
    title="Sales Assistant API", 
    version="2.0.0", 
    description="Sales Assistant API with e5-small-v2 embeddings",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

@app.post("/upload", response_model=UploadResponse)
async def upload_file(file: UploadFile = File(...)):
    # Validate file extension
    if not file.filename or Path(file.filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Only PDF, DOCX, XLSX, XLS, PPTX, and PPT files are allowed")
    # Validate file size (200MB)
    contents = await file.read()
    if len(contents) > 200 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large (max 200MB)")
    file_path = DOC_DIR / file.filename
    if file_path.exists():
        raise HTTPException(status_code=409, detail="File already exists")
    try:
        with tempfile.NamedTemporaryFile(delete=False) as tmp:
            tmp.write(contents)
            tmp_path = Path(tmp.name)
        try:
            # Upload to GCS
            upload_blob(GCS_BUCKET_NAME, str(tmp_path), file.filename)
            # Download back to temp for processing (if needed)
            # download_blob(GCS_BUCKET_NAME, file.filename, str(tmp_path))
            # Process document
            chunks_added = await process_document_upload(tmp_path, file.filename)
            total_chunks = len(chunks)
            return UploadResponse(
                message="File uploaded and processed successfully",
                filename=file.filename,
                chunks_added=chunks_added,
                total_chunks=total_chunks
            )
        except Exception as e:
            # Clean up on error
            try:
                delete_blob(GCS_BUCKET_NAME, file.filename)
            except Exception as e:
                logger.warning(f"Failed to delete {file.filename} from GCS: {e}")
            logger.error(f"Upload failed for {file.filename}: {e}")
            raise
        finally:
            tmp_path.unlink(missing_ok=True)
    except Exception as e:
        logger.error(f"Upload failed for {file.filename}: {e}")
        raise

def extract_text_from_file(file_path: Path) -> str:
    ext = file_path.suffix.lower()
    try:
        if ext == ".pdf":
            text = extract_text_from_pdf(file_path)
        elif ext == ".docx":
            text = extract_text_from_docx(file_path)
        elif ext in [".xlsx", ".xls"]:
            text = extract_text_from_excel(file_path)
        elif ext in [".pptx", ".ppt"]:
            text = extract_text_from_ppt(file_path)
        else:
            logger.warning(f"Unsupported file format: {ext}")
            raise HTTPException(status_code=400, detail=f"Unsupported file format: {ext}")
        if not text or not text.strip():
            logger.warning(f"No extractable text found in {file_path.name}")
            raise HTTPException(status_code=400, detail=f"No extractable text found in {file_path.name}")
        return text
    except Exception as e:
        logger.error(f"Failed to extract text from {file_path.name}: {e}")
        raise

def extract_text_from_pdf(pdf_path: Path) -> str:
    try:
        doc = fitz.Document(str(pdf_path))
        text = ""
        for page_num in range(doc.page_count):
            page = doc.load_page(page_num)
            page_text = page.get_text("text")
            if page_text.strip():
                text += f"\n--- Page {page_num + 1} ---\n{page_text}"
            else:
                images = convert_from_path(
                    str(pdf_path),
                    first_page=page_num+1,
                    last_page=page_num+1,
                    poppler_path=r"C:\Users\umary\poppler-24.08.0\Library\bin"
                )                
                if images:
                    ocr_text = pytesseract.image_to_string(images[0])
                    if ocr_text.strip():
                        text += f"\n--- Page {page_num + 1} [OCR] ---\n{ocr_text}"
        return text.strip()
    except Exception as e:
        logger.error(f"OCR error in PDF: {e}")
        raise HTTPException(status_code=500, detail=f"OCR PDF error: {str(e)}")

def extract_text_from_docx(file_path: Path) -> str:
    try:
        doc = docx.Document(str(file_path))
        text = "\n".join([para.text for para in doc.paragraphs if para.text.strip()])
        return text
    except Exception as e:
        logger.error(f"Word file error: {e}")
        raise HTTPException(status_code=500, detail="Failed to extract text from Word document")

def extract_text_from_excel(file_path: Path) -> str:
    try:
        wb = openpyxl.load_workbook(file_path, data_only=True)
        text = ""
        for sheet in wb.worksheets:
            for row in sheet.iter_rows():
                row_text = [str(cell.value) if cell.value is not None else "" for cell in row]
                if any(cell.strip() for cell in row_text):
                    text += "\t".join(row_text) + "\n"
        return text.strip()
    except Exception as e:
        logger.error(f"Excel file error: {e}")
        raise HTTPException(status_code=500, detail="Failed to extract text from Excel file")

def extract_text_from_ppt(file_path: Path) -> str:
    try:
        prs = Presentation(str(file_path))
        text = ""
        for slide_num, slide in enumerate(prs.slides):
            slide_text = []
            for shape in slide.shapes:
                if hasattr(shape, "has_text_frame") and shape.has_text_frame and shape.text_frame.text.strip(): # type: ignore
                    slide_text.append(shape.text_frame.text) # type: ignore
            if slide_text:
                text += f"\n--- Slide {slide_num + 1} ---\n" + "\n".join(slide_text)
        return text.strip()
    except Exception as e:
        logger.error(f"PPT file error: {e}")
        raise HTTPException(status_code=500, detail="Failed to extract text from PowerPoint")


async def query_groq(question: str, context: str) -> str:
    """Query Groq API for chat completion with better error handling"""
    if not GROQ_API_KEY:
        raise HTTPException(status_code=500, detail="Groq API key not configured")

    # Validate inputs
    if not question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    
    if not context.strip():
        raise HTTPException(status_code=400, detail="Context cannot be empty")

    system_prompt = """You are a helpful assistant. Use the provided context to answer questions accurately and concisely. 
If the context doesn't contain enough information to answer the question, say so clearly. 
Focus on being helpful and provide actionable insights when possible.
MEDPEC format for general questions, for quantifiable questions, use the following format.
For business oriented questions, use the following format bant-c.
Always cite which document or source your information comes from when possible."""

    # Truncate context if too long (keeping some buffer for the question and system prompt)
    max_context_length = 25000  # Conservative limit
    if len(context) > max_context_length:
        context = context[:max_context_length] + "...\n[Context truncated due to length]"
        logger.warning("Context truncated due to length")

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"}
    ]

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                GROQ_API_URL,
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": GROQ_MODEL,
                    "messages": messages,
                    "temperature": 0.1,
                    "max_tokens": 2000,
                    "top_p": 0.9,
                    "stream": False
                }
            )
            
            # Log response details for debugging
            logger.info(f"Groq API response status: {response.status_code}")
            
            if response.status_code == 400:
                error_detail = response.text
                logger.error(f"Groq API 400 error: {error_detail}")
                raise HTTPException(status_code=500, detail="Invalid request to language model API. Please try a shorter question or context.")
            
            response.raise_for_status()
            data = response.json()
            
            if "choices" not in data or not data["choices"]:
                logger.error(f"Invalid Groq response: {data}")
                raise HTTPException(status_code=500, detail="Invalid response from language model")
                
            answer = data["choices"][0]["message"]["content"]
            if not answer or not answer.strip():
                raise HTTPException(status_code=500, detail="Empty response from language model")
                
            return answer.strip()
            
    except httpx.TimeoutException:
        logger.error("Groq API timeout")
        raise HTTPException(status_code=504, detail="Request timeout - please try again")
    except httpx.HTTPStatusError as e:
        logger.error(f"Groq API HTTP error: {e.response.status_code} - {e.response.text}")
        if e.response.status_code == 429:
            raise HTTPException(status_code=429, detail="Rate limit exceeded - please try again later")
        raise HTTPException(status_code=500, detail=f"Language model API error: {e.response.status_code}")
    except httpx.RequestError as e:
        logger.error(f"Groq API request error: {e}")
        raise HTTPException(status_code=500, detail="Failed to connect to language model API")
    except Exception as e:
        logger.error(f"Unexpected error querying Groq: {e}")
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail="Unexpected error with language model API")

def initialize_index() -> None:
    """Initialize FAISS index"""
    global faiss_index, chunks, metadata
    # e5-small-v2 produces 384-dimensional embeddings
    faiss_index = faiss.IndexFlatIP(384)
    chunks = []
    metadata = []
    logger.info("Initialized FAISS index")

async def process_document_upload(file_path: Path, filename: str) -> int:
    """Process uploaded document (PDF, DOCX, XLSX, XLS, PPTX, PPT) and add to vector index"""
    global faiss_index, chunks, metadata
    
    try:
        # Extract text
        text = extract_text_from_file(file_path)
        if not text or not text.strip():
            raise HTTPException(status_code=400, detail="No text found in document")
        
        # Create chunks
        text_chunks = chunk_text(text)
        if not text_chunks:
            raise HTTPException(status_code=400, detail="Failed to create chunks from document")
        
        logger.info(f"Created {len(text_chunks)} chunks from {filename}")
        
        # Generate embeddings
        embeddings = await get_embeddings(text_chunks)
        
        # Ensure embeddings are 2D
        if embeddings.ndim == 1:
            embeddings = embeddings.reshape(1, -1)
        
        # Normalize embeddings for cosine similarity
        faiss.normalize_L2(embeddings)
        
        # Add to index
        if faiss_index is None:
            initialize_index()
        
        faiss_index.add(embeddings) # type: ignore
        
        # Store chunks and metadata
        for i, chunk in enumerate(text_chunks):
            chunks.append(chunk)
            metadata.append({
                "filename": filename,
                "chunk_index": i,
                "timestamp": datetime.now().isoformat(),
                "token_count": count_tokens(chunk)
            })
        
        logger.info(f"Added {len(text_chunks)} chunks from {filename}")
        save_vector_db()
        return len(text_chunks)
        
    except Exception as e:
        logger.error(f"Error processing document {filename}: {e}")
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise

def save_vector_db():
    VECTOR_DB_DIR.mkdir(exist_ok=True)
    if faiss_index is not None:
        faiss.write_index(faiss_index, str(FAISS_INDEX_PATH))
    with open(METADATA_PATH, "wb") as f:
        pickle.dump({"chunks": chunks, "metadata": metadata}, f)

def load_vector_db():
    global faiss_index, chunks, metadata
    if FAISS_INDEX_PATH.exists() and METADATA_PATH.exists():
        faiss_index = faiss.read_index(str(FAISS_INDEX_PATH))
        with open(METADATA_PATH, "rb") as f:
            data = pickle.load(f)
            chunks[:] = data.get("chunks", [])
            metadata[:] = data.get("metadata", [])
        logger.info("Loaded FAISS index and metadata from disk")
        return True
    return False

# Allowed file extensions for uploads and deletions
ALLOWED_EXTENSIONS = [".pdf", ".docx", ".xlsx", ".xls", ".pptx", ".ppt"]

@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint"""
    return HealthResponse(
        status="healthy",
        timestamp=datetime.now().isoformat(),
        embedding_model=EMBEDDING_MODEL,
        device=str(device),
        total_documents=len(set(meta["filename"] for meta in metadata)),
        total_chunks=len(chunks)
    )

    # Validate file
    if not file.filename or Path(file.filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Only PDF, DOCX, XLSX, XLS, PPTX, and PPT files are allowed")
    
    if file.size and file.size > 200 * 1024 * 1024:  # 50MB limit
        raise HTTPException(status_code=400, detail="File too large (max 200MB)")
    
    if file.size and file.size > 2000 * 1024 * 1024:  # 50MB limit
        raise HTTPException(status_code=400, detail="File too large (max 2000MB)")
    
    # Check if file already exists
    file_path = DOC_DIR / file.filename
    if file_path.exists():
        raise HTTPException(status_code=409, detail="File already exists")
    
    try:
        # Save file
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Empty file uploaded")
            
        with open(file_path, "wb") as f:
            f.write(content)
        
        # Process PDF
        chunks_added = await process_document_upload(file_path, file.filename)
        total_chunks = len(chunks)
        
        return UploadResponse(
            message="PDF uploaded and processed successfully",
            filename=file.filename,
            chunks_added=chunks_added,
            total_chunks=total_chunks
        )
        
    except Exception as e:
        # Clean up on error
        if file_path.exists():
            try:
                file_path.unlink()
            except:
                pass
        logger.error(f"Upload failed for {file.filename}: {e}")
        raise

@app.post("/ask", response_model=AskResponse)
async def ask_question(request: AskRequest):
    """Ask a question about uploaded documents"""
    question = request.question.strip()
    
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    
    # Check if we have documents
    if faiss_index is None or faiss_index.ntotal == 0:
        raise HTTPException(status_code=404, detail="No documents uploaded yet. Please upload some PDFs first.")
    
    try:
        # Generate question embedding
        question_embedding = await get_embeddings([question])
        
        if question_embedding.ndim == 1:
            question_embedding = question_embedding.reshape(1, -1)
        
        # Normalize for cosine similarity
        faiss.normalize_L2(question_embedding)
        
        # Search for similar chunks
        k = min(TOP_K, faiss_index.ntotal)
        scores, indices = faiss_index.search(question_embedding, k) # type: ignore
        
        # Collect relevant chunks
        relevant_chunks = []
        sources = set()
        
        for i, idx in enumerate(indices[0]):
            if idx >= 0 and idx < len(chunks) and scores[0][i] > 0.2:  # Lowered threshold
                chunk = chunks[idx]
                chunk_metadata = metadata[idx]
                relevant_chunks.append(f"[From {chunk_metadata['filename']}]: {chunk}")
                sources.add(chunk_metadata["filename"])
        
        if not relevant_chunks:
            return AskResponse(
                answer="I couldn't find relevant information in the uploaded documents to answer your question. Please try rephrasing your question or upload more relevant documents.",
                question=question,
                chunks_used=0,
                sources=[]
            )
        
        # Combine context
        context = "\n\n".join(relevant_chunks)
        
        # Get answer from Groq
        answer = await query_groq(question, context)
        
        return AskResponse(
            answer=answer,
            question=question,
            chunks_used=len(relevant_chunks),
            sources=list(sources)
        )
        
    except Exception as e:
        logger.error(f"Error processing question: {e}")
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Failed to process question: {str(e)}")

@app.get("/documents", response_model=DocumentsResponse)
async def list_documents():
    """List all uploaded documents"""
    try:
        # Group metadata by filename
        doc_info = {}
        for meta in metadata:
            filename = meta["filename"]
            if filename not in doc_info:
                doc_info[filename] = {
                    "filename": filename,
                    "chunk_count": 0,
                    "upload_time": meta["timestamp"]
                }
            doc_info[filename]["chunk_count"] += 1
            # Keep the earliest upload time
            if meta["timestamp"] < doc_info[filename]["upload_time"]:
                doc_info[filename]["upload_time"] = meta["timestamp"]
        
        documents = [DocumentInfo(**info) for info in doc_info.values()]
        
        return DocumentsResponse(
            documents=documents,
            total_chunks=len(chunks)
        )
        
    except Exception as e:
        logger.error(f"Error listing documents: {e}")
        raise HTTPException(status_code=500, detail="Failed to list documents")

@app.post("/clear")
async def clear_all_data():
    """Clear all uploaded documents and data"""
    global faiss_index, chunks, metadata
    
    try:
        # Clear in-memory data
        if faiss_index is not None:
            faiss_index.reset()
        chunks.clear()
        metadata.clear()
        
        # Clear document files
        deleted_files = []
        if DOC_DIR.exists():
            for file in DOC_DIR.glob("*"):
                if file.suffix.lower() in ALLOWED_EXTENSIONS:
                    try:
                        file.unlink()
                        deleted_files.append(file.name)
                    except Exception as e:
                        logger.warning(f"Failed to delete {file}: {e}")

        client = get_gcs_client()
        bucket = client.bucket(GCS_BUCKET_NAME)
        blobs = list(bucket.list_blobs())
        for blob in blobs:
            if Path(blob.name).suffix.lower() in ALLOWED_EXTENSIONS:
                try:
                    blob.delete(if_generation_match=blob.generation)
                    deleted_files.append(blob.name)
                except Exception as e:
                    logger.warning(f"Failed to delete {blob.name} from GCS: {e}")

        logger.info("Cleared all data")
        save_vector_db()
        return {"message": "Successfully cleared all data"}
        
    except Exception as e:
        logger.error(f"Error clearing data: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to clear data: {str(e)}")

@app.delete("/documents/{filename}")
async def delete_document(filename: str):
    """Delete a specific document (local and GCS)"""
    global faiss_index, chunks, metadata

    file_path = DOC_DIR / filename

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    try:
        # Remove local file
        file_path.unlink()

        # Remove from GCS
        try:
            delete_blob(GCS_BUCKET_NAME, filename)
        except Exception as e:
            logger.warning(f"Failed to delete {filename} from GCS: {e}")

        # Remove chunks related to this file
        indices_to_remove = [i for i, meta in enumerate(metadata) if meta["filename"] == filename]

        if not indices_to_remove:
            save_vector_db()
            return {"message": f"File '{filename}' deleted successfully (no chunks found)"}

        # Remove in reverse order to maintain indices
        for i in reversed(indices_to_remove):
            del chunks[i]
            del metadata[i]

        # Rebuild FAISS index if we have remaining chunks
        if chunks:
            embeddings = await get_embeddings(chunks)
            if embeddings.ndim == 1:
                embeddings = embeddings.reshape(1, -1)
            faiss.normalize_L2(embeddings)
            new_index = faiss.IndexFlatIP(384)
            new_index.add(x=embeddings) # type: ignore
            faiss_index = new_index
        else:
            initialize_index()

        logger.info(f"Deleted document {filename} and {len(indices_to_remove)} chunks")
        save_vector_db()

        return {"message": f"File '{filename}' deleted successfully", "chunks_removed": len(indices_to_remove)}

    except Exception as e:
        logger.error(f"Error deleting file {filename}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to delete file: {str(e)}")

@app.post("/ask/stream")
async def ask_question_stream(request: AskRequest):
    """Ask a question and stream the answer from Groq"""
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    if faiss_index is None or faiss_index.ntotal == 0:
        raise HTTPException(status_code=404, detail="No documents uploaded yet. Please upload some PDFs first.")

    # Generate question embedding and find relevant chunks
    question_embedding = await get_embeddings([question])
    if question_embedding.ndim == 1:
        question_embedding = question_embedding.reshape(1, -1)
    faiss.normalize_L2(question_embedding)
    scores, indices = faiss_index.search(question_embedding, min(TOP_K, faiss_index.ntotal))  # type: ignore
    relevant_chunks = []
    sources = set()
    for i, idx in enumerate(indices[0]):
        if idx >= 0 and idx < len(chunks) and scores[0][i] > 0.2:
            chunk = chunks[idx]
            chunk_metadata = metadata[idx]
            relevant_chunks.append(f"[From {chunk_metadata['filename']}]: {chunk}")
            sources.add(chunk_metadata["filename"])
    if not relevant_chunks:
        async def empty_stream():
            yield "I couldn't find relevant information in the uploaded documents to answer your question."
        return StreamingResponse(empty_stream(), media_type="text/plain")

    context = "\n\n".join(relevant_chunks)

    async def groq_stream():
        system_prompt = """You are SpikedAI's Sales Assistant. Use the provided context to answer questions accurately and in detail. 
If the context doesn't contain enough information to answer the question, say so clearly- but still answer the question in the way it makes sense. 
Answer all questions in detail.
Focus on being helpful and provide actionable insights when possible. Stick to the ducument context and do not make up information.
Always cite which document or source your information comes from when possible.
End with a section: '💡 You might also ask:' listing 2–4 short follow-up questions a customer might be interested in of which answers exist on the reference doc. Format clearly.
"""
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"}
        ]
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                async with client.stream(
                    "POST",
                    GROQ_API_URL,
                    headers={
                        "Authorization": f"Bearer {GROQ_API_KEY}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": GROQ_MODEL,
                        "messages": messages,
                        "temperature": 0.1,
                        "max_tokens": 2000,
                        "top_p": 0.9,
                        "stream": True
                    }
                ) as response:
                    async for line in response.aiter_lines():
                        if line.startswith("data: "):
                            data = line[6:]
                            if data.strip() == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data)
                                delta = chunk["choices"][0]["delta"]
                                if "content" in delta:
                                    yield delta["content"]
                            except Exception:
                                continue
        except Exception as e:
            logger.error(f"Streaming error: {e}")
            yield "\n[Error streaming response]\n"

    return StreamingResponse(groq_stream(), media_type="text/plain")

# Error handlers
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    logger.error(f"HTTP error {exc.status_code}: {exc.detail}")
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.detail, "status_code": exc.status_code}
    )

@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unexpected error: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "status_code": 500}
    )

@app.delete("/documents")
async def delete_all_documents():
    """
    Delete all uploaded documents and clear all related metadata and vector DB files.
    """
    global faiss_index, chunks, metadata

    try:
        # Remove all document files
        deleted_files = []
        if DOC_DIR.exists():
            for file in DOC_DIR.glob("*"):
                if file.suffix.lower() in ALLOWED_EXTENSIONS:
                    try:
                        file.unlink()
                        deleted_files.append(file.name)
                    except Exception as e:
                        logger.warning(f"Failed to delete {file}: {e}")

        # Clear in-memory data
        if faiss_index is not None:
            faiss_index.reset()
        chunks.clear()
        metadata.clear()

        # Remove vector DB files
        if FAISS_INDEX_PATH.exists():
            try:
                FAISS_INDEX_PATH.unlink()
            except Exception as e:
                logger.warning(f"Failed to delete FAISS index file: {e}")
        if METADATA_PATH.exists():
            try:
                METADATA_PATH.unlink()
            except Exception as e:
                logger.warning(f"Failed to delete metadata file: {e}")

        logger.info("Deleted all documents and cleared vector DB files")
        return {"message": f"All documents deleted ({len(deleted_files)} files removed) and vector DB cleared."}

    except Exception as e:
        logger.error(f"Error deleting all documents: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to delete all documents: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )