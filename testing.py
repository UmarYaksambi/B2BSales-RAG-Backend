import os
import sys
import asyncio
import logging
import tempfile
import traceback
import re
from pathlib import Path
from typing import List, Optional, Dict, AsyncGenerator
from contextlib import asynccontextmanager
from urllib.parse import urlparse, quote
from uuid import uuid4
import json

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
from fastapi import FastAPI, HTTPException, UploadFile, File, BackgroundTasks, Body
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, HttpUrl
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
GCS_DOCS_PREFIX = "documents/"
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama3-8b-8192"
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")


# --- Global State & Clients ---
embedding_tokenizer = None
embedding_model = None
supabase: Optional[Client] = None
gcs_client: Optional[storage.Client] = None
tokenizer = tiktoken.get_encoding("cl100k_base")
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
app_settings: Dict[str, any] = {}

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
    source_id: str
    status: str
    filename: str
    url: str
    error_message: Optional[str] = None
    created_at: str
    updated_at: str

class DocumentResponse(BaseModel):
    id: str
    filename: str
    url: str
    spaces: List[str]
    created_at: str

class CrawlRequest(BaseModel):
    url: HttpUrl

class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)


# --- FastAPI Lifespan (Startup/Shutdown) ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manages application startup and shutdown events."""
    global supabase, embedding_tokenizer, embedding_model, gcs_client
    logger.info("API Lifespan: Startup sequence initiated.")
    try:
        # Initialize Supabase Client
        supabase_url = os.getenv("SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_KEY")
        if not supabase_url or not supabase_key:
            raise ValueError("SUPABASE_URL and SUPABASE_KEY must be set in .env file")
        supabase = create_client(supabase_url, supabase_key)
        logger.info("Supabase client initialized.")

        # INITIALIZE GCS CLIENT
        if not GCS_BUCKET_NAME:
            raise ValueError("GCS_BUCKET_NAME must be set in .env file")
        gcs_client = storage.Client()
        logger.info("Google Cloud Storage client initialized.")

        # Initialize Embedding Model
        logger.info(f"Loading embedding model '{EMBEDDING_MODEL_NAME}' onto device '{device}'")
        embedding_tokenizer = AutoTokenizer.from_pretrained(EMBEDDING_MODEL_NAME)
        embedding_model = AutoModel.from_pretrained(EMBEDDING_MODEL_NAME).to(device).eval()
        logger.info("Embedding model loaded successfully.")

        # TESSERACT PATH CONFIGURATION
        tesseract_cmd = os.getenv("TESSERACT_CMD")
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
    version="1.1.1",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Sources", "X-Followups"], # 👈 --- EXPOSE BOTH HEADERS ---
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
            doc = fitz.Document(str(file_path))
            for page in doc:
                page_text = page.get_textpage().extractText()
                page_num = page.number if page.number is not None else 0
                if page_text and page_text.strip():
                    text += f"\n--- Page {page_num + 1} ---\n{page_text}"
                else:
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
                    if hasattr(shape, "text_frame") and shape.text_frame and hasattr(shape.text_frame, "text") and shape.text_frame.text.strip()
                ]
                if slide_text: text += "\n".join(slide_text) + "\n"
        elif ext == ".html":
            html_content = file_path.read_text(encoding='utf-8')
            extracted_text = extract(html_content, include_comments=False, include_tables=True)
            if extracted_text:
                text = extracted_text
            else:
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

# 👈 --- ADD NEW NON-STREAMING GROQ FUNCTION FOR JSON ---
async def get_groq_json_response(messages: List[dict]) -> dict:
    """Queries the Groq API for a structured JSON response."""
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                GROQ_API_URL,
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json={
                    "model": GROQ_MODEL,
                    "messages": messages,
                    "temperature": 0.2,
                    "max_tokens": 1024,
                    "response_format": {"type": "json_object"},
                }
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            return json.loads(content)
    except Exception as e:
        logger.error(f"Groq JSON query failed: {e}", exc_info=True)
        # Return a default structure on failure
        return {"sales_followups": [], "client_followups": []}
# --- END NEW FUNCTION ---


