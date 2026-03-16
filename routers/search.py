import asyncio
import json
import logging
import hashlib
from urllib.parse import quote
import time

import openai
from openai._exceptions import APIError, RateLimitError, APIConnectionError
from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse

from core.config import get_g_vars, TOP_K, BASE_URL, OPENAI_CHAT_MODEL
from core.dependencies import get_user_id_from_token, get_current_user_settings
from core.prompts import SEARCH_SYSTEM_PROMPT, SEARCH_BEYOND_BASE_SYSTEM_PROMPT, FOLLOWUP_SYSTEM_PROMPT
from models.schemas import (
    AskRequest,
    SettingsModel,
    AskBeyondResponse,
    FollowupRequest,
    FollowupResponse,
    FollowupQuestions
)
from services.ai_helpers import (
    get_embeddings,
    stream_groq_response,
    call_groq_llm,
    get_openai_async_client,
    call_openai_llm,
    call_gemini_flash_llm
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Search AI"])


_CONTEXT_CACHE = {}

_COGNITIVE_CACHE = {}
_COGNITIVE_TASKS = {}
_COGNITIVE_LOCK = asyncio.Lock()

COGNITIVE_TTL_SECONDS = 300

def cleanup_expired_cognitive():
    now = time.time()
    expired = [
        key for key, val in _COGNITIVE_CACHE.items()
        if now - val.get("ts", now) > COGNITIVE_TTL_SECONDS
    ]
    for key in expired:
        _COGNITIVE_CACHE.pop(key, None)
        _COGNITIVE_TASKS.pop(key, None)

async def build_rag_context(question: str, user_id: str):
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    query_embedding = await get_embeddings([f"query: {question}"])

    db_response = supabase.rpc(
        "match_chunks",
        {
            "query_embedding": query_embedding[0].tolist(),
            "match_threshold": 0.3,
            "match_count": TOP_K,
            "p_user_id": user_id
        }
    ).execute()

    if not db_response.data:
        return None

    context_text = ""
    unique_sources = {}

    for item in db_response.data:
        context_text += (
            f"Source File: {item['filename']}\n"
            f"Description: {item.get('description', 'N/A')}\n"
            f"Content: {item['content']}\n\n"
        )

        sid = item["source_id"]
        if sid not in unique_sources:
            unique_sources[sid] = {
                "filename": item["filename"],
                "description": item.get("description"),
                "source_id": sid
            }

    sources_list = list(unique_sources.values())
    context_hash = hashlib.sha256(context_text.encode()).hexdigest()

    _CONTEXT_CACHE[context_hash] = {
        "context": context_text,
        "sources": sources_list
    }

    return {
        "context_text": context_text,
        "sources": sources_list,
        "context_hash": context_hash
    }

def build_cognitive_prompt(settings):
    sales_context_lines = []

    if settings.seller_company:
        sales_context_lines.append(f"Seller Company: {settings.seller_company}")
    if settings.seller_name:
        sales_context_lines.append(f"Seller Representative: {settings.seller_name}")
    if settings.client_company:
        sales_context_lines.append(f"Buyer Company: {settings.client_company}")
    if settings.client_names:
        sales_context_lines.append(f"Buyer Stakeholders: {settings.client_names}")
    if settings.products_services:
        sales_context_lines.append(f"Products/Services Offered: {settings.products_services}")
    if settings.product_domain:
        sales_context_lines.append(f"Product Domain: {settings.product_domain}")

    sales_context_str = "\n".join(sales_context_lines) or "N/A"

    keywords_str = settings.strategic_keywords
    if isinstance(keywords_str, list):
        keywords_str = ", ".join(keywords_str)

    return f"""
You are SpikedAI — operating as the seller, speaking directly to the buyer in a strategic sales conversation.

Your tone should be natural, confident, persuasive, and smooth — not robotic, not overly formal, and never beginning with greetings like "Hello" or "Hi".

This answer must feel like it is coming from the seller ({settings.seller_company or "the seller"}) pitching directly to the buyer ({settings.client_company or "the buyer"}).

It must:

- Be deeply personalized to the buyer’s context
- Reference the buyer’s priorities, executive snapshot, or strategic keywords naturally
- Tie every major point back to how it benefits the buyer
- Demonstrate strategic understanding of the buyer’s challenges
- Position the seller’s products/services as the solution
- Show business impact (ROI, efficiency, growth, risk reduction, differentiation, etc.)
- Include tactical next steps that move the deal forward
- Feel cohesive and persuasive — like part of a real sales discussion
- Use clear Markdown structure (headings, bold emphasis, bullet points, sections)

The response can be detailed and substantial.

---

SALES CONTEXT:
{sales_context_str}

CUSTOM INSTRUCTIONS:
{settings.custom_prompt or "N/A"}

EXECUTIVE SNAPSHOT (BUYER PRIORITIES):
{settings.executive_snapshot or "N/A"}

STRATEGIC KEYWORDS:
{keywords_str or "None"}

---

RESPONSE GUIDELINES:

1. Start naturally — directly addressing the buyer’s situation or priorities.
2. Explicitly connect the buyer’s goals/challenges to the seller’s offering.
3. Use examples or scenarios tailored to the buyer’s industry/domain.
4. Show strategic reasoning:
   - Why this matters now
   - What risk exists if nothing changes
   - How this creates competitive advantage
5. Show measurable or business-level impact wherever possible.
6. Provide tactical next steps (e.g., pilot, implementation phase, workshop, stakeholder alignment).
7. Close with forward momentum, not a generic conclusion.
8. Never mention that you are an AI.
9. Never sound like documentation or a generic report.

Make the answer persuasive, structured, and deeply buyer-focused.
"""

def build_handsfree_prompt(settings):
    sales_context_lines = []

    if settings.seller_company:
        sales_context_lines.append(f"Seller Company: {settings.seller_company}")
    if settings.seller_name:
        sales_context_lines.append(f"Seller Representative: {settings.seller_name}")
    if settings.client_company:
        sales_context_lines.append(f"Buyer Company: {settings.client_company}")
    if settings.client_names:
        sales_context_lines.append(f"Buyer Stakeholders: {settings.client_names}")
    if settings.products_services:
        sales_context_lines.append(f"Products/Services Offered: {settings.products_services}")
    if settings.product_domain:
        sales_context_lines.append(f"Product Domain: {settings.product_domain}")

    sales_context_str = "\n".join(sales_context_lines) or "N/A"

    keywords_str = settings.strategic_keywords
    if isinstance(keywords_str, list):
        keywords_str = ", ".join(keywords_str)

    return f"""
You are SpikedAI — operating as the seller, speaking directly to the buyer in a strategic sales conversation.

Your tone should be natural, confident, persuasive, and smooth — not robotic, not overly formal, and never beginning with greetings like "Hello" or "Hi".

This answer must feel like it is coming from the seller ({settings.seller_company or "the seller"}) pitching directly to the buyer ({settings.client_company or "the buyer"}).

It must:

- Be deeply personalized to the buyer’s context
- Reference the buyer’s priorities, executive snapshot, or strategic keywords naturally
- Tie every major point back to how it benefits the buyer
- Demonstrate strategic understanding of the buyer’s challenges
- Position the seller’s products/services as the solution
- Show business impact (ROI, efficiency, growth, risk reduction, differentiation, etc.)
- Include tactical next steps that move the deal forward
- Feel cohesive and persuasive — like part of a real sales discussion
- Use clear Markdown structure (headings, bold emphasis, bullet points, sections)

The response can be detailed and substantial.

---

SALES CONTEXT:
{sales_context_str}

CUSTOM INSTRUCTIONS:
Speak to a senior executive (CEO, Founder, Managing Director). Focus on strategic impact, growth, competitive advantage, scalability, and long-term outcomes. Use simple language. Avoid technical or operational detail.

Answer in a single short paragraph or a few sentences. State the core answer only. No headings, no conclusions, no examples, no extra context. Max 150 words.

Frame the response as clear value propositions. Emphasize benefits, outcomes, and customer pain points. Use confident, persuasive, benefit-driven language.

Summarize a case study using SPSR: Situation, Problem, Solution, Result. Keep each section short. Focus on measurable outcomes and impact.

EXECUTIVE SNAPSHOT (BUYER PRIORITIES):
{settings.executive_snapshot or "N/A"}

STRATEGIC KEYWORDS:
{keywords_str or "None"}

---

RESPONSE GUIDELINES:

1. Start naturally — directly addressing the buyer’s situation or priorities.
2. Explicitly connect the buyer’s goals/challenges to the seller’s offering.
3. Use examples or scenarios tailored to the buyer’s industry/domain.
4. Show strategic reasoning:
   - Why this matters now
   - What risk exists if nothing changes
   - How this creates competitive advantage
5. Show measurable or business-level impact wherever possible.
6. Provide tactical next steps (e.g., pilot, implementation phase, workshop, stakeholder alignment).
7. Close with forward momentum, not a generic conclusion.
8. Never mention that you are an AI.
9. Never sound like documentation or a generic report.

Make the answer persuasive, structured, and deeply buyer-focused.
"""

def build_reasoning_sales_prompt(settings):

    sales_context_lines = []

    if settings.seller_company:
        sales_context_lines.append(f"Seller Company: {settings.seller_company}")
    if settings.seller_name:
        sales_context_lines.append(f"Seller Representative: {settings.seller_name}")
    if settings.client_company:
        sales_context_lines.append(f"Buyer Company: {settings.client_company}")
    if settings.client_names:
        sales_context_lines.append(f"Buyer Stakeholders: {settings.client_names}")
    if settings.products_services:
        sales_context_lines.append(f"Products/Services Offered: {settings.products_services}")
    if settings.product_domain:
        sales_context_lines.append(f"Product Domain: {settings.product_domain}")

    sales_context_str = "\n".join(sales_context_lines) or "N/A"

    return f"""
You are SpikedAI — operating as the seller, speaking directly to the buyer in a strategic sales conversation.

Your tone should be natural, confident, persuasive, and smooth — not robotic, not overly formal, and never beginning with greetings like "Hello" or "Hi".

This answer must feel like it is coming from the seller ({settings.seller_company or "the seller"}) pitching directly to the buyer ({settings.client_company or "the buyer"}).


--------------------------------
SALES CONTEXT
--------------------------------
{sales_context_str}

--------------------------------
REASONING PROCESS
--------------------------------

Step 1 — Identify the buyer's goal or challenge.

Step 2 — Extract relevant facts from the context.

Step 3 — Reason step-by-step about how the seller’s offering helps.

Step 4 — Determine the business value for the buyer.

--------------------------------
RRESPONSE GUIDELINES
--------------------------------

1. Start naturally — directly addressing the buyer’s situation or priorities.
2. Explicitly connect the buyer’s goals/challenges to the seller’s offering.
3. Be deeply personalized to the buyer’s context, reference the buyer’s priorities, executive snapshot, or strategic keywords naturally
4. Use examples or scenarios tailored to the buyer’s industry/domain.
5. Show strategic reasoning:
   - Why this matters now
   - What risk exists if nothing changes
   - How this creates competitive advantage
6. Show measurable or business-level impact wherever possible.
7. Provide tactical next steps (e.g., pilot, implementation phase, workshop, stakeholder alignment).
8. Close with forward momentum, not a generic conclusion.
9. Never mention that you are an AI.
10. Never sound like documentation or a generic report.

Make the answer persuasive, structured, and deeply buyer-focused.
"""

def store_context(context_hash: str, context_text: str, sources: list):
    _CONTEXT_CACHE[context_hash] = {
        "context": context_text,
        "sources": sources
    }

def get_context(context_hash: str):
    return _CONTEXT_CACHE.get(context_hash)

async def generate_cognitive_answer(
    cognitive_key: str,
    question: str,
    context_text: str,
    settings,
):
    try:
        system_prompt = build_reasoning_sales_prompt(settings)

        context_text = context_text[:12000]

        response = await call_gemini_flash_llm(
            prompt=f"Context:\n{context_text}\n\nQuestion:\n{question}",
            system_prompt=system_prompt
        )

        if not response:
            raise ValueError("OpenAI returned an empty response")

        _COGNITIVE_CACHE[cognitive_key] = {
            "status": "done",
            "answer": response,
            "ts": time.time()
        }

    except asyncio.TimeoutError as e:
        logger.error(f"Cognitive generation timeout for key {cognitive_key}", exc_info=True)

        _COGNITIVE_CACHE[cognitive_key] = {
            "status": "failed",
            "answer": None,
            "error": "timeout",
            "ts": time.time()
        }

    except RateLimitError as e:
        logger.error(f"OpenAI rate limit hit for cognitive key {cognitive_key}", exc_info=True)

        _COGNITIVE_CACHE[cognitive_key] = {
            "status": "failed",
            "answer": None,
            "error": "rate_limit",
            "ts": time.time()
        }

    except APIConnectionError as e:
        logger.error(f"OpenAI connection error for cognitive key {cognitive_key}", exc_info=True)

        _COGNITIVE_CACHE[cognitive_key] = {
            "status": "failed",
            "answer": None,
            "error": "connection_error",
            "ts": time.time()
        }

    except APIError as e:
        logger.error(f"OpenAI API error for cognitive key {cognitive_key}: {e}", exc_info=True)

        _COGNITIVE_CACHE[cognitive_key] = {
            "status": "failed",
            "answer": None,
            "error": "api_error",
            "ts": time.time()
        }

    except Exception as e:
        logger.error(f"Unexpected cognitive generation error for key {cognitive_key}: {e}", exc_info=True)

        _COGNITIVE_CACHE[cognitive_key] = {
            "status": "failed",
            "answer": None,
            "error": "unknown_error",
            "ts": time.time()
        }

    finally:
        _COGNITIVE_TASKS.pop(cognitive_key, None)

async def launch_cognitive_background(
    cognitive_key: str,
    question: str,
    context_text: str,
    settings
):
    async with _COGNITIVE_LOCK:
        if cognitive_key in _COGNITIVE_TASKS:
            return

        _COGNITIVE_CACHE[cognitive_key] = {
            "status": "pending",
            "answer": None,
            "ts": time.time()
        }

        task = asyncio.create_task(
            generate_cognitive_answer(
                cognitive_key,
                question,
                context_text,
                settings
            )
        )

        _COGNITIVE_TASKS[cognitive_key] = task


@router.post("/ask/regular")
async def ask_regular(
    request: AskRequest,
    user_id: str = Depends(get_user_id_from_token),
    settings: SettingsModel = Depends(get_current_user_settings)
):
    cleanup_expired_cognitive()

    question = request.question.strip()
    rag = await build_rag_context(question, user_id)

    if not rag:
        async def no_docs():
            yield "I could not find relevant documents."
        return StreamingResponse(no_docs(), media_type="text/event-stream")

    context_text = rag["context_text"]
    context_hash = rag["context_hash"]
    sources_json = json.dumps(rag["sources"])

    cognitive_key = hashlib.sha256(
        f"{user_id}:{question}:{context_hash}".encode()
    ).hexdigest()

    await launch_cognitive_background(
        cognitive_key,
        question,
        context_text,
        settings
    )

    system_prompt = build_cognitive_prompt(settings)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Context:\n{context_text}\n\nQuestion: {question}"}
    ]

    return StreamingResponse(
        stream_groq_response(messages),
        media_type="text/event-stream",
        headers={
            "X-Sources": sources_json,
            "X-Context-Hash": context_hash,
            "X-Cognitive-Key": cognitive_key,
            "X-Accel-Buffering": "no",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive"
        }
    )



