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


# ============= V2 Models =============

class ProfileRequestV2(BaseModel):
    """V2 API - Enhanced input schema with additional optional fields"""
    # Seller fields
    seller_name: str
    seller_company: str
    seller_linkedin_url: Optional[str] = None
    seller_website: Optional[str] = None
    seller_job_profile: Optional[str] = None
    seller_target_solution: Optional[str] = None  # target solution/product/capabilities
    seller_brochure: Optional[str] = None  # brochure/information about solution/product/value proposition

    # Buyer fields
    buyer_name: str
    buyer_company: str
    buyer_linkedin_url: Optional[str] = None
    buyer_website: Optional[str] = None
    buyer_industry: Optional[str] = None
    buyer_job_profile: Optional[str] = None  # profile/responsibility
    buyer_interest: Optional[str] = None

    # Model selection
    prompt_type: str  # "anthropic" or "openai"


class JobStatusResponseV2(BaseModel):
    """V2 API - Unified comprehensive report structure"""
    job_id: str
    status: str  # "running", "completed", "error"
    progress: dict
    sections: dict  # Contains 3 sections: buyer_snapshot, comprehensive_report, keywords
    errors: List[str]
