"""
QuantumShield Backend — Central Configuration
Loads settings from environment variables with safe defaults and strict
production validation.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated, Any, List
from urllib.parse import urlparse

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode

ALLOWED_ENVIRONMENTS = frozenset({"development", "staging", "production", "test"})

DEFAULT_DATABASE_URL = "postgresql://user:password@localhost:5432/quantumshield"
DEFAULT_REDIS_URL = "redis://localhost:6379/0"
DEFAULT_SECRET_KEY = "CHANGE_ME_IN_PRODUCTION"

_KNOWN_DEFAULT_SECRETS = frozenset({
    "change_me_in_production",
    "changeme",
    "change-me",
    "change_me",
    "secret",
    "secret_key",
    "default",
    "development",
    "dev",
    "test",
    "testing",
    "password",
    "quantumshield",
    "supersecret",
    "insecure",
    "placeholder",
    "your-secret-key",
    "replace-me",
    "replace_me",
    "example",
})

_KNOWN_DEFAULT_PASSWORDS = frozenset({
    "",
    "password",
    "changeme",
    "change-me",
    "change_me",
    "change_me_in_production",
    "quantumshield",
    "postgres",
    "redis",
    "admin",
    "root",
    "test",
    "secret",
    "123456",
    "dev",
    "default",
    "placeholder",
})

_DISALLOWED_SUBSTRINGS = (
    "change_me",
    "changeme",
    "change-me",
    "placeholder",
    "replace_me",
    "replace-me",
    "dev-secret",
    "dev_secret",
)

_LOCALHOST_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})
_MIN_PRODUCTION_SECRET_LENGTH = 32


def _contains_disallowed_marker(value: str) -> bool:
    lowered = value.strip().lower()
    return any(marker in lowered for marker in _DISALLOWED_SUBSTRINGS)


def _is_weak_secret(value: str) -> bool:
    lowered = value.strip().lower()
    return (
        not lowered
        or lowered in _KNOWN_DEFAULT_SECRETS
        or _contains_disallowed_marker(lowered)
    )


def _is_weak_password(value: str | None) -> bool:
    if value is None:
        return True
    lowered = value.strip().lower()
    return (
        not lowered
        or lowered in _KNOWN_DEFAULT_PASSWORDS
        or _contains_disallowed_marker(lowered)
    )


class Settings(BaseSettings):
    # Application
    app_name: str = "QuantumShield API"
    app_version: str = "0.1.0"
    debug: bool = False
    environment: str = "development"

    # Server
    host: str = "0.0.0.0"
    port: int = 8000

    # CORS — accepts comma-separated string or JSON array in CORS_ORIGINS
    cors_origins: Annotated[List[str], NoDecode] = [
        "http://localhost:3000",
        "http://localhost:3001",
    ]

    # Database (placeholder — wired in future sprints)
    database_url: str = DEFAULT_DATABASE_URL

    # Redis (placeholder — wired in future sprints)
    redis_url: str = DEFAULT_REDIS_URL

    # Quantum
    quantum_backend: str = "aer_simulator"
    quantum_shots: int = 1024
    quantum_max_qubits: int = 32

    # Security (placeholder — real auth in future sprints)
    secret_key: str = DEFAULT_SECRET_KEY
    api_key_header: str = "X-API-Key"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @field_validator("environment", mode="before")
    @classmethod
    def validate_environment(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("environment must be a string")
        normalized = value.strip().lower()
        if normalized not in ALLOWED_ENVIRONMENTS:
            raise ValueError(
                f"Invalid environment {value!r}. Must be one of: {sorted(ALLOWED_ENVIRONMENTS)}"
            )
        return normalized

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> List[str]:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON for CORS_ORIGINS: {exc}") from exc
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list")
                items = parsed
            else:
                items = [part.strip() for part in raw.split(",") if part.strip()]
        elif isinstance(value, (list, tuple)):
            items = list(value)
        else:
            raise ValueError("cors_origins must be a list of strings or a comma-separated string")

        cleaned: List[str] = []
        for item in items:
            if not isinstance(item, str):
                raise ValueError("Each CORS origin must be a string")
            origin = item.strip()
            if not origin:
                continue
            if origin == "*":
                cleaned.append(origin)
                continue
            parsed_url = urlparse(origin)
            if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
                raise ValueError(
                    f"Invalid CORS origin {origin!r}: must be a valid http:// or https:// origin"
                )
            if parsed_url.path not in ("", "/") or parsed_url.query or parsed_url.fragment:
                raise ValueError(
                    f"Invalid CORS origin {origin!r}: origin must not include a path, query, or fragment"
                )
            cleaned.append(origin.rstrip("/"))
        return cleaned

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if not self.is_production:
            return self

        errors: list[str] = []

        if self.debug:
            errors.append("DEBUG must be false in production.")

        if "secret_key" not in self.model_fields_set:
            errors.append("SECRET_KEY must be explicitly set in production.")
        elif _is_weak_secret(self.secret_key):
            errors.append("SECRET_KEY cannot use a known default or placeholder value in production.")
        elif len(self.secret_key.strip()) < _MIN_PRODUCTION_SECRET_LENGTH:
            errors.append(
                f"SECRET_KEY must be at least {_MIN_PRODUCTION_SECRET_LENGTH} characters in production."
            )

        if "database_url" not in self.model_fields_set:
            errors.append("DATABASE_URL must be explicitly set in production.")
        elif self.database_url.strip() == DEFAULT_DATABASE_URL:
            errors.append("DATABASE_URL cannot use the development default in production.")
        else:
            db = urlparse(self.database_url.strip())
            db_scheme = db.scheme.split("+")[0].lower()
            if db_scheme not in ("postgresql", "postgres") or not db.hostname:
                errors.append("DATABASE_URL must be a valid PostgreSQL URL in production.")
            elif not db.username or _is_weak_password(db.password):
                errors.append(
                    "DATABASE_URL must include a non-default username and strong password in production."
                )

        if "redis_url" not in self.model_fields_set:
            errors.append("REDIS_URL must be explicitly set in production.")
        elif self.redis_url.strip() == DEFAULT_REDIS_URL:
            errors.append("REDIS_URL cannot use the development default in production.")
        else:
            redis = urlparse(self.redis_url.strip())
            if redis.scheme.lower() not in ("redis", "rediss") or not redis.hostname:
                errors.append("REDIS_URL must be a valid redis:// or rediss:// URL in production.")
            elif _is_weak_password(redis.password):
                errors.append(
                    "REDIS_URL must include a non-default authentication password in production."
                )

        if "cors_origins" not in self.model_fields_set:
            errors.append("CORS_ORIGINS must be explicitly set in production.")
        elif not self.cors_origins:
            errors.append("CORS_ORIGINS cannot be empty in production.")
        else:
            for origin in self.cors_origins:
                if origin == "*":
                    errors.append("CORS_ORIGINS cannot contain wildcard '*' in production.")
                    break
                host = (urlparse(origin).hostname or "").lower()
                if host in _LOCALHOST_HOSTS:
                    errors.append(
                        f"CORS_ORIGINS cannot contain development localhost origin {origin!r} in production."
                    )
                    break

        if errors:
            raise ValueError("Production configuration validation failed: " + " ".join(errors))

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
