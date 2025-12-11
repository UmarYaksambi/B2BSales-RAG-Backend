from fastapi import APIRouter, HTTPException, BackgroundTasks
import uuid
import asyncio
from typing import Dict
from datetime import datetime

from models.kyc_models import ProfileRequest, JobResponse, JobStatusResponse, SummarizeResponse
from services.kyc_services import process_profile_job, summarize_content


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