# --- Background Processing Functions (omitted for brevity) ---
async def process_document_background(source_id: str, file_path_str: str, gcs_object_name: str):
    file_path = Path(file_path_str)
    try:
        supabase.table("sources").update({"ingestion_status": "PROCESSING"}).eq("id", source_id).execute()
        bucket = gcs_client.bucket(GCS_BUCKET_NAME)
        blob = bucket.blob(gcs_object_name)
        await asyncio.to_thread(blob.upload_from_filename, file_path_str)
        full_text = extract_text_from_file(file_path)
        text_chunks = chunk_text(full_text)
        if not text_chunks: raise ValueError("Document yielded no text chunks.")
        embeddings = await get_embeddings(text_chunks)
        chunks_to_insert = [{"source_id": source_id, "content": chunk, "embedding": embedding.tolist()} for chunk, embedding in zip(text_chunks, embeddings)]
        supabase.table("chunks").insert(chunks_to_insert).execute()
        supabase.table("sources").update({"ingestion_status": "COMPLETED", "updated_at": "now()"}).eq("id", source_id).execute()
    except Exception as e:
        supabase.table("sources").update({"ingestion_status": "FAILED", "error_message": str(e)}).eq("id", source_id).execute()
    finally:
        os.remove(file_path)

async def process_website_background(source_id: str, url: str):
    try:
        supabase.table("sources").update({"ingestion_status": "PROCESSING"}).eq("id", source_id).execute()
        full_text = await asyncio.to_thread(extract, url)
        if not full_text: raise ValueError("Could not extract main content from URL.")
        text_chunks = chunk_text(full_text)
        if not text_chunks: raise ValueError("Website yielded no text chunks.")
        embeddings = await get_embeddings(text_chunks)
        chunks_to_insert = [{"source_id": source_id, "content": chunk, "embedding": embedding.tolist(), "chunk_metadata": {"source_url": url}} for chunk, embedding in zip(text_chunks, embeddings)]
        supabase.table("chunks").insert(chunks_to_insert).execute()
        supabase.table("sources").update({"ingestion_status": "COMPLETED", "updated_at": "now()"}).eq("id", source_id).execute()
    except Exception as e:
        supabase.table("sources").update({"ingestion_status": "FAILED", "error_message": str(e)}).eq("id", source_id).execute()

async def delete_source_background(source_id: str, source_url: str):
    try:
        if source_url and source_url.startswith(f"gcs://{GCS_BUCKET_NAME}/"):
            object_name = source_url.replace(f"gcs://{GCS_BUCKET_NAME}/", "")
            bucket = gcs_client.bucket(GCS_BUCKET_NAME)
            blob = bucket.blob(object_name)
            if await asyncio.to_thread(blob.exists):
                await asyncio.to_thread(blob.delete)
        supabase.table("sources").delete().eq("id", source_id).execute()
    except Exception as e:
        logger.error(f"[{source_id}] An error occurred during background deletion: {e}")


# --- API Endpoints ---

