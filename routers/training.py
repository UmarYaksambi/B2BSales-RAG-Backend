import json
import logging
import tempfile
from pathlib import Path
from typing import List
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Body, UploadFile, File

from core.config import get_g_vars, ALLOWED_EXTENSIONS
from core.dependencies import get_user_id_from_token, get_current_user_settings
from core.prompts import (
    ANALYZE_DOCUMENT_SYSTEM_PROMPT,
    GENERATE_QUESTIONS_SYSTEM_PROMPT_TEMPLATE,
    IDEAL_ANSWER_SYSTEM_PROMPT,
    COMPARE_ANSWERS_SYSTEM_PROMPT,
)
from models.schemas import (
    SettingsModel, DocumentAnalysis, AnalyzeDocumentRequest, GenerateQuestionsResponse,
    GenerateQuestionsRequest, IdealAnswerResponse, IdealAnswerRequest, CompareResponse,
    CompareAnswersRequest, GeneratedQuestion
)
from services.ai_helpers import call_groq_llm
from services.processing import extract_text_from_file

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/train", tags=["AI Training"])

# --- AI Training Endpoints ---
@router.post("/get-content-by-ids")
async def get_content_by_ids(
    source_ids: List[str] = Body(..., embed=True),
    user_id: str = Depends(get_user_id_from_token)
) -> dict:
    g_vars = get_g_vars()
    supabase = g_vars["supabase"]
    source_check_res = supabase.table("sources").select("id").in_("id", source_ids).eq("user_id", user_id).execute()
    if len(source_check_res.data) != len(source_ids):
        raise HTTPException(status_code=403, detail="One or more IDs are invalid or not owned by the user.")

    chunks_res = supabase.table("chunks").select("content").in_("source_id", source_ids).execute()
    full_content = "\n\n".join([chunk['content'] for chunk in chunks_res.data])
    return {"content": full_content}

@router.post("/extract-text")
async def extract_text_from_temporary_file(file: UploadFile = File(...), user_id: str = Depends(get_user_id_from_token)) -> dict:
    if Path(file.filename).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type.")
    try:
        with tempfile.NamedTemporaryFile(delete=True, suffix=Path(file.filename).name) as tmp:
            tmp.write(await file.read())
            tmp.seek(0)
            text_content = extract_text_from_file(Path(tmp.name))
        return {"content": text_content}
    except Exception as e:
        logger.error(f"Failed to extract text from temp file: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error processing file.")

@router.post("/analyze-document", response_model=DocumentAnalysis)
async def analyze_document(request: AnalyzeDocumentRequest, user_id: str = Depends(get_user_id_from_token)):
    prompt = f"Analyze this document:\n\n{request.content[:8000]}\n\nReturn only the JSON response."
    try:
        response = await call_groq_llm(prompt, ANALYZE_DOCUMENT_SYSTEM_PROMPT, is_json=True)
        return DocumentAnalysis(**json.loads(response))
    except (ValueError, json.JSONDecodeError) as e:
        raise HTTPException(status_code=500, detail=f"Error processing AI analysis: {e}")

@router.post("/generate-questions", response_model=GenerateQuestionsResponse)
async def generate_questions(request: GenerateQuestionsRequest, user_id: str = Depends(get_user_id_from_token)):
    if not request.content.strip():
        raise HTTPException(status_code=400, detail="Content cannot be empty.")
    
    system_prompt = GENERATE_QUESTIONS_SYSTEM_PROMPT_TEMPLATE.format(
        persona=request.persona.value,
        doc_refs=json.dumps(request.document_references)
    )
    prompt = f"Generate {request.max_questions} questions based on this content:\n\n{request.content}\n\nReturn only the JSON response."
    
    try:
        response = await call_groq_llm(prompt, system_prompt, max_tokens=4000, is_json=True)
        questions_data = json.loads(response)
        questions = [GeneratedQuestion(**q) for q in questions_data.get("questions", []) if isinstance(q, dict)]
        for q in questions:
            q.question_id = f"q_{uuid4().hex[:8]}"

        return GenerateQuestionsResponse(
            questions=questions, status="success",
            document_count=len(request.document_references),
            persona=request.persona.value, total_available=len(questions)
        )
    except (ValueError, json.JSONDecodeError) as e:
        raise HTTPException(status_code=500, detail=f"Error generating questions: {e}")

@router.post("/ideal-answer", response_model=IdealAnswerResponse)
async def get_ideal_answer(request: IdealAnswerRequest, user_id: str = Depends(get_user_id_from_token)):
    prompt = f"CONTEXT:\n{request.content}\n\nQUESTION:\n{request.question}\n\nProvide a direct and concise answer."
    answer = await call_groq_llm(prompt, IDEAL_ANSWER_SYSTEM_PROMPT, max_tokens=500)
    return IdealAnswerResponse(answer=answer.strip())

@router.post("/compare-answers", response_model=CompareResponse)
async def compare_answers(request: CompareAnswersRequest, user_id: str = Depends(get_user_id_from_token)):
    prompt = f'''Please act as a lenient sales coach and evaluate the user's answer against the ideal answer.

    Original Question: "{request.original_question}"
    IDEAL ANSWER (Core Concept): {request.ideal_answer}
    USER'S ANSWER (Evaluate this): {request.user_answer}

    Return only the JSON response.
    '''
    try:
        response = await call_groq_llm(prompt, COMPARE_ANSWERS_SYSTEM_PROMPT, max_tokens=1500, is_json=True)
        analysis_data = json.loads(response)
        analysis_data["response_time"] = request.response_time
        return CompareResponse(**analysis_data)
    except (ValueError, json.JSONDecodeError) as e:
        raise HTTPException(status_code=500, detail=f"Error during answer comparison: {e}")