import os
import logging
import json
from typing import List, cast
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from supabase import Client

from services.ai_helpers import (
    get_openai_async_client, 
    get_embeddings, 
    stream_openai_response,
    parse_json_from_llm_response
)
from core.config import get_g_vars
from models.schemas import HelpChatRequest, IndexHelpDocsRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/help", tags=["HelpBot"])

# --- Helper Functions ---

def recursive_chunk_text(text: str, chunk_size: int = 1000, chunk_overlap: int = 200) -> List[str]:
    # ... (Keep existing recursive_chunk_text logic as it is a utility)
    pass

# --- INDEX ENDPOINT --- #

@router.post("/index")
async def index_documentation(request: IndexHelpDocsRequest):
    g_vars = get_g_vars()
    supabase: Client = g_vars["supabase"]
    bucket_name = "Spiked Help Docs"

    files = supabase.storage.from_(bucket_name).list(request.bucket_path)
    indexed_count = 0
    chunk_count = 0

    CHUNK_SIZE = 1000  
    CHUNK_OVERLAP = 200

    for file_obj in files:
        file_name = file_obj["name"]
        if not file_name.endswith((".md", ".txt")):
            continue

        file_path = f"{request.bucket_path}/{file_name}"

        try:
            data = supabase.storage.from_(bucket_name).download(file_path)
            text_content = data.decode("utf-8")
        except Exception as e:
            logger.error(f"Failed to download {file_name}: {e}")
            continue

        chunks = recursive_chunk_text(text_content, CHUNK_SIZE, CHUNK_OVERLAP)
        
        # CHANGED: Use the global get_embeddings (handles batching/prefixed_texts internally)
        # Process in one batch for efficiency
        prefixed_chunks = [f"passage: {c}" for c in chunks]
        embeddings = await get_embeddings(prefixed_chunks)

        for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
            supabase.table("help_documents").insert({
                "content": chunk,
                "metadata": {
                    "source": file_name,
                    "chunk_index": i,
                    "total_chunks": len(chunks)
                },
                "embedding": embedding.tolist()
            }).execute()
            chunk_count += 1

        indexed_count += 1

    return {"message": f"Indexed {indexed_count} files, {chunk_count} chunks created."}

# --- CHAT ENDPOINT --- #

@router.post("/chat")
async def chat_with_help_bot(request: HelpChatRequest):
    g_vars = get_g_vars()
    supabase: Client = g_vars["supabase"]

    # 1. Embed Query using global async helper
    query_embedding_list = await get_embeddings([f"query: {request.message}"])
    query_embedding = query_embedding_list[0].tolist()

    # 2. Search Context
    rpc_params = {
        "query_embedding": query_embedding,
        "match_threshold": 0.75,
        "match_count": 3 
    }

    try:
        result = supabase.rpc("match_help_documents", rpc_params).execute()
        context_chunks = result.data
    except Exception as e:
        logger.error(f"Vector search failed: {e}")
        context_chunks = []

    context_str = "\n\n".join(
        [f"Source ({c['metadata']['source']}): {c['content']}" for c in context_chunks]
    )

    # 3. Prepare Messages
    system_prompt = "..." # (Keep existing system prompt)

    messages = [{"role": "system", "content": system_prompt}]
    if request.history:
        messages.extend(request.history[-4:])

    messages.append({
        "role": "user",
        "content": f"Context:\n{context_str}\n\nQuestion: {request.message}"
    })

    # 4. Use Global Streaming Helper
    return StreamingResponse(
        stream_openai_response(messages, model="gpt-4o-mini"), 
        media_type="text/plain"
    )