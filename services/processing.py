import logging
import os
import asyncio
import traceback
from pathlib import Path
from typing import List

import docx
import fitz  # PyMuPDF
import openpyxl
import pytesseract
from bs4 import BeautifulSoup
from fastapi import HTTPException
from pdf2image import convert_from_path
from pptx import Presentation
from trafilatura import extract

from core.config import get_g_vars, CHUNK_SIZE, OVERLAP_SIZE, CHUNK_INSERT_BATCH_SIZE, get_tokenizer
from services.ai_helpers import get_embeddings, extract_topics_from_text
from services.storage import fetch_html

logger = logging.getLogger(__name__)

def chunk_text(text: str) -> List[str]:
    g_vars = get_g_vars()
    tokenizer = get_tokenizer()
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
            for page_num in range(doc.page_count):
                page = doc[page_num]
                # Request plain text output; handle multiple possible return types (str, list, dict)
                raw_page_text = page.get_text("text")
                def _normalize_text(pt):
                    if isinstance(pt, str):
                        return pt
                    if isinstance(pt, list):
                        parts = []
                        for item in pt:
                            if isinstance(item, dict):
                                parts.append(item.get("text", ""))
                            else:
                                parts.append(str(item))
                        return "\n".join(p for p in parts if p)
                    if isinstance(pt, dict):
                        if "text" in pt and isinstance(pt["text"], str):
                            return pt["text"]
                        return " ".join(str(v) for v in pt.values() if v)
                    return str(pt) if pt is not None else ""
                page_text = _normalize_text(raw_page_text)
                if page_text and page_text.strip():
                    text += f"\n--- Page {page_num + 1} ---\n{page_text}"
                else: # Attempt OCR for image-based pages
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
                slide_texts = []
                for shape in slide.shapes:
                    text_frame = getattr(shape, "text_frame", None)
                    if not text_frame:
                        continue
                    shape_text = getattr(text_frame, "text", "")
                    if shape_text and shape_text.strip():
                        slide_texts.append(shape_text)
                if slide_texts:
                    text += "\n".join(slide_texts) + "\n"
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


def extract_text_from_html(html: str) -> str:
    """Extracts clean text from HTML content."""
    extracted_text = extract(html, include_comments=False, include_tables=True)
    if extracted_text:
        return extracted_text.strip()
    soup = BeautifulSoup(html, 'html.parser')
    return soup.get_text(separator='\n', strip=True)

# --- Background Task Core ---
async def embed_and_store_text(source_id: str, text_content: str, user_id: str):
    """
    Reusable core function to chunk, embed, and store text for any source.
    """
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    try:
        logger.info(f"[{source_id}] Starting embed and store process for user '{user_id}'.")
        supabase.table("sources").update({"ingestion_status": "PROCESSING"}).eq("id", source_id).execute()

        text_chunks = chunk_text(text_content)
        if not text_chunks:
            raise ValueError("Content yielded no text chunks.")
        logger.info(f"[{source_id}] Text split into {len(text_chunks)} chunks.")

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
        logger.info(f"[{source_id}] Processing completed successfully.")

    except Exception as e:
        logger.error(f"[{source_id}] Background processing failed: {e}", exc_info=True)
        error_message = f"An unexpected error occurred: {traceback.format_exc()}"
        supabase.table("sources").update({"ingestion_status": "FAILED", "error_message": error_message}).eq("id", source_id).execute()

