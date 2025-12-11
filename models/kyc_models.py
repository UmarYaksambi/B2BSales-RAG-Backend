from pydantic import BaseModel
from typing import Optional, List


class ProfileRequest(BaseModel):
    buyer_name: str
    buyer_company: str
    buyer_job_profile: Optional[str] = None
    seller_name: Optional[str] = None
    seller_company: Optional[str] = None
    target_products: Optional[str] = None
    prompt_type: str  # "anthropic" or "openai" - model selection


class JobResponse(BaseModel):
    job_id: str
    status: str


class JobStatusResponse(BaseModel):
    job_id: str
    status: str  # "running", "completed", "error"
    progress: dict
    sections: dict
    errors: List[str]


class SummarizeResponse(BaseModel):
    job_id: str
    status: str
    sections: dict
