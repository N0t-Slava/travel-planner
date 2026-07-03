from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    return int(raw)


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    return float(raw)


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./travel_planner.db")
    artic_api_base_url: str = os.getenv("ARTIC_API_BASE_URL", "https://api.artic.edu/api/v1")
    artic_cache_ttl_seconds: int = _int_env("ARTIC_CACHE_TTL_SECONDS", 3600)
    artic_timeout_seconds: float = _float_env("ARTIC_TIMEOUT_SECONDS", 10.0)
    artic_user_agent: str = os.getenv("AIC_USER_AGENT", "travel-planner-api (local)")
    basic_auth_username: str | None = os.getenv("TRAVEL_PLANNER_BASIC_AUTH_USERNAME")
    basic_auth_password: str | None = os.getenv("TRAVEL_PLANNER_BASIC_AUTH_PASSWORD")


@lru_cache
def get_settings() -> Settings:
    return Settings()

