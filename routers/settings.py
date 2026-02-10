# routers/settings.py

import asyncio
import json
import logging

import openai
from openai._exceptions import APIError, RateLimitError, APIConnectionError
from fastapi import APIRouter, Depends, HTTPException

from core.config import get_g_vars, OPENAI_CHAT_MODEL
from core.dependencies import get_user_id_from_token, get_current_user_settings, _SETTINGS_CACHE
from core.prompts import COMPANY_DOMAINS_SYSTEM_PROMPT
from models.schemas import SettingsModel, CompanyDomainsRequest, CompanyDomainsResponse
from services.ai_helpers import get_openai_async_client, parse_json_from_llm_response

logger = logging.getLogger(__name__)
router = APIRouter(tags=["System & Settings"])


@router.get("/", summary="Health Check")
def read_root():
    """Provides a simple health check endpoint."""
    return {"status": "SpikedAI backend API is online and running."}


@router.get("/settings", response_model=SettingsModel)
async def get_settings(settings: SettingsModel = Depends(get_current_user_settings)):
    """Retrieves the current settings for the authenticated user."""
    return settings


@router.post("/settings", response_model=SettingsModel)
async def update_settings(
    settings: SettingsModel,
    user_id: str = Depends(get_user_id_from_token)
):
    """Updates or creates settings for the authenticated user."""
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    
    update_data = {
        "user_id": user_id,
        "bot_name": settings.bot_name,
        "selected_persona": settings.selected_persona,
        "custom_prompt": settings.custom_prompt,
        "answer_styles": settings.selected_answer_styles,
        "meeting_domains": settings.meeting_domains,
        "updated_at": "now()", 
    }
    
    if settings.strategic_keywords is not None:
        update_data["strategic_keywords"] = settings.strategic_keywords
        
    if settings.executive_snapshot is not None:
        update_data["executive_snapshot"] = settings.executive_snapshot
        
    # New Meeting Focus / Detection Fields
    if settings.seller_company is not None:
        update_data["seller_company"] = settings.seller_company
        
    if settings.products_services is not None:
        update_data["products_services"] = settings.products_services
        
    if settings.product_domain is not None:
        update_data["product_domain"] = settings.product_domain
        
    if settings.client_company is not None:
        update_data["client_company"] = settings.client_company
        
    if settings.seller_name is not None:
        update_data["seller_name"] = settings.seller_name
        
    if settings.client_names is not None:
        update_data["client_names"] = settings.client_names
    
    if settings.sub_domains is not None:
        update_data["sub_domains"] = settings.sub_domains
        
    if settings.company_url is not None:
        update_data["company_url"] = settings.company_url

    supabase.table("user_configs").upsert(update_data, on_conflict="user_id").execute()
    
    _SETTINGS_CACHE.pop(user_id, None)

    return settings


@router.post("/companyDomains", response_model=CompanyDomainsResponse, summary="Analyze company market domains")
async def get_company_domains(
    request: CompanyDomainsRequest,
    user_id: str = Depends(get_user_id_from_token)
):
    """
    Analyzes a company based on its URL and returns the primary market domain
    and sub-domains using web search via OpenAI API.
    """
    company_url = request.company_url.strip()
    if not company_url:
        raise HTTPException(status_code=400, detail="Company URL cannot be empty.")

    client = await get_openai_async_client()
    
    try:
        completion = await client.chat.completions.create(
            model=OPENAI_CHAT_MODEL,
            messages=[
                {"role": "system", "content": COMPANY_DOMAINS_SYSTEM_PROMPT},
                {"role": "user", "content": f"Analyze the company at: {request.company_url}"}
            ],
        )

        response_content = completion.choices[0].message.content
        if not response_content:
            raise HTTPException(status_code=500, detail="AI returned empty content")

        response_data = parse_json_from_llm_response(response_content)
        
        return CompanyDomainsResponse(
            product_domain=response_data.get("product_domain", "Unknown"),
            sub_domains=response_data.get("sub_domains", "")
        )
        
    except APIConnectionError as e:
        logger.error("OpenAI API timeout in get_company_domains")
        raise HTTPException(status_code=504, detail="Request to AI model timed out")
    except openai.APIError as e:
        logger.error(f"OpenAI API error: {e}")
        raise HTTPException(status_code=502, detail=f"AI model service error: {e}")
    except Exception as e:
        logger.error(f"Failed to analyze company: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))