async def process_and_update_domains(user_id: str, text_content: str):
    """
    Extracts products/services from text and appends them (comma-separated)
    into user_configs.products_services (TEXT).
    """
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    try:
        logger.info(f"Extracting products & services for user '{user_id}'...")

        topics = await extract_topics_from_text(text_content)

        if not topics:
            logger.info("No products or services extracted.")
            return

        # Fetch existing comma-separated TEXT
        res = (
            supabase
            .table("user_configs")
            .select("products_services")
            .eq("user_id", user_id)
            .single()
            .execute()
        )

        raw = res.data.get("products_services") if res.data else ""
        raw = raw or ""

        existing_domains = [
            item.strip()
            for item in raw.split(",")
            if item.strip()
        ]

        existing_set = {item.lower() for item in existing_domains}

        new_domains = [
            t.strip()
            for t in topics
            if t.strip() and t.strip().lower() not in existing_set
        ]

        if not new_domains:
            logger.info(f"No new products or services to add for user '{user_id}'.")
            return

        updated_domains = existing_domains + new_domains
        updated_text = ", ".join(updated_domains)

        supabase.table("user_configs").upsert(
            {
                "user_id": user_id,
                "products_services": updated_text
            },
            on_conflict="user_id"
        ).execute()

        logger.info(
            f"Updated products & services for user '{user_id}' with: {new_domains}"
        )

    except Exception as e:
        logger.error(
            f"Failed to update products & services for user '{user_id}': {e}",
            exc_info=True
        )

# --- Background Task Wrappers ---
async def process_document_background(source_id: str, user_id: str, file_path_str: str, gcs_object_name: str, use_focus: bool = False):
    file_path = Path(file_path_str)
    try:
        from services.storage import upload_to_gcs 
        await upload_to_gcs(file_path_str, gcs_object_name)
        
        full_text = extract_text_from_file(file_path)
        if not full_text:
            raise ValueError("Document yielded no text after extraction.")
        
        # Run Embedding and Domain Extraction in Parallel
        tasks = [embed_and_store_text(source_id, full_text, user_id)]
        
        if use_focus:
            tasks.append(process_and_update_domains(user_id, full_text))
            
        await asyncio.gather(*tasks, return_exceptions=False)

    except Exception as e:
        # The core function already handles DB error state, just log here.
        logger.error(f"[{source_id}] Top-level document processing failed: {e}", exc_info=True)
    finally:
        if os.path.exists(file_path_str):
            os.remove(file_path_str)
            logger.info(f"[{source_id}] Cleaned up temporary file: {file_path_str}")

async def process_website_background(source_id: str, user_id: str, url: str, text_content: str, use_focus: bool = False):
    """
    Processes website content: embeds text and optionally extracts focus domains.
    """
    # Added use_focus and parallel logic for websites
    tasks = [embed_and_store_text(source_id, text_content, user_id)]
    
    if use_focus:
        tasks.append(process_and_update_domains(user_id, text_content))
    
    await asyncio.gather(*tasks, return_exceptions=False)

async def initiate_recrawl_background(source_id: str, user_id: str, url: str):
    """
    Handles fetching new content and processing for a recrawl operation.
    """
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    try:
        logger.info(f"[{source_id}] Starting recrawl operation for URL: {url}")
        
        supabase.table("sources").update({"ingestion_status": "PROCESSING"}).eq("id", source_id).execute()

        html_content = await fetch_html(url)
        text_content = extract_text_from_html(html_content)
        
        if not text_content:
            raise ValueError("Recrawled content yielded no extractable text.")

        supabase.table("chunks").delete().eq("source_id", source_id).execute()
        logger.info(f"[{source_id}] Deleted existing chunks.")

        await embed_and_store_text(source_id, text_content, user_id)
                
    except Exception as e:
        logger.error(f"[{source_id}] Recrawl failed: {e}", exc_info=True)
        error_message = f"Recrawl failed: {traceback.format_exc()}"
        schedule_res = supabase.table("sources").select("recrawl_schedule").eq("id", source_id).single().execute()
        schedule = schedule_res.data.get("recrawl_schedule") if schedule_res.data else "NONE"
        
        new_status = "FAILED" if schedule == "ONCE" else "SCHEDULED"
        
        supabase.table("sources").update({"ingestion_status": new_status, "error_message": error_message}).eq("id", source_id).execute()