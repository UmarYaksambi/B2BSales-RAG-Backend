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

from core.config import get_g_vars, GROQ_API_URL, GROQ_API_KEY, GROQ_MODEL, OPENAI_CHAT_MODEL

logger = logging.getLogger(__name__)
openai_client = None

def get_openai_client() -> openai.OpenAI:
    """Initializes and returns a thread-safe OpenAI client."""
    global openai_client
    if openai_client is None:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY environment variable is not set.")
        openai_client = openai.OpenAI(api_key=api_key)
    return openai_client

def average_pool(last_hidden_states, attention_mask):
    last_hidden = last_hidden_states.masked_fill(~attention_mask[..., None].bool(), 0.0)
    return last_hidden.sum(dim=1) / attention_mask.sum(dim=1)[..., None]

async def get_embeddings(texts: List[str]) -> np.ndarray:
    g_vars = get_g_vars()
    embedding_tokenizer = g_vars["embedding_tokenizer"]
    embedding_model = g_vars["embedding_model"]
    device = g_vars["device"]

    if not texts: return np.array([])
    prefixed_texts = [f"passage: {text.strip()}" for text in texts if text and text.strip()]
    if not prefixed_texts: return np.array([])
    batch_dict = embedding_tokenizer(prefixed_texts, max_length=512, padding=True, truncation=True, return_tensors='pt').to(device)
    
    def compute_embeddings_sync(model, batch):
        with torch.no_grad():
            return model(**batch)
            
    outputs = await asyncio.to_thread(compute_embeddings_sync, embedding_model, batch_dict)
    embeddings = average_pool(outputs.last_hidden_state, batch_dict['attention_mask'])
    embeddings = torch.nn.functional.normalize(embeddings, p=2, dim=1)
    return embeddings.cpu().numpy().astype(np.float32)

async def stream_groq_response(messages: List[dict]) -> AsyncGenerator[str, None]:
    """Queries the Groq API and streams the response."""
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST", GROQ_API_URL,
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json={"model": GROQ_MODEL, "messages": messages, "temperature": 0.2, "max_tokens": 4096, "stream": True}
            ) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes():
                    if chunk:
                        chunk_str = chunk.decode('utf-8')
                        for line in chunk_str.splitlines():
                            if line.startswith("data:"):
                                data = line[len("data: "):]
                                if data.strip() == "[DONE]": break
                                try:
                                    delta = json.loads(data)
                                    content = delta['choices'][0]['delta'].get('content')
                                    if content: yield content
                                except json.JSONDecodeError: continue
    except Exception as e:
        logger.error(f"Groq stream failed: {e}", exc_info=True)
        yield "Error: Failed to get response from language model."

async def call_groq_llm(prompt: str, system_prompt: Optional[str] = None, max_tokens: int = 2000, is_json: bool = False) -> str:
    """Generic function to call the Groq LLM API."""
    try:
        messages = [{"role": "user", "content": prompt}]
        if system_prompt:
            messages.insert(0, {"role": "system", "content": system_prompt})
        
        json_payload = {
            "model": GROQ_MODEL, "messages": messages,
            "max_tokens": max_tokens, "temperature": 0.3
        }
        if is_json:
            json_payload["response_format"] = {"type": "json_object"}

        async with httpx.AsyncClient() as client:
            response = await client.post(
                GROQ_API_URL,
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json=json_payload,
                timeout=90.0
            )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="The request to the AI model timed out.")
    except Exception as e:
        logger.error(f"Groq LLM call failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"The AI model service returned an error: {e}")

def parse_json_from_llm_response(response: str) -> dict:
    """Extracts a JSON object from a string, handling markdown code fences."""
    try:
        json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', response, re.DOTALL)
        json_str = json_match.group(1) if json_match else response[response.find('{'):response.rfind('}')+1]
        return json.loads(json_str)
    except (json.JSONDecodeError, AttributeError) as e:
        logger.error(f"Failed to parse JSON from LLM response. Error: {e}. Response: {response}")
        raise ValueError("The AI model returned a response that could not be parsed as JSON.")

async def call_openai_llm(prompt: str, system_prompt: Optional[str] = None, max_tokens: int = 2000, is_json: bool = False) -> str:
    """Generic function to call the OpenAI LLM API."""
    client = get_openai_client()
    try:
        messages = [{"role": "user", "content": prompt}]
        if system_prompt:
            messages.insert(0, {"role": "system", "content": system_prompt})
        
        response_format = {"type": "json_object"} if is_json else None

        messages_param = cast(Any, messages)
        response_format_param = cast(Any, response_format)
        response = await asyncio.to_thread(
            client.chat.completions.create,
            model='gpt-4o',
            messages=messages_param,
            max_tokens=max_tokens,
            response_format=response_format_param
        )
        content = response.choices[0].message.content
        if content is None:
            logger.error("OpenAI LLM returned empty content.", exc_info=True)
            raise HTTPException(status_code=502, detail="The AI model returned no content.")
        return content  
    except Exception as e:
        logger.error(f"OpenAI LLM call failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"The AI model service returned an error: {e}")

async def extract_topics_from_text(text: str) -> List[str]:
    """Uses OpenAI to extract 3-6 technical domains or keywords from text."""
    system_prompt = (
"""
You are an expert content analyzer.

Your task is to extract a concise set of high-level technical domains, keywords, or topics that best represent the provided document.

You MUST identify and include the document's **primary domain or central subject** as the first topic. This primary topic should clearly describe what the document is fundamentally about.

The number of topics must be **adaptive to the document size and complexity**:
- For short or narrowly focused documents, extract **2-3 topics**
- For medium-length documents, extract **3-4 topics**
- For long or complex documents, extract **5-6 topics**

Topics must:
- Be high-level and semantically meaningful
- Capture the core technical themes of the document
- Avoid redundancy and overly granular or low-level details
- Be phrased as clear, human-readable domain or topic labels

These topics will be used to determine whether a user's question is relevant to this document during a meeting.

Return the result **STRICTLY** as a JSON object with a single key `"topics"` containing a list of strings.
Do not include any additional text, explanations, or formatting outside the JSON.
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
        return topics[:6] # Ensure max 6
    except Exception as e:
        logger.error(f"Failed to extract topics: {e}")
        return []