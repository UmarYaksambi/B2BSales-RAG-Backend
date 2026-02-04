import asyncio
import logging

import httpx
from fastapi import HTTPException

from core.config import get_g_vars, GCS_BUCKET_NAME

logger = logging.getLogger(__name__)


async def upload_to_gcs(file_path_str: str, gcs_object_name: str):
    """Uploads a file to Google Cloud Storage."""
    g_vars = get_g_vars()
    gcs_client = g_vars["gcs_client"]
    
    logger.info(f"Uploading '{file_path_str}' to GCS at '{gcs_object_name}'.")
    
    bucket = gcs_client.bucket(GCS_BUCKET_NAME)
    blob = bucket.blob(gcs_object_name)
    
    await asyncio.to_thread(blob.upload_from_filename, file_path_str)
    
    logger.info(f"File uploaded successfully to GCS.")


async def delete_gcs_object(object_name: str):
    """Deletes an object from Google Cloud Storage."""
    g_vars = get_g_vars()
    gcs_client = g_vars["gcs_client"]
    
    logger.info(f"Deleting GCS object '{object_name}'.")
    
    bucket = gcs_client.bucket(GCS_BUCKET_NAME)
    blob = bucket.blob(object_name)
    
    if await asyncio.to_thread(blob.exists):
        await asyncio.to_thread(blob.delete)
        logger.info(f"GCS object '{object_name}' deleted.")
    else:
        logger.warning(f"GCS object '{object_name}' does not exist, skipping deletion.")


async def delete_source_background(source_id: str, user_id: str):
    """Background task to delete a source and its associated file from GCS."""
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    
    try:
        source_res = supabase.table("sources").select("id, url, user_id").eq("id", source_id).single().execute()
        
        if not source_res.data or source_res.data['user_id'] != user_id:
            logger.warning(f"User '{user_id}' attempted to delete unowned source '{source_id}'.")
            return

        source_url = source_res.data.get('url')
        if source_url and source_url.startswith(f"gcs://{GCS_BUCKET_NAME}/"):
            object_name = source_url.replace(f"gcs://{GCS_BUCKET_NAME}/", "")
            await delete_gcs_object(object_name)

        supabase.table("sources").delete().eq("id", source_id).eq("user_id", user_id).execute()
        logger.info(f"[{source_id}] Deleted source record from database for user '{user_id}'.")
        
    except Exception as e:
        logger.error(f"[{source_id}] An error occurred during background deletion: {e}", exc_info=True)


async def fetch_html(url: str) -> str:
    """
    Fetches HTML content from a URL using optimized HTTPX client.
    Uses the global client from ai_helpers for connection reuse.
    """
    from services.ai_helpers import get_httpx_client
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36"
    }
    
    try:
        client = await get_httpx_client()
        
        response = await client.get(url, headers=headers, timeout=20.0)
        response.raise_for_status()
        
        return response.text
        
    except httpx.TimeoutException:
        logger.error(f"Timeout fetching {url}")
        raise HTTPException(status_code=504, detail=f"Request timeout while fetching URL: {url}")
    except httpx.HTTPStatusError as e:
        logger.error(f"HTTP error {e.response.status_code} fetching {url}")
        raise HTTPException(status_code=400, detail=f"Could not fetch the URL (HTTP {e.response.status_code}): {url}")
    except httpx.RequestError as e:
        logger.error(f"Network error fetching {url}: {e}")
        raise HTTPException(status_code=400, detail=f"Could not fetch the URL: {e}")
    except Exception as e:
        logger.error(f"Unexpected error fetching {url}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Website doesn't allow web scraping. Please download the document and upload it directly.")