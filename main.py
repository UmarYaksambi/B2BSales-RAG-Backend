import asyncio
import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from services.ai_helpers import cleanup_clients

from core.config import (
    init_jwt_authentication,
    init_supabase_client,
    init_tesseract,
    init_embedding_model,
    close_clients
)

# ✅ Single clean import — no help_bot, no duplicates
from routers import settings, documents, search, training, meeting_goals, kyc_router, tutorials

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    stream=sys.stdout
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("API Lifespan: Startup sequence initiated.")
    try:
        init_jwt_authentication()
        init_supabase_client()
        init_tesseract()
        await init_embedding_model()

        logger.info("API Lifespan: All clients initialized. Connection pools ready.")

        yield

    except Exception as e:
        logger.critical(f"API Lifespan: FATAL STARTUP ERROR: {e}", exc_info=True)
        raise
    finally:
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
app.include_router(kyc_router.router)
app.include_router(tutorials.router)