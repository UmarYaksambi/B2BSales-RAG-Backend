"""
Database helper functions for KYC profile Supabase operations.
"""
import logging
import asyncio
import time
from typing import Optional, Dict, Any
from fastapi import Request, HTTPException
from datetime import datetime
import httpx
from jose import jwt

from core.config import (
    get_g_vars,
    APP_ENV,
    DEFAULT_TEST_USER_ID,
    SUPABASE_URL,
    SUPABASE_SERVICE_ROLE_KEY,
)

logger = logging.getLogger(__name__)

_MFA_ENROLLMENT_CACHE = {}
_MFA_ENROLLMENT_CACHE_TTL = 300


async def _user_has_verified_totp(user_id: str) -> bool:
    now = time.time()
    cached = _MFA_ENROLLMENT_CACHE.get(user_id)
    if cached and now - cached["ts"] < _MFA_ENROLLMENT_CACHE_TTL:
        return cached["has_totp"]

    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        return False

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(
                f"{SUPABASE_URL}/auth/v1/admin/users/{user_id}",
                headers={
                    "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
                    "apikey": SUPABASE_SERVICE_ROLE_KEY,
                },
            )
            response.raise_for_status()

        user_payload = response.json() or {}
        factors = user_payload.get("factors", [])
        has_totp = any(
            (factor.get("factor_type") == "totp" or factor.get("type") == "totp")
            and factor.get("status") == "verified"
            for factor in factors
        )
        _MFA_ENROLLMENT_CACHE[user_id] = {"has_totp": has_totp, "ts": now}
        return has_totp
    except Exception as e:
        logger.warning(f"Could not determine MFA enrollment for user {user_id}: {e}")
        return False


async def get_user_id_from_token(request: Request) -> str:
    """
    Validates the bearer token and returns the user ID.
    Raises 401 Unauthorized in production if the token is invalid or missing.
    """
    auth_header = request.headers.get("Authorization")
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    if not auth_header:
        if APP_ENV == "development":
            logger.warning("No Authorization header. Using default test user.")
            return DEFAULT_TEST_USER_ID
        raise HTTPException(status_code=401, detail="Authorization header is required.")

    try:
        scheme, token = auth_header.split()
        if scheme.lower() != "bearer":
            raise HTTPException(status_code=401, detail="Invalid authentication scheme.")

        user_response = await asyncio.to_thread(supabase.auth.get_user, token)
        if not user_response.user:
            raise HTTPException(status_code=401, detail="Invalid or expired token.")

        claims = jwt.get_unverified_claims(token)
        aal = claims.get("aal", "aal1")

        if aal != "aal2":
            has_verified_totp = await _user_has_verified_totp(user_response.user.id)
            if has_verified_totp:
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "MFA_REQUIRED",
                        "message": "MFA verification required for this session.",
                    },
                )

        return user_response.user.id
    except Exception as e:
        logger.error(f"Authentication failed: {e}", exc_info=True)
        if APP_ENV == "development":
            logger.warning("Authentication failed. Falling back to default test user.")
            return DEFAULT_TEST_USER_ID
        raise HTTPException(status_code=401, detail="Could not validate credentials.")


