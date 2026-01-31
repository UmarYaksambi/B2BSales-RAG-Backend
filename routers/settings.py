# routers/settings.py

import asyncio
import json
import logging

import openai
from fastapi import APIRouter, Depends, HTTPException

from core.config import get_g_vars, OPENAI_CHAT_MODEL
from core.dependencies import get_user_id_from_token, get_current_user_settings
from core.prompts import COMPANY_DOMAINS_SYSTEM_PROMPT
from models.schemas import SettingsModel, CompanyDomainsRequest, CompanyDomainsResponse
from services.ai_helpers import get_openai_client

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
    
    supabase.table("user_configs").upsert(update_data, on_conflict="user_id").execute()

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

    client = get_openai_client()
    try:
        user_prompt = f"Analyze the company at this URL: {company_url}"

        completion = await asyncio.to_thread(
            client.chat.completions.create,
            model=OPENAI_CHAT_MODEL,
            messages=[
                {"role": "system", "content": COMPANY_DOMAINS_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ],
            response_format={"type": "json_object"}
        )

        response_content = completion.choices[0].message.content
        if not response_content:
            raise HTTPException(status_code=500, detail="AI model returned an empty response.")

        response_data = json.loads(response_content)
        primary_domain = response_data.get("primary_domain", "Unknown")
        sub_domains = response_data.get("sub_domains", "")

        return CompanyDomainsResponse(
            primary_domain=primary_domain,
            sub_domains=sub_domains
        )

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse JSON response from AI model: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to parse AI model response.")
    except openai.APIError as e:
        logger.error(f"OpenAI API call failed: {e}", exc_info=True)
        raise HTTPException(status_code=502, detail=f"Failed to get a response from the AI model: {e}")
    except Exception as e:
        logger.error(f"An unexpected error occurred in get_company_domains: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal server error occurred.")