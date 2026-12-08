"""FastAPI entry point for the DevMate backend."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.routes import router as api_router
from backend.config import get_settings
from backend.storage.database import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    init_db(settings.devmate_db_path)
    yield


def create_app() -> FastAPI:
    """Create and configure the DevMate FastAPI application."""
    app = FastAPI(
        title="DevMate Backend",
        version="0.1.0",
        description="Unified backend, agent runtime, and tool execution engine for DevMate.",
        lifespan=lifespan,
    )

    # Allow local Electron renderer and Vite dev server
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "app://.",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix="/api")
    return app


app = create_app()