async def save_profile_to_db(
    user_id: str,
    job_id: str,
    sections: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Save the completed V2 profile sections to Supabase.

    Args:
        user_id: The authenticated user's ID
        job_id: The job ID from the profile generation
        sections: Dictionary containing all completed sections

    Returns:
        Dict with the saved record including id and timestamps

    Raises:
        Exception if save fails
    """
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    if not supabase:
        raise Exception("Supabase client not initialized")

    try:
        # Filter to only include completed sections with content
        completed_sections = {}
        for section_key, section_data in sections.items():
            if isinstance(section_data, dict):
                status = section_data.get("status")
                content = section_data.get("content")
                if status == "completed" and content:
                    completed_sections[section_key] = {
                        "status": status,
                        "content": content,
                        # Include any other metadata from the section
                        **{k: v for k, v in section_data.items()
                           if k not in ["status", "content"]}
                    }

        # Prepare the data to insert
        record = {
            "user_id": user_id,
            "job_id": job_id,
            "job_data": completed_sections,
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat()
        }

        # Insert into Supabase
        logger.info(f"Saving profile to database for job_id: {job_id}, user_id: {user_id}")

        response = await asyncio.to_thread(
            lambda: supabase.table("profiles_history").insert(record).execute()
        )

        if response.data:
            logger.info(f"Successfully saved profile. Record ID: {response.data[0].get('id')}")
            return response.data[0]
        else:
            raise Exception("No data returned from insert operation")

    except Exception as e:
        logger.error(f"Failed to save profile to database: {e}", exc_info=True)
        raise Exception(f"Database save failed: {str(e)}")


async def get_user_profiles(
    user_id: str,
    limit: int = 10,
    offset: int = 0
) -> list:
    """
    Retrieve user's profile history from Supabase.

    Args:
        user_id: The authenticated user's ID
        limit: Maximum number of records to return
        offset: Number of records to skip (for pagination)

    Returns:
        List of profile records
    """
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    if not supabase:
        raise Exception("Supabase client not initialized")

    try:
        logger.info(f"Fetching profiles for user_id: {user_id}, limit: {limit}, offset: {offset}")

        response = await asyncio.to_thread(
            lambda: supabase.table("profiles_history")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .limit(limit)
            .offset(offset)
            .execute()
        )

        return response.data

    except Exception as e:
        logger.error(f"Failed to fetch profiles from database: {e}", exc_info=True)
        raise Exception(f"Database fetch failed: {str(e)}")


async def get_profile_by_job_id(
    user_id: str,
    job_id: str
) -> Optional[Dict[str, Any]]:
    """
    Retrieve a specific profile by job_id for a user.

    Args:
        user_id: The authenticated user's ID
        job_id: The job ID to lookup

    Returns:
        Profile record or None if not found
    """
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    if not supabase:
        raise Exception("Supabase client not initialized")

    try:
        logger.info(f"Fetching profile for user_id: {user_id}, job_id: {job_id}")

        response = await asyncio.to_thread(
            lambda: supabase.table("profiles_history")
            .select("*")
            .eq("user_id", user_id)
            .eq("job_id", job_id)
            .limit(1)
            .execute()
        )

        if response.data:
            return response.data[0]
        return None

    except Exception as e:
        logger.error(f"Failed to fetch profile from database: {e}", exc_info=True)
        raise Exception(f"Database fetch failed: {str(e)}")


async def upsert_user_config(
    user_id: str,
    seller_name: str,
    seller_company: str,
    seller_website: Optional[str],
    buyer_name: str,
    buyer_company: str
) -> Dict[str, Any]:
    """
    Upsert user configuration to Supabase user_configs table.
    Inserts if user_id doesn't exist, updates if it does.

    Args:
        user_id: The authenticated user's ID
        seller_name: Seller's name
        seller_company: Seller's company
        seller_website: Seller's website URL
        buyer_name: Buyer's name (saved to client_names)
        buyer_company: Buyer's company (saved to client_company)

    Returns:
        Dict with the upserted record

    Raises:
        Exception if upsert fails
    """
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    if not supabase:
        raise Exception("Supabase client not initialized")

    try:
        # Prepare the data to upsert
        record = {
            "user_id": user_id,
            "seller_name": seller_name,
            "seller_company": seller_company,
            "company_url": seller_website,
            "client_names": buyer_name,
            "client_company": buyer_company,
            "updated_at": datetime.utcnow().isoformat()
        }

        logger.info(f"Upserting user_configs for user_id: {user_id}")

        # Use upsert to insert or update
        response = await asyncio.to_thread(
            lambda: supabase.table("user_configs")
            .upsert(record, on_conflict="user_id")
            .execute()
        )

        if response.data:
            logger.info(f"Successfully upserted user_configs. Record: {response.data[0].get('user_id')}")
            return response.data[0]
        else:
            raise Exception("No data returned from upsert operation")

    except Exception as e:
        logger.error(f"Failed to upsert user_configs: {e}", exc_info=True)
        raise Exception(f"User configs upsert failed: {str(e)}")