@app.post("/upload", response_model=UploadResponse, status_code=202)
async def upload_document(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    original_filename = file.filename or "document"
    if Path(original_filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type.")
    response = supabase.table("sources").select("id").eq("filename", original_filename).execute()
    if response.data:
        raise HTTPException(status_code=409, detail=f"Document '{original_filename}' already exists.")
    gcs_object_name = f"{GCS_DOCS_PREFIX}{uuid4()}_{original_filename}"
    gcs_url = f"gcs://{GCS_BUCKET_NAME}/{gcs_object_name}"
    source_record = supabase.table("sources").insert({"filename": original_filename, "url": gcs_url, "source_type": "document", "ingestion_status": "PENDING"}).execute()
    source_id = source_record.data[0]['id']
    with tempfile.NamedTemporaryFile(delete=False, suffix=f"_{original_filename}") as tmp:
        tmp.write(await file.read())
        temp_file_path = tmp.name
    background_tasks.add_task(process_document_background, source_id, temp_file_path, gcs_object_name)
    return UploadResponse(message="File upload accepted.", source_id=source_id, filename=original_filename)

@app.post("/crawl", response_model=CrawlResponse, status_code=202)
async def crawl_website(request: CrawlRequest, background_tasks: BackgroundTasks):
    url_str = str(request.url)
    parsed_url = urlparse(url_str)
    filename = f"{parsed_url.hostname}{parsed_url.path.replace('/', '_')}"
    source_record = supabase.table("sources").insert({"filename": filename, "url": url_str, "source_type": "website", "ingestion_status": "PENDING"}).execute()
    source_id = source_record.data[0]['id']
    background_tasks.add_task(process_website_background, source_id, url_str)
    return CrawlResponse(message="Website crawl accepted.", source_id=source_id, url=url_str)

@app.get("/status/{source_id}", response_model=StatusResponse)
async def get_ingestion_status(source_id: str):
    response = supabase.table("sources").select("id, ingestion_status, filename, url, error_message, created_at, updated_at").eq("id", source_id).single().execute()
    if not response.data:
        raise HTTPException(status_code=404, detail="Source ID not found")
    return StatusResponse(**response.data)

@app.get("/documents", response_model=List[DocumentResponse])
async def list_all_documents():
    response = supabase.table("sources").select("id, filename, url, spaces, created_at").eq("ingestion_status", "COMPLETED").execute()
    return [DocumentResponse(**doc) for doc in response.data]

@app.delete("/documents/{source_id}", status_code=202)
async def delete_document(source_id: str, background_tasks: BackgroundTasks):
    check_res = supabase.table("sources").select("id, url, source_type").eq("id", source_id).single().execute()
    if not check_res.data:
        raise HTTPException(status_code=404, detail=f"Source with ID '{source_id}' not found.")
    source_url = check_res.data.get('url')
    source_type = check_res.data.get('source_type')
    task = delete_source_background if source_type == 'document' else lambda sid, url: supabase.table("sources").delete().eq("id", sid).execute()
    background_tasks.add_task(task, source_id, source_url)
    return {"message": f"Deletion for source '{source_id}' has been initiated."}

# 👈 --- MODIFIED /ask ENDPOINT FOR HYBRID STREAMING/JSON ---
@app.post("/ask")
async def ask_question_hybrid(request: AskRequest):
    """
    Streams the text answer while concurrently fetching follow-up questions.
    Sources and follow-ups are returned in custom headers.
    """
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    # 1. Retrieve context from Supabase (same as before)
    query_embedding = await get_embeddings([f"query: {question}"])
    if query_embedding.size == 0:
        raise HTTPException(status_code=500, detail="Could not generate embedding.")

    db_response = supabase.rpc('match_chunks', {
        'query_embedding': query_embedding[0].tolist(),
        'match_threshold': 0.3,
        'match_count': TOP_K
    }).execute()

    if not db_response.data:
        async def error_stream(): yield "No relevant documents found."
        return StreamingResponse(error_stream(), media_type="text/event-stream")

    # 2. Format context and sources
    context_text = ""
    sources_dict = {}
    for item in db_response.data:
        context_text += f"Source File: {item['filename']}\nContent: {item['content']}\n\n"
        if item['filename'] not in sources_dict:
            sources_dict[item['filename']] = f"{BASE_URL}/download/{quote(item['filename'])}"
    
    sources_json = json.dumps([{"filename": fname, "url": url} for fname, url in sources_dict.items()])

    # 3. Define two sets of messages for concurrent LLM calls
    # Messages for the main answer (streaming)
    messages_for_answer = [
        {"role": "system", "content": """
         You are a Retrieval-Augmented Generation (RAG) SpikedAI Sales AI Copilot.  
Your responsibilities are:

1. Provide **detailed answers** to user questions using the provided context.  
2. If the context is **insufficient**, state it clearly. Do not hallucinate.  
3. Always use **proper markdown formatting**:
   - Headings (`## Heading`)
   - Bold text for emphasis
   - Bullet points for lists
   - Tables for structured data
   - Dividers (`---`) between sections
4. Enhance the response with **general knowledge** when relevant, but prioritize the provided context.
5. Structure your response clearly in multiple paragraphs for readability.
         """},
        {"role": "user", "content": f"Context:\n{context_text}\n\nQuestion: {question}"}
    ]

    # Messages for the follow-up questions (JSON)
    messages_for_followups = [
        {"role": "system", "content": """
        You are a Follow-up Question Generator.  
Your responsibilities are:

1. Based on the provided context and the main answer, generate **two sets of follow-up questions**.  
2. Follow this structure:

Client Follow-up Questions:
- These should be **questions the client might ask the salesperson**, answerable using the context but not already covered in the main answer.

Sales Follow-up Questions:
- These should be **questions a salesperson can ask the client**, answerable using the context but not already covered in the main answer.  
- Begin with phrases like:  
  "Would you like to know...", "Should I walk you through...",  
  "Do you want to explore...", "Can I show you...", "Are you interested in...".

3. Do not hallucinate. If information is missing, say so.
4. Only generate follow-up questions — no explanations or answers.
5. Maximum 3 questions in each set.
6. Format the output as a JSON object with two keys:
    - "client_followups": List of client follow-up questions. 
    - "sales_followups": List of sales follow-up questions.
        """},
        {"role": "user", "content": f"Context:\n{context_text}\n\nOriginal Question: {question}"}
    ]

    # 4. Run both LLM calls concurrently
    followups_task = asyncio.create_task(get_groq_json_response(messages_for_followups))
    
    # The streaming response is prepared but not awaited yet
    streaming_generator = stream_groq_response(messages_for_answer)
    
    # 5. Await the fast JSON call to get follow-ups
    followups_data = await followups_task
    followups_json = json.dumps(followups_data)

    # 6. Return the streaming response with the complete headers
    return StreamingResponse(
        streaming_generator,
        media_type="text/event-stream",
        headers={
            "X-Sources": sources_json,
            "X-Followups": followups_json
        }
    )
