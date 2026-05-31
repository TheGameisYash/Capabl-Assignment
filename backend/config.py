"""
Centralized runtime configuration.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(slots=True)
class Settings:
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")

    GOOGLE_CREDENTIALS_JSON: str = os.getenv("GOOGLE_CREDENTIALS_JSON", "")
    GOOGLE_CREDENTIALS_PATH: str = os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json")
    TOKEN_PATH: str = os.getenv("TOKEN_PATH", "token.json")
    EMAIL_FETCH_COUNT: int = int(os.getenv("EMAIL_FETCH_COUNT", "50"))

    CACHE_TTL: int = int(os.getenv("CACHE_TTL", "900"))
    PREFETCH_ENABLED: bool = _as_bool(os.getenv("PREFETCH_ENABLED"), True)

    BACKEND_URL: str = os.getenv("BACKEND_URL", "http://localhost:8000")
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:5173")

    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")

    GMAIL_MAX_WORKERS: int = int(os.getenv("GMAIL_MAX_WORKERS", "8"))
    AI_TIMEOUT_SECONDS: int = int(os.getenv("AI_TIMEOUT_SECONDS", "45"))

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"

    @property
    def redirect_uri(self) -> str:
        return f"{self.BACKEND_URL.rstrip('/')}/api/auth/callback"

    def validate(self) -> None:
        errors: list[str] = []

        if not self.GROQ_API_KEY:
            errors.append("GROQ_API_KEY is not set")

        # In production, we might pass credentials via JSON string directly
        if self.GOOGLE_CREDENTIALS_JSON:
            try:
                import json
                # Write the JSON string to the credentials file so Flow can use it
                creds_data = json.loads(self.GOOGLE_CREDENTIALS_JSON)
                with open(self.GOOGLE_CREDENTIALS_PATH, "w") as f:
                    json.dump(creds_data, f)
            except Exception as e:
                errors.append(f"Invalid GOOGLE_CREDENTIALS_JSON: {e}")
        elif not os.path.exists(self.GOOGLE_CREDENTIALS_PATH):
            errors.append(f"Google credentials file not found at: {self.GOOGLE_CREDENTIALS_PATH} and GOOGLE_CREDENTIALS_JSON not set")

        if self.EMAIL_FETCH_COUNT <= 0:
            errors.append("EMAIL_FETCH_COUNT must be greater than 0")

        if self.CACHE_TTL < 0:
            errors.append("CACHE_TTL must be >= 0")

        if self.GMAIL_MAX_WORKERS <= 0:
            errors.append("GMAIL_MAX_WORKERS must be greater than 0")

        if errors:
            raise ValueError("Configuration errors:\n" + "\n".join(f" - {e}" for e in errors))


settings = Settings()