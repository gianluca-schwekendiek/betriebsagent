"""Objects shared by all requests, created in the lifespan."""

from dataclasses import dataclass

from app.auth.interface import AuthService
from app.core.db import Database
from app.core.settings import Settings


@dataclass(frozen=True, slots=True)
class AppState:
    settings: Settings
    db: Database
    auth: AuthService
