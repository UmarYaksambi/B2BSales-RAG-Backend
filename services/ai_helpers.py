import os
import asyncio
import json
import logging
import re
from typing import List, AsyncGenerator, Any, cast, Optional

import httpx
import numpy as np
import openai
import torch
from fastapi import HTTPException
from google import genai
from google.genai import types

from core.config import get_g_vars, GROQ_API_URL, GROQ_API_KEY, GROQ_MODEL, OPENAI_CHAT_MODEL, GEMINI_API_KEY

logger = logging.getLogger(__name__)

# --- Production-Grade Configuration ---
STREAMING_TIMEOUT = 30.0
NON_STREAMING_TIMEOUT = 10.0
CONNECT_TIMEOUT = 5.0
MAX_KEEPALIVE = 50
MAX_CONNECTIONS = 200

# --- Global Clients (Singleton Pattern with Thread Safety) ---
_clients_lock = asyncio.Lock()
_async_httpx_client: Optional[httpx.AsyncClient] = None
_openai_async_client: Optional[openai.AsyncOpenAI] = None
_gemini_client: Optional[genai.Client] = None


async def get_httpx_client() -> httpx.AsyncClient:
    """Get or create global HTTP client with optimized connection pooling."""
    global _async_httpx_client
    async with _clients_lock:
        if _async_httpx_client is None:
            _async_httpx_client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    timeout=STREAMING_TIMEOUT,
                    connect=CONNECT_TIMEOUT,
                    read=STREAMING_TIMEOUT,
                    write=10.0,
                    pool=5.0
                ),
                limits=httpx.Limits(
                    max_keepalive_connections=MAX_KEEPALIVE,
                    max_connections=MAX_CONNECTIONS,
                    keepalive_expiry=30.0
                ),
                http2=True,  # Enable HTTP/2 for better performance
                follow_redirects=True
            )
            logger.info("Initialized global HTTPX client with HTTP/2 and connection pooling")
    return _async_httpx_client


async def get_openai_async_client() -> openai.AsyncOpenAI:
    """Get or create global OpenAI async client with retry logic."""
    global _openai_async_client
    async with _clients_lock:
        if _openai_async_client is None:
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise RuntimeError("OPENAI_API_KEY environment variable is not set.")
            _openai_async_client = openai.AsyncOpenAI(
                api_key=api_key,
                timeout=httpx.Timeout(
                    timeout=NON_STREAMING_TIMEOUT,
                    connect=CONNECT_TIMEOUT
                ),
                max_retries=2  # Built-in retry logic
            )
            logger.info("Initialized global OpenAI async client with retry logic")
    return _openai_async_client


async def get_gemini_client() -> genai.Client:
    """Get or create global Gemini client with optimized settings."""
    global _gemini_client
    async with _clients_lock:
        if _gemini_client is None:
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                raise RuntimeError("GEMINI_API_KEY environment variable is not set.")
            _gemini_client = genai.Client(
                api_key=api_key,
                http_options={'timeout': NON_STREAMING_TIMEOUT}
            )
            logger.info("Initialized global Gemini client")
    return _gemini_client


async def cleanup_clients():
    """Cleanup function for graceful shutdown of all API clients."""
    global _async_httpx_client, _openai_async_client, _gemini_client
    
    if _async_httpx_client:
        await _async_httpx_client.aclose()
        _async_httpx_client = None
        logger.info("Closed HTTPX client")
    
    if _openai_async_client:
        await _openai_async_client.close()
        _openai_async_client = None
        logger.info("Closed OpenAI async client")
    
    _gemini_client = None
    
    logger.info("All API clients cleaned up successfully")


def average_pool(last_hidden_states, attention_mask):
    """Average pooling for embeddings."""
    last_hidden = last_hidden_states.masked_fill(~attention_mask[..., None].bool(), 0.0)
    return last_hidden.sum(dim=1) / attention_mask.sum(dim=1)[..., None]


