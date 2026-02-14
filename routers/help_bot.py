import os
import logging
from typing import List, cast

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from supabase import Client

from openai.types.chat import ChatCompletionMessageParam

from core.config import get_g_vars
from models.schemas import HelpChatRequest, IndexHelpDocsRequest
from services.ai_helpers import (
    match_help_documents,
    stream_openai_response,
    get_embeddings,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/help", tags=["HelpBot"])


# ------------------------------
# TEXT SANITIZATION (REQUIRED)
# ------------------------------

def sanitize_text(text: str) -> str:
    """
    Removes NULL bytes and non-text control characters
    that PostgreSQL cannot store.
    """
    return text.replace("\x00", "").strip()


# ------------------------------
# INDEX DOCUMENTATION ENDPOINT
# ------------------------------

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

    def recursive_chunk_text(text: str):
        if len(text) <= CHUNK_SIZE:
            return [text]

        chunks = []
        start = 0
        while start < len(text):
            end = start + CHUNK_SIZE
            chunks.append(text[start:end])
            start = end - CHUNK_OVERLAP

        return chunks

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

        chunks = recursive_chunk_text(text_content)

        embeddings = await get_embeddings(chunks)
        if embeddings.size == 0:
            continue

        for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
            clean_chunk = sanitize_text(chunk)

            if not clean_chunk:
                continue

            supabase.table("help_documents").insert({
                "content": clean_chunk,
                "metadata": {
                    "source": file_name,
                    "chunk_index": i,
                    "total_chunks": len(chunks),
                },
                "embedding": embedding.tolist(),
            }).execute()

            chunk_count += 1

        indexed_count += 1

    return {
        "message": f"Indexed {indexed_count} files, {chunk_count} chunks created."
    }


# ------------------------------
# CHAT ENDPOINT (STREAMING)
# ------------------------------

@router.post("/chat")
async def chat_with_help_bot(request: HelpChatRequest):
    g_vars = get_g_vars()
    supabase: Client = g_vars["supabase"]

    # 1. Semantic Retrieval (delegated to ai_helpers)
    context_chunks = await match_help_documents(
        query=request.message,
        supabase=supabase,
        match_threshold=0.75,
        match_count=10,
    )

    if not context_chunks:
        return {
            "message": "Information not found in documentation. Please contact support at _dev@spiked.ai_."
        }
    
    context_chunks = sorted(
        context_chunks,
        key=lambda c: request.message.lower() in c["content"].lower(),
        reverse=True
    )

    context_str = "\n\n".join(
        f"---\nSource: {c['metadata']['source']}\n{c['content']}\n"
        for c in context_chunks
        if c.get("content")
    )

    if len(context_str) > 40000:
        context_str = context_str[:40000]

    # 2. System Prompt
    system_prompt = """
You are the SpikedAI Admin Assistant.

You MUST answer using the provided context.
Do NOT say information is missing.
Extract and structure the most relevant instructions or explanations available.
If the answer is incomplete, provide the best possible guidance based strictly on the context.

RULES:
- Output valid Markdown only
- Keep answers CONCISE and direct
- Include only relevant sections from the following format:

1. One sentence overview (no heading) - if needed

2. **Steps:** (only if there are actions to take)
   1. First action (1-2 sentences)
   2. Second action (1-2 sentences)

3. **Details:** (only if additional context is helpful)
   - Key point with **bold** for emphasis

4. **Note:** / **Best Practices:** / **Caution:** (only if relevant)

Use semantically related content even if it is not an exact question match.
Do not add commentary outside the required structure.
"""

    messages: List[ChatCompletionMessageParam] = [
        {"role": "system", "content": system_prompt}
    ]

    if request.history:
        messages.extend(
            cast(ChatCompletionMessageParam, msg)
            for msg in request.history[-4:]
        )

    messages.append({
        "role": "user",
        "content": f"Context:\n{context_str}\n\nQuestion: {request.message}",
    })

    # 3. Stream OpenAI Response
    async def generate():
        async for token in stream_openai_response(
            messages=messages,
            model="gpt-4o-mini",
        ):
            yield token

    return StreamingResponse(generate(), media_type="text/plain")
