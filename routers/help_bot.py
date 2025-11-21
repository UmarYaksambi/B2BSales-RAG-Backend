import os
import logging
from typing import List, cast
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from supabase import Client
import torch
import torch.nn.functional as F

# CHANGED: Import AsyncOpenAI for non-blocking streaming
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionMessageParam

from services.ai_helpers import get_openai_client
from core.config import get_g_vars
from models.schemas import HelpChatRequest, IndexHelpDocsRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/help", tags=["HelpBot"])

# CHANGED: Initialize Async Client
# Note: Ensure OPENAI_API_KEY is set in your environment variables
openai_client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# --- Embedding & Chunking Helpers ---

def mean_pooling(model_output, attention_mask):
    token_embeddings = model_output[0]
    input_mask_expanded = attention_mask.unsqueeze(-1).expand(token_embeddings.size()).float()
    return torch.sum(token_embeddings * input_mask_expanded, 1) / torch.clamp(input_mask_expanded.sum(1), min=1e-9)

def get_embedding(text: str):
    g_vars = get_g_vars()
    tokenizer = g_vars["embedding_tokenizer"]
    model = g_vars["embedding_model"]
    device = g_vars["device"]

    encoded_input = tokenizer(text, padding=True, truncation=True, return_tensors='pt').to(device)

    with torch.no_grad():
        model_output = model(**encoded_input)

    sentence_embeddings = mean_pooling(model_output, encoded_input["attention_mask"])
    sentence_embeddings = F.normalize(sentence_embeddings, p=2, dim=1)

    return sentence_embeddings[0].cpu().tolist()

def recursive_chunk_text(text: str, chunk_size: int = 1000, chunk_overlap: int = 200) -> List[str]:
    """
    Recursively splits text to respect chunk limits while preserving context.
    """
    if not text:
        return []

    separators = ["\n\n", "\n", ". ", " ", ""]

    if len(text) <= chunk_size:
        return [text]

    separator = ""
    for sep in separators:
        if sep in text:
            separator = sep
            break

    splits = text.split(separator) if separator else list(text)

    final_chunks = []
    current_chunk = []
    current_len = 0

    for split in splits:
        split_len = len(split)

        if split_len > chunk_size:
            if current_chunk:
                final_chunks.append(separator.join(current_chunk))
                current_chunk = []
                current_len = 0

            sub = recursive_chunk_text(split, chunk_size, chunk_overlap)
            final_chunks.extend(sub)
            continue

        if current_len + split_len + len(separator) > chunk_size:
            full_chunk = separator.join(current_chunk)
            final_chunks.append(full_chunk)

            overlap_len = 0
            new_buffer = []

            for segment in reversed(current_chunk):
                if overlap_len + len(segment) < chunk_overlap:
                    new_buffer.insert(0, segment)
                    overlap_len += len(segment)
                else:
                    break

            current_chunk = new_buffer
            current_len = sum(len(s) + len(separator) for s in new_buffer)

        current_chunk.append(split)
        current_len += split_len + len(separator)

    if current_chunk:
        final_chunks.append(separator.join(current_chunk))

    return final_chunks


# --- INDEX ENDPOINT --- #

@router.post("/index")
async def index_documentation(request: IndexHelpDocsRequest):
    g_vars = get_g_vars()
    supabase: Client = g_vars["supabase"]
    bucket_name = "Spiked Help Docs"

    files = supabase.storage.from_(bucket_name).list(request.bucket_path)
    indexed_count = 0
    chunk_count = 0

    CHUNK_SIZE = 1000  # Increased slightly for better context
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

        for i, chunk in enumerate(chunks):
            formatted = f"passage: {chunk}"

            try:
                embedding = get_embedding(formatted)
            except Exception as e:
                logger.error(f"Embedding failed for {file_name}: {e}")
                continue

            supabase.table("help_documents").insert({
                "content": chunk,
                "metadata": {
                    "source": file_name,
                    "chunk_index": i,
                    "total_chunks": len(chunks)
                },
                "embedding": embedding
            }).execute()

            chunk_count += 1

        indexed_count += 1

    return {
        "message": f"Indexed {indexed_count} files, {chunk_count} chunks created."
    }


# --- CHAT ENDPOINT (STREAMING) --- #

@router.post("/chat")
async def chat_with_help_bot(request: HelpChatRequest):
    """
    Streaming endpoint that returns raw text tokens as they are generated.
    """
    g_vars = get_g_vars()
    supabase: Client = g_vars["supabase"]

    # 1. Embed Query
    query_text = f"query: {request.message}"
    query_embedding = get_embedding(query_text)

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
    system_prompt = """
You are the SpikedAI Admin Assistant.

RULES:
- Output valid Markdown only
- Keep answers CONCISE and direct
- Include only relevant sections from the following:

1. One sentence overview (no heading) - if needed

2. **Steps:** (only if there are actions to take)
   1. First action (1-2 sentences)
   2. Second action (1-2 sentences)
   3. Continue as needed

3. **Details:** (only if additional context is helpful)
   - Key point with **bold** for emphasis
   - Additional context with *italics* where helpful
   - Only essential information

4. **Note:** / **Best Practices:** / **Caution:** (only if relevant)
   Add warnings, best practices, or important caveats

- If information isn't in the documentation, state: "Information not found in documentation. Please contact support at _dev@spiked.ai_."
- No extra commentary or explanations beyond these sections
- Omit any section that doesn't add value to the answer
"""

    messages: List[ChatCompletionMessageParam] = [
        {"role": "system", "content": system_prompt}
    ]

    if request.history:
        messages.extend([
            cast(ChatCompletionMessageParam, msg)
            for msg in request.history[-4:]
        ])

    # Truncate context if too large (safeguard)
    if len(context_str) > 6000:
        context_str = context_str[:6000]

    messages.append({
        "role": "user",
        "content": f"Context:\n{context_str}\n\nQuestion: {request.message}"
    })

    # 4. Define Async Generator
    async def generate_response():
        try:
            stream = await openai_client.chat.completions.create(
                model="gpt-4o-mini", # Use correct model ID
                messages=messages,
                max_tokens=500,
                stream=True,
                temperature=0.2
            )

            async for chunk in stream:
                content = chunk.choices[0].delta.content
                if content:
                    yield content

        except Exception as e:
            logger.error(f"OpenAI stream error: {e}")
            yield "\n[Error: Unable to generate response]"

    # Return StreamingResponse with text/plain
    return StreamingResponse(generate_response(), media_type="text/plain")