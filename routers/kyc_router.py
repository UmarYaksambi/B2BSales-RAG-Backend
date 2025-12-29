from fastapi import APIRouter, HTTPException, BackgroundTasks, Request
import uuid
import asyncio
from typing import Dict
from datetime import datetime

from models.kyc_models import ProfileRequest, JobResponse, JobStatusResponse, SummarizeResponse, ProfileRequestV2, JobStatusResponseV2
from services.kyc_services import process_profile_job, summarize_content, process_profile_v2
from core.kyc_database import get_user_id_from_token, get_user_profiles, get_profile_by_job_id

# Initialize APIRouter
router = APIRouter(
    prefix="/api/profiles",
    tags=["profiles"]
)

# In-memory job storage (use Redis/DB for production)
jobs: Dict[str, dict] = {}


# ============= API Endpoints =============
@router.post("/start", response_model=JobResponse)
async def start_profile_generation(request: ProfileRequest, background_tasks: BackgroundTasks):
    """Start a new profile generation job"""
    job_id = str(uuid.uuid4())

    # Initialize job
    jobs[job_id] = {
        "job_id": job_id,
        "status": "running",
        "model_type": request.prompt_type,  # Store model type for summarization
        "created_at": datetime.utcnow().isoformat(),
        "progress": {
            "buyer_tavily_search": "pending",
            "buyer_posts_scraping": "pending",
            "seller_tavily_search": "pending",
            "seller_posts_scraping": "pending",
            "buyer_company_queries": "pending",
            "seller_company_queries": "pending",
            "company_mapping_generation": "pending",
            "company_mapping_manus_generation": "pending",
            "strategy_generation": "pending",
            "internal_analysis_generation": "pending",
        },
        "sections": {
            "buyer_profile": {"status": "pending", "content": "", "name": request.buyer_name},
            "seller_profile": {"status": "pending", "content": "", "name": request.seller_name or "N/A"},
            "company_mapping": {"status": "pending", "content": "", "buyer_company": request.buyer_company, "seller_company": request.seller_company or "N/A"},
            "company_mapping_manus": {"status": "pending", "content": "", "buyer_company": request.buyer_company, "seller_company": request.seller_company or "N/A"},
            "strategy": {"status": "pending", "content": ""},
            "internal_analysis": {"status": "pending", "content": "", "name": request.buyer_name},
        },
        "data": {},
        "errors": [],
        "is_summarized": False  # Track if content has been summarized
    }

    # Start background processing
    background_tasks.add_task(process_profile_job, job_id, request, jobs)

    return JobResponse(job_id=job_id, status="running")


@router.get("/status/{job_id}", response_model=JobStatusResponse)
async def get_job_status(job_id: str):
    """Get the status of a profile generation job"""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]

    return JobStatusResponse(
        job_id=job_id,
        status=job["status"],
        progress=job["progress"],
        sections=job["sections"],
        errors=job["errors"]
    )


@router.post("/summarize/{job_id}", response_model=SummarizeResponse)
async def summarize_job(job_id: str):
    """Summarize all completed sections for a job"""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    job = jobs[job_id]

    if job["status"] != "completed":
        raise HTTPException(status_code=400, detail="Job is not completed yet")

    if job.get("is_summarized", False):
        raise HTTPException(status_code=400, detail="Job has already been summarized")

    model_type = job.get("model_type", "anthropic")
    sections_to_summarize = ["buyer_profile", "seller_profile", "company_mapping", "company_mapping_manus", "strategy"]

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

    # V2 sections to summarize (LinkedIn insights now integrated in persona)
    sections_to_summarize = [
        "buyer_persona",
        "seller_persona",
        "seller_knowledge_base",
        "company_mapping",
        "company_mapping_manus",
        "competitor_analysis",
        "customer_challenges",
        "objection_handling",
        "seller_help_company_level",
        "seller_help_solution_level",
        "seller_use_cases",
        "strategy"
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