import logging
import tempfile
from pathlib import Path
from typing import List, Optional
from uuid import uuid4
from urllib.parse import urlparse
from fastapi.responses import RedirectResponse, StreamingResponse
from datetime import timedelta
import asyncio
import io
import httpx

from fastapi import APIRouter, HTTPException, UploadFile, File, BackgroundTasks, Depends, Form

from core.config import ALLOWED_EXTENSIONS, GCS_DOCS_PREFIX, GCS_BUCKET_NAME, get_g_vars, GCS_BUCKET_NAME
from core.dependencies import get_user_id_from_token
from models.schemas import (
    UploadResponse, StatusResponse, DocumentResponse, UpdateSourceRequest,
    CrawlResponse, CrawlRequest, ChunkResponse, RecrawlRequest
)
from services.processing import process_document_background, process_website_background, extract_text_from_html, initiate_recrawl_background
from services.storage import delete_source_background, fetch_html

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Document & Website Management"])

@router.post("/upload", response_model=UploadResponse, status_code=202)
async def upload_document(
    background_tasks: BackgroundTasks,
    user_id: str = Depends(get_user_id_from_token),
    file: UploadFile = File(...),
    description: Optional[str] = Form(None),
    spaces: Optional[str] = Form(None),
    use_focus: bool = Form(False)  
):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    original_filename = file.filename or "document"
    if Path(original_filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type.")

    response = supabase.table("sources").select("id").eq("filename", original_filename).eq("user_id", user_id).execute()
    if response.data:
        raise HTTPException(status_code=409, detail=f"Document '{original_filename}' already exists.")

    spaces_list = [s.strip() for s in spaces.split(',')] if spaces else []
    gcs_object_name = f"{GCS_DOCS_PREFIX}{user_id}/{uuid4()}_{original_filename}"
    gcs_url = f"gcs://{GCS_BUCKET_NAME}/{gcs_object_name}"
    
    source_record = supabase.table("sources").insert({
        "filename": original_filename, "url": gcs_url, "source_type": "document",
        "ingestion_status": "PENDING", "user_id": user_id,
        "description": description, "spaces": spaces_list
    }).execute()
    source_id = source_record.data[0]['id']

    with tempfile.NamedTemporaryFile(delete=False, suffix=f"_{original_filename}") as tmp:
        tmp.write(await file.read())
        temp_file_path = tmp.name
    
    background_tasks.add_task(process_document_background, source_id, user_id, temp_file_path, gcs_object_name, use_focus)
    
    return UploadResponse(message="File upload accepted.", source_id=source_id, filename=original_filename)

@router.get("/status/{source_id}", response_model=StatusResponse)
async def get_ingestion_status(source_id: str, user_id: str = Depends(get_user_id_from_token)):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    response = supabase.table("sources").select("*").eq("id", source_id).eq("user_id", user_id).single().execute()
    if not response.data:
        raise HTTPException(status_code=404, detail="Source ID not found.")
    return StatusResponse(**response.data)

@router.get("/documents", response_model=List[DocumentResponse])
async def list_user_documents(user_id: str = Depends(get_user_id_from_token)):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    
    response = supabase.table("sources") \
        .select("id, filename, url, created_at, description, spaces, ingestion_status") \
        .eq("user_id", user_id) \
        .eq("source_type", "document") \
        .execute()
        
    documents = []
    for doc in response.data:
        documents.append(
            DocumentResponse(
                id=doc.get("id"),
                filename=doc.get("filename"),
                url=doc.get("url"),
                created_at=doc.get("created_at"),
                description=doc.get("description"),
                spaces=doc.get("spaces", []),
                status=doc.get("ingestion_status"),
                recrawl_schedule=doc.get("recrawl_schedule")
            )
        )
    return documents

@router.get("/download/{source_id}", tags=["Document Management"])
async def download_document(
    source_id: str,
    user_id: str = Depends(get_user_id_from_token)
):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    gcs_client = g_vars["gcs_client"]

    source_res = (
        supabase.table("sources")
        .select("url, filename")
        .eq("id", source_id)
        .eq("user_id", user_id)
        .single()
        .execute()
    )

    if not source_res.data:
        raise HTTPException(status_code=404, detail="Document not found or permission denied.")

    gcs_url = source_res.data.get("url")
    filename = source_res.data.get("filename")

    if not gcs_url or not gcs_url.startswith(f"gcs://{GCS_BUCKET_NAME}/"):
        raise HTTPException(status_code=404, detail="File not found in cloud storage.")

    try:
        object_name = gcs_url.replace(f"gcs://{GCS_BUCKET_NAME}/", "")
        bucket = gcs_client.bucket(GCS_BUCKET_NAME)
        blob = bucket.blob(object_name)

        content_buffer = io.BytesIO()
        await asyncio.to_thread(blob.download_to_file, content_buffer)
        content_buffer.seek(0)

        media_type = "application/octet-stream"
        disposition = "attachment"

        if filename.lower().endswith(".pdf"):
            media_type = "application/pdf"
            disposition = "inline"
        elif filename.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
            ext = filename.split(".")[-1].lower()
            media_type = f"image/{ext if ext != 'jpg' else 'jpeg'}"
            disposition = "inline"
        elif filename.lower().endswith(".txt"):
            media_type = "text/plain"
            disposition = "inline"

        return StreamingResponse(
            content_buffer,
            media_type=media_type,
            headers={"Content-Disposition": f'{disposition}; filename="{filename}"'}
        )

    except Exception as e:
        logger.error(f"Failed to stream file {object_name}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Could not process download.")

@router.delete("/documents/{source_id}", status_code=202)
async def delete_document(source_id: str, background_tasks: BackgroundTasks, user_id: str = Depends(get_user_id_from_token)):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    check_res = supabase.table("sources").select("id").eq("id", source_id).eq("user_id", user_id).single().execute()
    if not check_res.data:
        raise HTTPException(status_code=404, detail="Source not found.")
    
    background_tasks.add_task(delete_source_background, source_id, user_id)
    return {"message": f"Deletion for source '{source_id}' initiated."}

@router.patch("/sources/{source_id}", status_code=200)
async def update_source_metadata(source_id: str, request: UpdateSourceRequest, user_id: str = Depends(get_user_id_from_token)):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    update_data = request.dict(exclude_unset=True)
    if not update_data:
        raise HTTPException(status_code=400, detail="No update information provided.")
    update_data["updated_at"] = "now()"
    response = supabase.table("sources").update(update_data).eq("id", source_id).eq("user_id", user_id).execute()
    if not response.data:
        raise HTTPException(status_code=404, detail="Source not found or permission denied.")
    return {"message": "Source updated successfully.", "updated_fields": response.data[0]}

@router.post("/crawl", response_model=CrawlResponse, status_code=202)
async def crawl_website(request: CrawlRequest, background_tasks: BackgroundTasks, user_id: str = Depends(get_user_id_from_token)):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    url_str = str(request.url)
    response = supabase.table("sources").select("id").eq("url", url_str).eq("user_id", user_id).execute()
    if response.data:
        raise HTTPException(status_code=409, detail=f"URL '{url_str}' has already been indexed.")

    try:
        html_content = await fetch_html(url_str)
    except httpx.HTTPStatusError as e:
        logger.error(f"Failed to fetch {url_str}: {e}")
        raise HTTPException(status_code=400, detail="The website prohibits web crawlers.") 
       
    text_content = extract_text_from_html(html_content)
    if not text_content:
        raise HTTPException(status_code=400, detail="No extractable text found at the URL.")

    filename = urlparse(url_str).netloc
    source_record = supabase.table("sources").insert({
        "filename": filename, "url": url_str, "source_type": "website",
        "ingestion_status": "PENDING", "user_id": user_id,
        "description": request.description, "spaces": request.spaces
    }).execute()
    source_id = source_record.data[0]['id']

    background_tasks.add_task(process_website_background, source_id, user_id, url_str, text_content, getattr(request, 'use_focus', False))
    return CrawlResponse(message="Website crawl accepted.", source_id=source_id, url=url_str)

@router.patch("/sources/{source_id}/recrawl", status_code=202)
async def recrawl_source(
    source_id: str,
    request: RecrawlRequest,
    background_tasks: BackgroundTasks,
    user_id: str = Depends(get_user_id_from_token)
):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    check_res = (
        supabase.table("sources")
        .select("id, url, source_type")
        .eq("id", source_id)
        .eq("user_id", user_id)
        .single()
        .execute()
    )

    if not check_res.data:
        raise HTTPException(status_code=404, detail="Source not found or permission denied.")
    
    source = check_res.data
    if source["source_type"] != "website":
        raise HTTPException(status_code=400, detail="Only website sources can be recrawled via this endpoint.")
    
    update_data = {
        "recrawl_schedule": request.schedule,
        "ingestion_status": "PENDING" if request.schedule == "ONCE" else "SCHEDULED" 
    }
    
    supabase.table("sources").update(update_data).eq("id", source_id).execute()
    
    if request.schedule == "ONCE":
        background_tasks.add_task(initiate_recrawl_background, source_id, user_id, source['url'])
        return {"message": f"Immediate recrawl for source '{source_id}' initiated."}
    
    return {"message": f"Recrawl schedule for source '{source_id}' updated to '{request.schedule}'. A job will run shortly."}

@router.get("/websites", response_model=List[DocumentResponse])
async def list_user_websites(user_id: str = Depends(get_user_id_from_token)):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    response = supabase.table("sources") \
        .select("id, filename, url, created_at, description, spaces, ingestion_status, recrawl_schedule") \
        .eq("user_id", user_id) \
        .eq("source_type", "website") \
        .execute()

    websites = []
    for doc in response.data:
        websites.append(
            DocumentResponse(
                id=doc.get("id"),
                filename=doc.get("filename"),
                url=doc.get("url"),
                created_at=doc.get("created_at"),
                description=doc.get("description"),
                spaces=doc.get("spaces", []),
                status=doc.get("ingestion_status"),
                recrawl_schedule=doc.get("recrawl_schedule")            )
        )
    return websites


@router.get("/sources/{source_id}/chunks", response_model=List[ChunkResponse], tags=["Chunks"])
async def get_source_chunks(
    source_id: str,
    page: int = 1,
    page_size: int = 20,
    user_id: str = Depends(get_user_id_from_token)
):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    offset = (page - 1) * page_size

    source_check = (
        supabase.table("sources")
        .select("id")
        .eq("id", source_id)
        .eq("user_id", user_id)
        .single()
        .execute()
    )

    if not source_check.data:
        raise HTTPException(status_code=404, detail="Source not found")

    response = (
        supabase.table("chunks")
        .select("id, source_id, content, created_at, chunk_metadata")
        .eq("source_id", source_id)
        .range(offset, offset + page_size - 1)
        .execute()
    )

    return response.data or []