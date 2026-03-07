# main.py

import asyncio
import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from services.ai_helpers import cleanup_clients

from core.config import (
    init_jwt_authentication,
    init_gcs_client,
    init_supabase_client,
    init_embedding_model,
    init_tesseract,
    close_clients
)

from routers import settings, documents, search, training, meeting_goals, help_bot, kyc_router

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    stream=sys.stdout
)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager for startup and shutdown operations.
    """
    logger.info("API Lifespan: Startup sequence initiated.")
    try:
        # Initialize synchronous clients
        init_jwt_authentication()
        init_supabase_client()
        init_gcs_client()
        init_tesseract()
        
        # Initialize embedding model (async)
        await init_embedding_model()
        
        logger.info("API Lifespan: All clients initialized. Connection pools ready.")
        
        yield  # Application runs here
        
    except Exception as e:
        logger.critical(f"API Lifespan: FATAL STARTUP ERROR: {e}", exc_info=True)
        raise
    finally:
        # Shutdown sequence
        logger.info("API Lifespan: Initiating shutdown.")
        
        await cleanup_clients()
        
        close_clients()
        
        logger.info("API Lifespan: Shutdown complete.")

app = FastAPI(
    title="Vector Store API with Supabase",
    version="3.1.0",
    description="Refactored API with a modular structure and dedicated settings router.",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Sources, X-Context-Hash, X-Cognitive-Key"],
)

# --- API Routers ---
app.include_router(settings.router)  
app.include_router(documents.router)
app.include_router(search.router)
app.include_router(training.router)
app.include_router(meeting_goals.router)
app.include_router(help_bot.router)
app.include_router(kyc_router.router)