async def get_embeddings(texts: List[str]) -> np.ndarray:
    """Generate embeddings for a list of texts using the configured model."""
    g_vars = get_g_vars()
    embedding_tokenizer = g_vars["embedding_tokenizer"]
    embedding_model = g_vars["embedding_model"]
    device = g_vars["device"]

    if not texts:
        return np.array([])
    
    prefixed_texts = [f"passage: {text.strip()}" for text in texts if text and text.strip()]
    if not prefixed_texts:
        return np.array([])
    
    batch_dict = embedding_tokenizer(
        prefixed_texts,
        max_length=512,
        padding=True,
        truncation=True,
        return_tensors='pt'
    ).to(device)
    
    def compute_embeddings_sync(model, batch):
        with torch.no_grad():
            return model(**batch)
            
    outputs = await asyncio.to_thread(compute_embeddings_sync, embedding_model, batch_dict)
    embeddings = average_pool(outputs.last_hidden_state, batch_dict['attention_mask'])
    embeddings = torch.nn.functional.normalize(embeddings, p=2, dim=1)
    return embeddings.cpu().numpy().astype(np.float32)


async def stream_groq_response(messages: List[dict]) -> AsyncGenerator[str, None]:
    """Stream Groq response with optimized connection reuse and error handling."""
    client = await get_httpx_client()
    
    try:
        async with client.stream(
            "POST", 
            GROQ_API_URL,
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json",
                "Connection": "keep-alive"
            },
            json={
                "model": GROQ_MODEL,
                "messages": messages,
                "temperature": 0.2,
                "stream": True,
                "stream_options": {"include_usage": False}  # Reduce payload size
            },
            timeout=STREAMING_TIMEOUT
        ) as response:
            response.raise_for_status()
            
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    data = line[6:]
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                        # Optimized nested dict access
                        if content := chunk.get('choices', [{}])[0].get('delta', {}).get('content'):
                            yield content
                    except (json.JSONDecodeError, IndexError, KeyError):
                        continue
                        
    except httpx.TimeoutException:
        logger.error("Groq request timeout")
        yield "Error: Request timed out."
    except httpx.HTTPStatusError as e:
        logger.error(f"Groq HTTP error: {e.response.status_code}")
        yield "Error: Service unavailable."
    except Exception as e:
        logger.error(f"Groq stream failed: {e}", exc_info=True)
        yield "Error: Failed to get response."


