"""Runnable FastAPI entrypoint: uvicorn backend.api.main:app --reload."""

from .app import create_app

app = create_app()
