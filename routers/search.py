import asyncio
import json
import logging
from urllib.parse import quote

import openai
from openai._exceptions import APIError, RateLimitError, APIConnectionError
from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse

from core.config import get_g_vars, TOP_K, BASE_URL, OPENAI_CHAT_MODEL
from core.dependencies import get_user_id_from_token, get_current_user_settings
from core.prompts import SEARCH_SYSTEM_PROMPT, SEARCH_BEYOND_BASE_SYSTEM_PROMPT, FOLLOWUP_SYSTEM_PROMPT
from models.schemas import AskRequest, SettingsModel, AskBeyondResponse, FollowupRequest, FollowupResponse, FollowupQuestions
from services.ai_helpers import (
    get_embeddings, 
    stream_groq_response, 
    call_groq_llm, 
    stream_openai_response, 
    get_openai_async_client
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Search AI"])


@router.post("/ask")
async def ask_question(
    request: AskRequest,
    user_id: str = Depends(get_user_id_from_token),
    settings: SettingsModel = Depends(get_current_user_settings)
):
    """
    Ask a question against uploaded documents using semantic search.
    Returns a streaming response with relevant context.
    """
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    question = request.question.strip()
    
    # Get embeddings for the question
    query_embedding = await get_embeddings([f"query: {question}"])
    
    # Search for relevant chunks
    db_response = supabase.rpc('match_chunks', {
        'query_embedding': query_embedding[0].tolist(),
        'match_threshold': 0.3,
        'match_count': TOP_K,
        'p_user_id': user_id
    }).execute()

    if not db_response.data:
        async def no_docs_stream(): 
            yield "I could not find any relevant documents to answer your question."
        return StreamingResponse(no_docs_stream(), media_type="text/event-stream")

    # Build context from search results
    context_text = ""
    unique_sources = {}
    for item in db_response.data:
        context_text += (
            f"Source File: {item['filename']}\n"
            f"Description: {item.get('description', 'N/A')}\n"
            f"Content: {item['content']}\n\n"
        )
        
        source_id = item['source_id']
        if source_id not in unique_sources:
            unique_sources[source_id] = {
                "filename": item['filename'],
                "description": item.get("description"),
                "source_id": source_id
            }

    sources_list = list(unique_sources.values())
    sources_json = json.dumps(sources_list)

    # --- Construct Sales & Meeting Context ---
    sales_context_lines = []
    if settings.seller_company:
        sales_context_lines.append(f"- **Seller Company:** {settings.seller_company}")
    if settings.seller_name:
        sales_context_lines.append(f"- **Seller Name:** {settings.seller_name}")
    if settings.client_company:
        sales_context_lines.append(f"- **Client Company:** {settings.client_company}")
    if settings.client_names:
        sales_context_lines.append(f"- **Client Name(s):** {settings.client_names}")
    if settings.products_services:
        sales_context_lines.append(f"- **Products/Services:** {settings.products_services}")
    if settings.product_domain:
        sales_context_lines.append(f"- **Product Domain:** {settings.product_domain}")

    sales_context_str = "\n".join(sales_context_lines)

    system_prompt = SEARCH_SYSTEM_PROMPT
    
    if settings.custom_prompt or sales_context_str or settings.executive_snapshot or settings.strategic_keywords:
        
        keywords_str = settings.strategic_keywords
        if isinstance(keywords_str, list):
            keywords_str = ", ".join(keywords_str)
        if not keywords_str:
            keywords_str = "None"

        system_prompt = (
            f"**Sales & Meeting Context:**\n{sales_context_str if sales_context_str else 'N/A'}\n\n"
            f"Use the sales context to better tailor your answers to the user's business and meeting needs.\n\n"
            f"**User's Custom Instructions:**\n{settings.custom_prompt or 'N/A'}\n\n"
            f"**Executive Snapshot:**\n{settings.executive_snapshot or 'N/A'}\n\n"
            f"**Strategic Keywords:** {keywords_str}. "
            f"Use these keywords in the answer and highlight them in ***bold italics***.\n\n"
            f"**Core Task:**\n{SEARCH_SYSTEM_PROMPT}\n\n"
            f"Respond **strictly in Markdown format**."
        )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Context:\n{context_text}\n\nQuestion: {question}"}
    ]

    return StreamingResponse(
        stream_groq_response(messages),
        media_type="text/event-stream",
        headers={
            "X-Sources": sources_json,
            "X-Accel-Buffering": "no",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        }
    )


