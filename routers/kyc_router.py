from fastapi import APIRouter, HTTPException, BackgroundTasks, Request
import uuid
import asyncio
from typing import Dict
from datetime import datetime

from models.kyc_models import ProfileRequest, JobResponse, JobStatusResponse, SummarizeResponse, ProfileRequestV2, JobStatusResponseV2
from services.kyc_services import summarize_content, process_profile_v2
from core.kyc_database import get_user_id_from_token, get_user_profiles, get_profile_by_job_id, upsert_user_config, check_and_increment_kyc_count

# Initialize APIRouter
router = APIRouter(
    prefix="/api/profiles",
    tags=["profiles"]
)

# In-memory job storage (use Redis/DB for production)
jobs: Dict[str, dict] = {}



# ============= V2 API ENDPOINTS =============

@router.post("/v2/start", response_model=JobResponse)
async def start_profile_generation_v2(
    profile_request: ProfileRequestV2,
    background_tasks: BackgroundTasks,
    request: Request  # Add this parameter
):
    """Start a new V2 profile generation job with enhanced sections"""
    job_id = str(uuid.uuid4())

    # Extract user_id from JWT token (ADD THIS)
    user_id = await get_user_id_from_token(request)

    # Check kyc_count before proceeding
    if not await check_and_increment_kyc_count(user_id):
        raise HTTPException(
            status_code=429, 
            detail="KYC profile generation limit reached. Please upgrade your tier to continue generating profiles."
        )

    # Upsert user_configs table with seller and buyer information
    try:
        await upsert_user_config(
            user_id=user_id,
            seller_name=profile_request.seller_name,
            seller_company=profile_request.seller_company,
            seller_website=profile_request.seller_website,
            buyer_name=profile_request.buyer_name,
            buyer_company=profile_request.buyer_company
        )
    except Exception as e:
        # Log the error but don't fail the request
        print(f"Warning: Failed to upsert user_configs: {str(e)}")

    # Initialize V2 job
    jobs[job_id] = {
        "job_id": job_id,
        "status": "running",
        "model_type": profile_request.prompt_type,  # Changed from request to profile_request
        "created_at": datetime.utcnow().isoformat(),
        "progress": {},
        "sections": {},
        "data": {},
        "errors": [],
        "is_summarized": False,
        "api_version": "v2",
        "user_id": user_id  # ADD THIS LINE
    }

    # Start background processing
    background_tasks.add_task(process_profile_v2, job_id, profile_request, jobs)

    return JobResponse(job_id=job_id, status="running")

@router.get("/v2/status/{job_id}", response_model=JobStatusResponseV2)
async def get_job_status_v2(job_id: str):
    """Get the status of a V2 profile generation job"""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]

    # Verify this is a V2 job
    if job.get("api_version") != "v2":
        raise HTTPException(status_code=400, detail="This endpoint is for V2 jobs only. Use /status/{job_id} for V1 jobs.")

    return JobStatusResponseV2(
        job_id=job_id,
        status=job["status"],
        progress=job["progress"],
        sections=job["sections"],
        errors=job["errors"]
    )


@router.post("/v2/summarize/{job_id}", response_model=SummarizeResponse)
async def summarize_job_v2(job_id: str):
    """Summarize all completed sections for a V2 job"""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]

    # Verify this is a V2 job
    if job.get("api_version") != "v2":
        raise HTTPException(status_code=400, detail="This endpoint is for V2 jobs only. Use /summarize/{job_id} for V1 jobs.")

    if job["status"] != "completed":
        raise HTTPException(status_code=400, detail="Job is not completed yet")

    if job.get("is_summarized", False):
        raise HTTPException(status_code=400, detail="Job has already been summarized")

    model_type = job.get("model_type", "anthropic")

    # V2 sections to summarize (NEW UNIFIED STRUCTURE)
    # Note: buyer_snapshot is already 100 words, so no need to summarize
    # Keywords are already concise, so no need to summarize
    sections_to_summarize = [
        "comprehensive_report"  # Only summarize the comprehensive report
    ]

    try:
        # Summarize each completed section in parallel
        tasks = []
        section_names = []

        for section_key in sections_to_summarize:
            section = job["sections"].get(section_key, {})
            if section.get("status") == "completed" and section.get("content"):
                section_display_name = section_key.replace("_", " ").title()
                tasks.append(summarize_content(section["content"], section_display_name, model_type))
                section_names.append(section_key)

        if tasks:
            summaries = await asyncio.gather(*tasks, return_exceptions=True)

            # Update sections with summaries
            for i, section_key in enumerate(section_names):
                if isinstance(summaries[i], Exception):
                    job["errors"].append(f"Failed to summarize {section_key}: {str(summaries[i])}")
                else:
                    job["sections"][section_key]["content"] = summaries[i]

        job["is_summarized"] = True

        return SummarizeResponse(
            job_id=job_id,
            status="summarized",
            sections=job["sections"]
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Summarization failed: {str(e)}")


# ============= V2 PROFILE HISTORY ENDPOINTS =============

@router.get("/v2/history")
async def get_profile_history(
    request: Request,
    limit: int = 10,
    offset: int = 0
):
    """
    Get user's profile history from Supabase.

    Query Parameters:
    - limit: Maximum number of records to return (default: 10)
    - offset: Number of records to skip for pagination (default: 0)
    """
    user_id = await get_user_id_from_token(request)

    try:
        profiles = await get_user_profiles(user_id, limit, offset)
        return {
            "user_id": user_id,
            "profiles": profiles,
            "count": len(profiles),
            "limit": limit,
            "offset": offset
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to retrieve profiles: {str(e)}")


@router.get("/v2/history/{job_id}")
async def get_profile_by_job(
    job_id: str,
    request: Request
):
    """
    Get a specific saved profile by job_id.

    The user can only retrieve their own profiles (enforced by RLS).
    """
    user_id = await get_user_id_from_token(request)

    try:
        profile = await get_profile_by_job_id(user_id, job_id)
        if not profile:
            raise HTTPException(status_code=404, detail="Profile not found or you don't have permission to access it")
        return profile
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to retrieve profile: {str(e)}")