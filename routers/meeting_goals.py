from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
# New import for handling potential PostgREST errors
from postgrest import APIError

from core.config import get_g_vars
from core.dependencies import get_user_id_from_token
from models.schemas import MeetingGoal, MeetingGoalCreate, MeetingGoalUpdate

router = APIRouter(tags=["Meeting Goals"])

@router.get("/meetingGoals", response_model=List[MeetingGoal])
async def get_all_meeting_goals(user_id: str = Depends(get_user_id_from_token)):
    """Retrieves all meeting goals for the authenticated user."""
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    
    response = supabase.table("meeting_goals").select("*").eq("user_id", user_id).order("created_at").execute()
    return response.data

@router.post("/meetingGoals", response_model=MeetingGoal, status_code=status.HTTP_201_CREATED)
async def add_meeting_goal(
    goal: MeetingGoalCreate,
    user_id: str = Depends(get_user_id_from_token)
):
    """Adds a new meeting goal for the authenticated user."""
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    
    goal_data = goal.model_dump()
    goal_data["user_id"] = user_id
    
    try:
        response = supabase.table("meeting_goals").insert(goal_data).execute()
        
        if not response.data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, 
                detail="Failed to create meeting goal. The database returned no data."
            )
            
        return response.data[0]

    except APIError as e:
        # This will catch specific Supabase/PostgREST errors and return a helpful message
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database error: {e.message}"
        )
    except Exception as e:
        # Catch any other unexpected errors
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"An unexpected error occurred: {str(e)}"
        )

@router.put("/meetingGoals/{goal_id}", response_model=MeetingGoal)
async def update_meeting_goal(
    goal_id: UUID,
    goal_update: MeetingGoalUpdate,
    user_id: str = Depends(get_user_id_from_token)
):
    # ... (rest of the file remains the same) ...
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    
    update_data = goal_update.model_dump(exclude_unset=True)
    update_data["updated_at"] = "now()"

    response = (
        supabase.table("meeting_goals")
        .update(update_data)
        .eq("id", str(goal_id))
        .eq("user_id", user_id)
        .execute()
    )

    if not response.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meeting goal not found or user does not have permission.")
        
    return response.data[0]


@router.delete("/meetingGoals/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_meeting_goal(
    goal_id: UUID,
    user_id: str = Depends(get_user_id_from_token)
):
    # ... (rest of the file remains the same) ...
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]

    response = (
        supabase.table("meeting_goals")
        .delete()
        .eq("id", str(goal_id))
        .eq("user_id", user_id)
        .execute()
    )

    if not response.data:
         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meeting goal not found or user does not have permission.")

    return None