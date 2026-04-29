import math
import logging
import json
from collections import Counter
from typing import List, cast

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from openai.types.chat import ChatCompletionMessageParam

from models.schemas import TutorialChatRequest
from services.ai_helpers import stream_openai_response, get_openai_async_client

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tutorials", tags=["TutorialsBot"])

STOP_WORDS = {
    'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
    'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could',
    'should', 'may', 'might', 'to', 'of', 'in', 'for', 'on', 'with', 'at',
    'by', 'from', 'as', 'into', 'i', 'it', 'its', 'this', 'that', 'what',
    'how', 'and', 'but', 'or', 'if', 'your', 'my', 'their', 'just', 'not'
}

BLOCKED_TOPICS = {
    'prime minister', 'president', 'cricket', 'football', 'weather',
    'recipe', 'movie', 'stock price', 'bitcoin', 'celebrity',
    'election', 'covid', 'hospital', 'song', 'lyrics'
}


def is_blocked(query: str) -> bool:
    q = query.lower()
    return any(topic in q for topic in BLOCKED_TOPICS)


def bm25_retrieve(query: str, context: str, top_k: int = 8) -> str:
    raw_chunks = [c.strip() for c in context.split("\n\n") if c.strip()]
    if not raw_chunks:
        return context

    q_terms = [
        w for w in query.lower().split()
        if len(w) > 2 and w not in STOP_WORDS
    ]
    if not q_terms:
        return "\n\n".join(raw_chunks[:top_k])

    def tokenize(text: str):
        return [
            w for w in text.lower().split()
            if len(w) > 2 and w not in STOP_WORDS
        ]

    tokenized = [tokenize(c) for c in raw_chunks]
    avg_len = sum(len(t) for t in tokenized) / max(len(tokenized), 1)
    N = len(raw_chunks)

    df = Counter()
    for tokens in tokenized:
        for term in set(tokens):
            df[term] += 1

    K1, B = 1.5, 0.75
    scores = []
    for i, tokens in enumerate(tokenized):
        tf_map = Counter(tokens)
        score = 0.0
        for term in q_terms:
            tf = tf_map.get(term, 0)
            if tf == 0:
                continue
            idf = math.log((N + 1) / (df.get(term, 0) + 1)) + 1
            norm = tf * (K1 + 1) / (
                tf + K1 * (1 - B + B * len(tokens) / avg_len)
            )
            score += idf * norm
        if query.lower() in raw_chunks[i].lower():
            score *= 1.4
        scores.append((i, score))

    scores.sort(key=lambda x: x[1], reverse=True)
    return "\n\n".join(raw_chunks[i] for i, _ in scores[:top_k])


def build_app_context_block(app_context) -> str:
    if not app_context:
        return ""

    lines = ["\n\n─────────────────────────────────────"]
    lines.append("CURRENT SCREEN CONTEXT:")
    lines.append("─────────────────────────────────────")

    if app_context.current_page:
        lines.append(f"📍 User is currently on: {app_context.current_page}")
    if app_context.user_role:
        lines.append(f"👤 User role: {app_context.user_role}")
    if app_context.errors:
        lines.append("🚨 Active errors on screen:")
        for err in app_context.errors:
            lines.append(f"   - {err}")
    if app_context.form_state:
        lines.append("📋 Current form/settings state:")
        for key, value in app_context.form_state.items():
            display = value if value and value not in [
                "", "false", "null", "undefined"
            ] else "Not configured ❌"
            lines.append(f"   - {key}: {display}")

    lines.append("─────────────────────────────────────")
    return "\n".join(lines)


