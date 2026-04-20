"""
Database helper functions for KYC profile Supabase operations.
"""
import logging
import asyncio
from typing import Optional, Dict, Any
from fastapi import Request, HTTPException
from datetime import datetime

from core.config import get_g_vars, APP_ENV, DEFAULT_TEST_USER_ID

logger = logging.getLogger(__name__)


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
            "kyc_count": 0,  # Initialize kyc_count for new users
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


async def check_and_increment_kyc_count(user_id: str) -> bool:
    """
    Check if kyc_count < 3, and if so, increment it.
    
    Args:
        user_id: The authenticated user's ID
    
    Returns:
        True if count is < 3 and increment succeeded, False otherwise
        
    Raises:
        Exception if database operation fails
    """
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    if not supabase:
        raise Exception("Supabase client not initialized")

    try:
        # Get current count
        response = await asyncio.to_thread(
            lambda: supabase.table("user_configs")
            .select("kyc_count")
            .eq("user_id", user_id)
            .execute()
        )

        current_count = 0
        if response.data:
            current_count = response.data[0].get("kyc_count", 0) or 0

        # Check if count < 3
        if current_count >= 3:
            logger.warning(f"User {user_id} has reached kyc_count limit: {current_count}")
            return False

        # Increment and update (use upsert in case user_configs doesn't exist yet)
        new_count = current_count + 1
        await asyncio.to_thread(
            lambda: supabase.table("user_configs")
            .upsert({"user_id": user_id, "kyc_count": new_count, "updated_at": datetime.utcnow().isoformat()}, on_conflict="user_id")
            .execute()
        )

        logger.info(f"Incremented kyc_count for user {user_id}: {current_count} -> {new_count}")
        return True

    except Exception as e:
        logger.error(f"Failed to check/increment kyc_count: {e}", exc_info=True)
        raise Exception(f"KYC count check failed: {str(e)}")