@router.post("/followup", response_model=FollowupResponse, summary="Generate follow-up questions from context")
async def get_followup_questions(
    request: FollowupRequest,
    user_id: str = Depends(get_user_id_from_token)
):
    """
    Takes a question, finds relevant context from documents, and generates
    two sets of follow-up questions based on that context.
    """
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    question = request.question.strip()

    # --- Step 1: Get Context from Database ---
    query_embedding = await get_embeddings([f"query: {question}"])
    if query_embedding.size == 0:
        raise HTTPException(status_code=500, detail="Could not generate query embedding.")

    db_response = supabase.rpc('match_chunks', {
        'query_embedding': query_embedding[0].tolist(),
        'match_threshold': 0.4,
        'match_count': TOP_K,
        'p_user_id': user_id
    }).execute()

    if not db_response.data:
        # Per the rules, return empty lists if no context is found.
        return FollowupResponse(
            followUps=FollowupQuestions(
                salesFollowupQuestions=[], 
                clientFollowupQuestions=[]
            )
        )

    context_text = "\n\n".join([item['content'] for item in db_response.data])

    # --- Step 2: Generate Follow-up Questions ---
    followup_prompt = f"""
    **Original Question:**
    {question}

    **Context:**
    {context_text}

    Based on the rules, generate the JSON object with follow-up questions.
    """

    try:
        response_str = await call_groq_llm(
            followup_prompt, 
            FOLLOWUP_SYSTEM_PROMPT, 
            max_tokens=1024, 
            is_json=True
        )
        response_data = json.loads(response_str)

        sales_questions = response_data.get("salesFollowupQuestions", [])
        client_questions = response_data.get("clientFollowupQuestions", [])

        return FollowupResponse(
            followUps=FollowupQuestions(
                salesFollowupQuestions=sales_questions,
                clientFollowupQuestions=client_questions
            )
        )
    except (ValueError, json.JSONDecodeError) as e:
        logger.error(f"Failed to parse followup questions from LLM: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error processing follow-up questions from AI model.")
    except Exception as e:
        logger.error(f"An unexpected error occurred in get_followup_questions: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred.")


@router.post("/askBeyond", response_model=AskBeyondResponse, summary="Ask a question with web search")
async def ask_beyond(
    request: AskRequest,
    settings: SettingsModel = Depends(get_current_user_settings)
):
    """
    Ask a question with web search capabilities using OpenAI's search model.
    """
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    # Use the async client instead of sync
    client = await get_openai_async_client()
    
    try:
        custom_prompt_section = settings.custom_prompt or ""
        final_system_prompt = (
            f"**[CUSTOM INSTRUCTIONS]**\n{custom_prompt_section}\n\n"
            f"**[GENERAL INSTRUCTIONS]**\n{SEARCH_BEYOND_BASE_SYSTEM_PROMPT}"
        )

        # Use async call instead of sync with asyncio.to_thread
        completion = await client.chat.completions.create(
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
        
    except APIConnectionError:
        logger.error("OpenAI API call timeout in ask_beyond")
        raise HTTPException(status_code=504, detail="The request to the AI model timed out.")
    except openai.APIError as e:
        logger.error(f"OpenAI API call failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"Failed to get a response from the AI model: {e}")
    except Exception as e:
        logger.error(f"An unexpected error occurred in ask_beyond: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred.")