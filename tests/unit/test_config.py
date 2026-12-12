"""Automated configuration and production security validation tests."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from backend.config import (
    DEFAULT_DATABASE_URL,
    DEFAULT_REDIS_URL,
    DEFAULT_SECRET_KEY,
    Settings,
    get_settings,
)

VALID_PROD_ENV = {
    "ENVIRONMENT": "production",
    "DEBUG": "false",
    "SECRET_KEY": "a" * 40 + "-prod-secret-9f8e7d6c5b4a",
    "DATABASE_URL": "postgresql://qs_app:Str0ngProdDbPass!987@db.internal:5432/quantumshield_prod",
    "REDIS_URL": "redis://:Str0ngProdRedisPass!654@redis.internal:6379/0",
    "CORS_ORIGINS": "https://defender.quantumshield.example,https://lab.quantumshield.example",
}


def _clear_config_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "ENVIRONMENT",
        "DEBUG",
        "SECRET_KEY",
        "DATABASE_URL",
        "REDIS_URL",
        "CORS_ORIGINS",
        "APP_NAME",
        "APP_VERSION",
    ):
        monkeypatch.delenv(key, raising=False)


def test_development_defaults_load_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_config_env(monkeypatch)
    settings = Settings(_env_file=None)
    assert settings.environment == "development"
    assert settings.is_production is False
    assert settings.debug is False
    assert settings.cors_origins == ["http://localhost:3000", "http://localhost:3001"]
    assert settings.database_url == DEFAULT_DATABASE_URL
    assert settings.redis_url == DEFAULT_REDIS_URL
    assert settings.secret_key == DEFAULT_SECRET_KEY


def test_cors_origins_parses_comma_separated_string(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_config_env(monkeypatch)
    monkeypatch.setenv(
        "CORS_ORIGINS",
        " http://localhost:3000 , https://app.example.com/ , http://127.0.0.1:3001 ",
    )
    settings = Settings(_env_file=None)
    assert settings.cors_origins == [
        "http://localhost:3000",
        "https://app.example.com",
        "http://127.0.0.1:3001",
    ]


def test_cors_origins_parses_json_array_string(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_config_env(monkeypatch)
    monkeypatch.setenv(
        "CORS_ORIGINS",
        '["https://defender.example.com", "https://lab.example.com/"]',
    )
    settings = Settings(_env_file=None)
    assert settings.cors_origins == [
        "https://defender.example.com",
        "https://lab.example.com",
    ]


def test_cors_origins_parses_empty_string_in_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_config_env(monkeypatch)
    monkeypatch.setenv("CORS_ORIGINS", "   ")
    settings = Settings(_env_file=None)
    assert settings.cors_origins == []


@pytest.mark.parametrize(
    "bad_cors",
    [
        "not-a-url",
        "ftp://files.example.com",
        "https://app.example.com/some/path",
        "https://app.example.com?foo=bar",
        '["https://app.example.com"',
        '{"origin": "https://app.example.com"}',
    ],
)
def test_cors_origins_rejects_invalid_values(
    monkeypatch: pytest.MonkeyPatch, bad_cors: str
) -> None:
    _clear_config_env(monkeypatch)
    monkeypatch.setenv("CORS_ORIGINS", bad_cors)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_environment_normalizes_and_rejects_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_config_env(monkeypatch)
    monkeypatch.setenv("ENVIRONMENT", "Staging")
    settings = Settings(_env_file=None)
    assert settings.environment == "staging"

    monkeypatch.setenv("ENVIRONMENT", "prod")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_valid_production_configuration_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_config_env(monkeypatch)
    for k, v in VALID_PROD_ENV.items():
        monkeypatch.setenv(k, v)
    settings = Settings(_env_file=None)
    assert settings.environment == "production"
    assert settings.is_production is True
    assert settings.cors_origins == [
        "https://defender.quantumshield.example",
        "https://lab.quantumshield.example",
    ]


@pytest.mark.parametrize("missing_key", ["SECRET_KEY", "DATABASE_URL", "REDIS_URL", "CORS_ORIGINS"])
def test_production_rejects_missing_required_overrides(
    monkeypatch: pytest.MonkeyPatch, missing_key: str
) -> None:
    _clear_config_env(monkeypatch)
    for k, v in VALID_PROD_ENV.items():
        if k != missing_key:
            monkeypatch.setenv(k, v)
    with pytest.raises(ValidationError, match="Production configuration validation failed"):
        Settings(_env_file=None)


def test_production_rejects_debug_true(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_config_env(monkeypatch)
    for k, v in VALID_PROD_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("DEBUG", "true")
    with pytest.raises(ValidationError, match="DEBUG must be false"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    "weak_secret",
    [
        DEFAULT_SECRET_KEY,
        "changeme",
        "change-me-please-with-enough-length-for-check",
        "placeholder-secret-that-is-over-32-characters-long",
        "short-secret",
        "secret",
    ],
)
def test_production_rejects_known_default_or_weak_secrets(
    monkeypatch: pytest.MonkeyPatch, weak_secret: str
) -> None:
    _clear_config_env(monkeypatch)
    for k, v in VALID_PROD_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("SECRET_KEY", weak_secret)
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    "weak_db_url",
    [
        DEFAULT_DATABASE_URL,
        "postgresql://quantumshield:changeme@db.internal:5432/quantumshield",
        "postgresql://quantumshield:password@db.internal:5432/quantumshield",
        "postgresql://quantumshield:quantumshield@db.internal:5432/quantumshield",
        "postgresql://quantumshield@db.internal:5432/quantumshield",
        "sqlite:///./quantumshield.db",
    ],
)
def test_production_rejects_weak_or_default_database_urls(
    monkeypatch: pytest.MonkeyPatch, weak_db_url: str
) -> None:
    _clear_config_env(monkeypatch)
    for k, v in VALID_PROD_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("DATABASE_URL", weak_db_url)
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    "weak_redis_url",
    [
        DEFAULT_REDIS_URL,
        "redis://redis.internal:6379/0",
        "redis://:changeme@redis.internal:6379/0",
        "redis://:password@redis.internal:6379/0",
        "redis://:redis@redis.internal:6379/0",
    ],
)
def test_production_rejects_weak_or_unauthenticated_redis_urls(
    monkeypatch: pytest.MonkeyPatch, weak_redis_url: str
) -> None:
    _clear_config_env(monkeypatch)
    for k, v in VALID_PROD_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("REDIS_URL", weak_redis_url)
    with pytest.raises(ValidationError, match="REDIS_URL"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    "bad_prod_cors",
    [
        "",
        "*",
        "https://defender.quantumshield.example,*",
        "http://localhost:3000",
        "http://127.0.0.1:3001",
        "http://0.0.0.0:3000",
    ],
)
def test_production_rejects_insecure_cors_origins(
    monkeypatch: pytest.MonkeyPatch, bad_prod_cors: str
) -> None:
    _clear_config_env(monkeypatch)
    for k, v in VALID_PROD_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("CORS_ORIGINS", bad_prod_cors)
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(_env_file=None)


def test_get_settings_returns_cached_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_config_env(monkeypatch)
    get_settings.cache_clear()
    try:
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2
    finally:
        get_settings.cache_clear()
