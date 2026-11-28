"""Public interface of the api module: the application factory."""

from app.api.app import create_app

__all__ = ["create_app"]
