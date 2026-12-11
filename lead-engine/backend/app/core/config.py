from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """All settings come from environment variables prefixed LE_ (or backend/.env)."""

    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_prefix="LE_", extra="ignore")

    app_name: str = "LEAD ENGINE"
    env: str = "dev"  # dev | prod | test
    data_dir: Path = BACKEND_DIR / "data"
    database_url: str | None = None

    # Secrets: generate with `python -m app.cli init-env`.
    secret_key: str  # signs JWTs
    encryption_key: str  # Fernet key that encrypts stored API keys

    access_token_minutes: int = 15
    refresh_token_days: int = 14
    mfa_token_minutes: int = 5
    reset_token_hours: int = 24
    cookie_secure: bool = False

    public_base_url: str = "http://localhost:5173"  # used to build reset links
    cors_origins: list[str] = ["http://localhost:5173"]
    default_org_slug: str = "eduvas"
    registration_open: bool = True

    enforce_admin_2fa: bool = True
    login_max_failures: int = 5
    login_lock_minutes: int = 15

    # Agents: the scheduler starts with the app. Off in tests and for one-off commands.
    scheduler: bool = True
    scheduler_tick_seconds: int = 30

    @field_validator("secret_key", "encryption_key")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v or len(v) < 32:
            raise ValueError("must be set (run: python -m app.cli init-env)")
        return v

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{(self.data_dir / 'lead_engine.db').as_posix()}"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def is_dev(self) -> bool:
        return self.env == "dev"


@lru_cache
def get_settings() -> Settings:
    return Settings()