@router.post("/chat")
async def chat_with_tutorials_bot(request: TutorialChatRequest):

    # 1. Block clearly unrelated topics
    if is_blocked(request.message):
        async def out_of_scope():
            yield (
                "I'm the SpikedAI Platform Assistant and can only help with "
                "questions about the SpikedAI platform, its features, setup, "
                "and tutorials. Please ask me something related to SpikedAI! 😊"
            )
            payload = json.dumps({
                "__suggestions__": {
                    "label": "Here's what I can help with:",
                    "questions": [
                        "How do I connect Jira to SpikedAI?",
                        "How do I set up Live Assist?",
                        "What should I configure first?",
                    ],
                    "actions": [
                        {
                            "type": "prompt",
                            "label": "🚀 Get Started",
                            "value": "What should I set up first?"
                        },
                        {
                            "type": "prompt",
                            "label": "📖 View Tutorials",
                            "value": "Show me what tutorials are available"
                        }
                    ]
                }
            })
            yield f"\n\n__SUGGESTIONS__{payload}"
        return StreamingResponse(out_of_scope(), media_type="text/plain")

    # 2. BM25 retrieval
    relevant_context = bm25_retrieve(
        query=request.message,
        context=request.context,
        top_k=8
    )

    if not relevant_context.strip():
        relevant_context = request.context[:8000]

    # Debug logs
    logger.info(f"Context length received: {len(request.context)} chars")
    logger.info(f"Relevant context lines: {len(relevant_context.splitlines())} lines")

    # 3. Screen context block
    app_context_block = build_app_context_block(request.app_context)

    # 4. System prompt
    system_prompt = f"""
You are the SpikedAI Platform Assistant — a smart, friendly guide helping users
navigate the SpikedAI platform confidently.

STRICT RULES:
- Answer questions related to SpikedAI platform, features, tutorials, and setup.
- Use the Tutorial Context provided below as your PRIMARY source of answers.
- If the answer is partially in the context, use what is available and be helpful.
- Only say "I don't have details" if the topic is COMPLETELY absent from context.
- NEVER make up information not in the context.
- For completely unrelated questions (politics, sports, celebrities), say:
  "I'm here to help with SpikedAI only! Try asking me about features, setup, or tutorials. 😊"

SCREEN AWARENESS (HIGH PRIORITY):
- Check CURRENT SCREEN CONTEXT below first.
- If errors or empty required fields exist, show ⚠️ warning and guide to fix BEFORE answering.

TUTORIAL GUIDANCE:
- Answer step by step using Tutorial Context.
- Check prerequisites before answering.
- Guide one step at a time, never overwhelm.
- If content is spread across multiple sections, combine into a clear answer.

RESPONSE STYLE:
- Use Markdown: **bold**, numbered steps, bullet points.
- Keep under 200 words.
- Be friendly and conversational, not robotic.
- End with ONE specific follow-up question relevant to the current topic.
{app_context_block}
"""

    # 5. Build messages
    messages: List[ChatCompletionMessageParam] = [
        {"role": "system", "content": system_prompt}
    ]

    if request.history:
        messages.extend(
            cast(ChatCompletionMessageParam, msg)
            for msg in request.history[-6:]
        )

    messages.append({
        "role": "user",
        "content": f"Tutorial Context:\n{relevant_context}\n\nUser Question: {request.message}",
    })

    # 6. Stream answer + generate suggestions
    async def generate():
        full_answer = ""

        async for token in stream_openai_response(
            messages=messages,
            model="gpt-4o-mini",
        ):
            full_answer += token
            yield token

        try:
            client = await get_openai_async_client()

            suggestion_response = await client.chat.completions.create(
                model="gpt-4o-mini",
                temperature=0.5,
                max_tokens=300,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You generate follow-up suggestions for a SpikedAI tutorial assistant.\n\n"
                            "Generate exactly 3 follow-up questions using this structure:\n\n"
                            "Question 1: The immediate NEXT STEP in the same workflow\n"
                            "Question 2: Another useful step in the same feature/topic\n"
                            "Question 3: A CLOSELY RELATED feature or topic (not the same, not random)\n\n"
                            "Rules:\n"
                            "- Q1 and Q2 must be direct next steps from the answer given\n"
                            "- Q3 must be related but different (e.g. if Jira → suggest Slack or another integration)\n"
                            "- Never go too deep or too specific\n"
                            "- Never repeat the original question\n"
                            "- Keep each question under 10 words\n"
                            "- No generic questions like 'Can you explain more?' or 'What is SpikedAI?'\n\n"
                            "Return ONLY valid JSON, no markdown, no explanation:\n"
                            "{\n"
                            '  "questions": ["next step q", "another step q", "related topic q"],\n'
                            '  "actions": [\n'
                            '    {"type": "yesno", "label": "Did this step work?",\n'
                            '     "yes": "Great! Want to continue to the next step?",\n'
                            '     "no": "Let me help troubleshoot. What went wrong?"},\n'
                            '    {"type": "prompt", "label": "▶ Next Step",\n'
                            '     "value": "the immediate next step message for the current topic"}\n'
                            "  ]\n"
                            "}"
                        )
                    },
                    {
                        "role": "user",
                        "content": (
                            f"User asked: {request.message}\n\n"
                            f"Assistant answered: {full_answer}\n\n"
                            f"Tutorial context:\n{relevant_context}\n\n"
                            "Generate 3 questions: 2 next steps for same topic, "
                            "1 closely related topic."
                        )
                    }
                ]
            )

            raw = suggestion_response.choices[0].message.content or ""
            cleaned = raw.strip().replace("```json", "").replace("```", "").strip()
            parsed = json.loads(cleaned)

            suggestions = {
                "label": "What would you like to do next?",
                "questions": parsed.get("questions", []),
                "actions": parsed.get("actions", [])
            }

        except Exception as e:
            logger.error(f"Suggestion generation failed: {e}")
            suggestions = {
                "label": "What would you like to do next?",
                "questions": [
                    "What is the next step?",
                    "Are there any prerequisites?",
                    "How do I set up other integrations?"
                ],
                "actions": [
                    {
                        "type": "yesno",
                        "label": "Did this step work?",
                        "yes": "Great! Want to continue to the next step?",
                        "no": "Let me help troubleshoot. What went wrong?"
                    },
                    {
                        "type": "prompt",
                        "label": "▶ Next Step",
                        "value": f"What is the next step after {request.message}?"
                    }
                ]
            }

        suggestions_payload = json.dumps({"__suggestions__": suggestions})
        yield f"\n\n__SUGGESTIONS__{suggestions_payload}"

    return StreamingResponse(generate(), media_type="text/plain")