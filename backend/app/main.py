"""Entry point for uvicorn: `uvicorn app.main:app`."""

from app.api.interface import create_app

app = create_app()