async def call_groq_llm(prompt: str, system_prompt: Optional[str] = None, 
                       max_tokens: int = 2000, is_json: bool = False) -> str:
    """Optimized Groq non-streaming call with proper error handling."""
    client = await get_httpx_client()
    
    messages = [{"role": "user", "content": prompt}]
    if system_prompt:
        messages.insert(0, {"role": "system", "content": system_prompt})
    
    payload = {
        "model": GROQ_MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.3
    }
    
    if is_json:
        payload["response_format"] = {"type": "json_object"}

    try:
        response = await client.post(
            GROQ_API_URL,
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json"
            },
            json=payload,
            timeout=NON_STREAMING_TIMEOUT
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
        
    except httpx.TimeoutException:
        logger.error("Groq LLM call timeout")
        raise HTTPException(status_code=504, detail="The request to the AI model timed out.")
    except httpx.HTTPStatusError as e:
        logger.error(f"Groq HTTP error: {e.response.status_code}")
        raise HTTPException(status_code=502, detail="The AI model service returned an error.")
    except Exception as e:
        logger.error(f"Groq LLM call failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"The AI model service returned an error: {e}")


def parse_json_from_llm_response(response: str) -> dict:
    """Extracts a JSON object from a string, handling markdown code fences."""
    try:
        # Try to find JSON in markdown code blocks
        json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', response, re.DOTALL)
        if json_match:
            json_str = json_match.group(1)
        else:
            # Try to extract JSON object directly
            start = response.find('{')
            end = response.rfind('}')
            if start != -1 and end != -1:
                json_str = response[start:end + 1]
            else:
                json_str = response
        
        return json.loads(json_str)
    except (json.JSONDecodeError, AttributeError) as e:
        logger.error(f"Failed to parse JSON from LLM response. Error: {e}. Response: {response}")
        raise ValueError("The AI model returned a response that could not be parsed as JSON.")


async def call_openai_llm(prompt: str, system_prompt: Optional[str] = None, 
                         max_tokens: int = 2000, is_json: bool = False) -> str:
    """Optimized OpenAI LLM call using async client."""
    client = await get_openai_async_client()
    
    try:
        messages = [{"role": "user", "content": prompt}]
        if system_prompt:
            messages.insert(0, {"role": "system", "content": system_prompt})
        
        kwargs = {
            "model": "gpt-4o",
            "messages": messages,
            "max_tokens": max_tokens,
            "timeout": NON_STREAMING_TIMEOUT
        }
        
        if is_json:
            kwargs["response_format"] = {"type": "json_object"}

        response = await client.chat.completions.create(**kwargs)
        
        content = response.choices[0].message.content
        if content is None:
            logger.error("OpenAI LLM returned empty content.")
            raise HTTPException(status_code=502, detail="The AI model returned no content.")
        return content
        
    except openai.APITimeoutError:
        logger.error("OpenAI LLM call timeout")
        raise HTTPException(status_code=504, detail="The request to the AI model timed out.")
    except openai.APIError as e:
        logger.error(f"OpenAI API error: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"The AI model service returned an error: {e}")
    except Exception as e:
        logger.error(f"OpenAI LLM call failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"The AI model service returned an error: {e}")


async def stream_openai_response(messages: List[dict], model: str = "gpt-4o-mini") -> AsyncGenerator[str, None]:
    """Stream OpenAI response using async client with proper error handling."""
    client = await get_openai_async_client()
    
    try:
        stream = await client.chat.completions.create(
            model=model,
            messages=messages,
            stream=True,
            timeout=STREAMING_TIMEOUT
        )
        
        async for chunk in stream:
            if chunk.choices and (content := chunk.choices[0].delta.content):
                yield content
                
    except openai.APITimeoutError:
        logger.error("OpenAI stream timeout")
        yield "Error: Request timed out."
    except openai.APIError as e:
        logger.error(f"OpenAI API error: {e}")
        yield "Error: Service unavailable."
    except Exception as e:
        logger.error(f"OpenAI stream failed: {e}", exc_info=True)
        yield "Error: Failed to get response."


async def stream_gemini_response(messages: List[dict], model: str = "gemini-2.0-flash") -> AsyncGenerator[str, None]:
    """Stream Gemini response using cached client with optimized error handling."""
    try:
        client = await get_gemini_client()

        gemini_contents = []
        system_instruction = None

        for msg in messages:
            role = msg.get("role")
            content = msg.get("content")
            
            if role == "system":
                system_instruction = content
            elif role == "user":
                gemini_contents.append(
                    types.Content(role="user", parts=[types.Part.from_text(text=content)])
                )
            elif role == "assistant":
                gemini_contents.append(
                    types.Content(role="model", parts=[types.Part.from_text(text=content)])
                )

        # Generate stream
        stream = await client.aio.models.generate_content_stream(
            model=model,
            contents=gemini_contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.2
            )
        )

        async for chunk in stream:
            if chunk.text:
                yield chunk.text

    except asyncio.TimeoutError:
        logger.error("Gemini stream timeout")
        yield "Error: Request timed out."
    except Exception as e:
        logger.error(f"Gemini stream failed: {e}", exc_info=True)
        yield "Error: Failed to get response from language model."


async def extract_topics_from_text(text: str) -> List[str]:
    """Uses OpenAI to extract 3-6 products/services from text."""
    system_prompt = (
"""
You are an information extraction system.

Your task is to identify and extract ALL products, services, offerings, or solutions
explicitly mentioned in the provided document.

Extraction rules:
- Extract ONLY items that are explicitly stated in the text.
- Do NOT infer, guess, or add products/services that are implied.
- Include both tangible products and intangible services.
- Include software, platforms, tools, subscriptions, APIs, features sold as offerings,
  and professional services (e.g. consulting, support, implementation).
- If the same product/service appears multiple times, list it only once.
- Preserve the original wording used in the document.
- Do NOT summarize or describe the items.
- Do NOT include company names unless they are part of the product/service name.

Output format:
Return a JSON array of strings.
Each string must be the exact name or phrase used in the document.

If no products or services are mentioned, return an empty JSON array [].
"""
    )
    
    # Truncate text to fit context window if necessary
    truncated_text = text[:20000]
    
    response = await call_openai_llm(
        prompt=f"Document content:\n\n{truncated_text}",
        system_prompt=system_prompt,
        is_json=True
    )
    
    try:
        data = parse_json_from_llm_response(response)
        topics = data.get("topics", [])
        return topics[:6]  # Ensure max 6
    except Exception as e:
        logger.error(f"Failed to extract topics: {e}")
        return []