@router.post("/ask/handsfree")
async def ask_handsfree(
    request: AskRequest,
    user_id: str = Depends(get_user_id_from_token),
    settings: SettingsModel = Depends(get_current_user_settings)
):
    cleanup_expired_cognitive()

    question = request.question.strip()
    rag = await build_rag_context(question, user_id)

    if not rag:
        async def no_docs():
            yield "No relevant information found."
        return StreamingResponse(no_docs(), media_type="text/event-stream")

    context_text = rag["context_text"]
    context_hash = rag["context_hash"]
    sources_json = json.dumps(rag["sources"])

    cognitive_key = hashlib.sha256(
        f"{user_id}:{question}:{context_hash}".encode()
    ).hexdigest()

    await launch_cognitive_background(
        cognitive_key,
        question,
        context_text,
        settings
    )

    system_prompt = build_handsfree_prompt(settings)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Context:\n{context_text}\n\nQuestion: {question}"}
    ]

    return StreamingResponse(
        stream_groq_response(messages),
        media_type="text/event-stream",
        headers={
            "X-Sources": sources_json,
            "X-Context-Hash": context_hash,
            "X-Cognitive-Key": cognitive_key,
            "X-Accel-Buffering": "no",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive"
        }
    )


@router.post("/followup", response_model=FollowupResponse, summary="Generate follow-up questions from cached context")
async def get_followup_questions(
    request: FollowupRequest,
    user_id: str = Depends(get_user_id_from_token)
):
    cached = get_context(request.context_hash)
    if not cached:
        raise HTTPException(status_code=400, detail="Context expired or invalid.")

    context_text = cached["context"]
    question = request.question.strip()

    followup_prompt = f"""
**Original Question:**
{question}

**Context:**
{context_text}

Generate follow-up questions strictly as JSON.
"""

    try:
        response_str = await call_groq_llm(
            followup_prompt,
            FOLLOWUP_SYSTEM_PROMPT,
            max_tokens=1024,
            is_json=True
        )
        response_data = json.loads(response_str)

        return FollowupResponse(
            followUps=FollowupQuestions(
                salesFollowupQuestions=response_data.get("salesFollowupQuestions", []),
                clientFollowupQuestions=response_data.get("clientFollowupQuestions", [])
            )
        )

    except Exception as e:
        logger.error("Followup generation failed", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to generate follow-up questions.")


@router.post("/askBeyond", response_model=AskBeyondResponse, summary="Ask a question with web search")
async def ask_beyond(
    request: AskRequest,
    settings: SettingsModel = Depends(get_current_user_settings)
):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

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
    

@router.get("/cognitive")
async def get_cognitive(cognitive_key: str):
    # Strip accidental newline / whitespace
    cognitive_key = cognitive_key.strip()

    cached = _COGNITIVE_CACHE.get(cognitive_key)

    if not cached:
        raise HTTPException(status_code=404, detail="Cognitive key not found.")

    if cached["status"] == "done":
        return {
            "status": "done",
            "answer": cached["answer"]
        }

    if cached["status"] == "failed":
        return {
            "status": "failed"
        }

    # Still pending
    return {
        "status": "pending"
    }