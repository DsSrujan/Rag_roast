"""FastAPI entrypoint for the RepoRoast backend."""

from __future__ import annotations

from contextlib import asynccontextmanager
import traceback
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.db import check_db_health, init_db
from app.routers.chat import router as chat_router
from app.routers.repos import router as repos_router
from app.routers.roast import router as roast_router
from app.routers.rooms import router as rooms_router
from app.routers.rooms import ws_router as rooms_ws_router
from app.vector_store import get_embedding_backend


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize local directories and SQLite database on application startup."""
    init_db()
    yield


app = FastAPI(
    title="RepoRoast API",
    version="0.1.0",
    description="Plain-Python RAG + agentic Git analytics platform.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_origins,
    allow_origin_regex=settings.frontend_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(repos_router)
app.include_router(chat_router)
app.include_router(roast_router)
app.include_router(rooms_router)
app.include_router(rooms_ws_router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    """Ensure unexpected backend errors stay inside CORSMiddleware with a clear JSON message."""
    traceback.print_exc()
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal server error: {exc}"},
    )


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    """Return service and database readiness."""
    db_status = check_db_health()
    return {
        "status": "ok",
        "database": db_status,
        "embeddings": get_embedding_backend(),
        "groq_configured": bool(settings.groq_api_key),
    }
