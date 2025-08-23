import asyncio
import json
import logging
from urllib.parse import quote

import openai
from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse

from core.config import get_g_vars, TOP_K, BASE_URL, OPENAI_CHAT_MODEL
from core.dependencies import get_user_id_from_token, get_current_user_settings
from core.prompts import SEARCH_SYSTEM_PROMPT, SEARCH_BEYOND_BASE_SYSTEM_PROMPT
from models.schemas import AskRequest, SettingsModel, AskBeyondResponse
from services.ai_helpers import get_embeddings, stream_groq_response, get_openai_client

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Search AI"])


@router.post("/ask")
async def ask_question(
    request: AskRequest,
    user_id: str = Depends(get_user_id_from_token),
    settings: SettingsModel = Depends(get_current_user_settings)
):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    query_embedding = await get_embeddings([f"query: {question}"])
    if query_embedding.size == 0:
        raise HTTPException(status_code=500, detail="Could not generate query embedding.")

    db_response = supabase.rpc('match_chunks', {
        'query_embedding': query_embedding[0].tolist(),
        'match_threshold': 0.3,
        'match_count': TOP_K,
        'p_user_id': user_id 
    }).execute()

    if not db_response.data:
        async def no_docs_stream(): yield "I could not find any relevant documents to answer your question."
        return StreamingResponse(no_docs_stream(), media_type="text/event-stream")

    context_text = ""
    sources_dict = {}
    for item in db_response.data:
        context_text += f"Source File: {item['filename']}\nContent: {item['content']}\n\n"
        if item['filename'] not in sources_dict:
            sources_dict[item['filename']] = f"{BASE_URL}/download/{quote(item['filename'])}"
    
    sources_json = json.dumps([{"filename": fname, "url": url} for fname, url in sources_dict.items()])

    system_prompt = SEARCH_SYSTEM_PROMPT
    if settings.custom_prompt:
        system_prompt = f"**User's Custom Instructions:**\n{settings.custom_prompt}\n\n**Core Task:**\n{system_prompt}"

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Context:\n{context_text}\n\nQuestion: {question}"}
    ]

    return StreamingResponse(
        stream_groq_response(messages),
        media_type="text/event-stream",
        headers={"X-Sources": sources_json}
    )

@router.post("/askBeyond", response_model=AskBeyondResponse, summary="Ask a question with web search")
async def ask_beyond(
    request: AskRequest,
    settings: SettingsModel = Depends(get_current_user_settings)
):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    client = get_openai_client()
    try:
        custom_prompt_section = settings.custom_prompt or ""
        final_system_prompt = f"**[CUSTOM INSTRUCTIONS]**\n{custom_prompt_section}\n\n**[GENERAL INSTRUCTIONS]**\n{SEARCH_BEYOND_BASE_SYSTEM_PROMPT}"

        completion = await asyncio.to_thread(
            client.chat.completions.create,
            model=OPENAI_CHAT_MODEL,
            messages=[
                {"role": "system", "content": final_system_prompt},
                {"role": "user", "content": question}
            ],
        )
        answer = completion.choices[0].message.content
        if not answer:
             raise HTTPException(status_code=500, detail="AI model returned an empty answer.")
        return AskBeyondResponse(answer=answer.strip(), question=question)
    except openai.APIError as e:
        logger.error(f"OpenAI API call failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"Failed to get a response from the AI model: {e}")
    except Exception as e:
        logger.error(f"An unexpected error occurred in ask_beyond: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred.")