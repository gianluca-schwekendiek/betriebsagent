"""Settings of the mock service (environment prefix MOCKS_); secrets are read from files."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class MockSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MOCKS_", extra="ignore", frozen=True)

    secrets_dir: Path = Path("/run/secrets")
    seed_dir: Path = Path("/srv/data/seed")
    db_host: str = "postgres"
    db_port: int = 5432
    db_name: str = "mocks"
    db_user: str = "mocks"

    def read_secret(self, name: str) -> str:
        value = (self.secrets_dir / name).read_text(encoding="utf-8").strip()
        if not value:
            msg = f"secret is empty: {name}"
            raise RuntimeError(msg)
        return value

    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.db_user,
            password=self.read_secret("mocks_db_password"),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )
