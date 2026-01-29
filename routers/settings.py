# routers/settings.py

from fastapi import APIRouter, Depends

from core.config import get_g_vars
from core.dependencies import get_user_id_from_token, get_current_user_settings
from models.schemas import SettingsModel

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