from __future__ import annotations

import math
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    llm_provider: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_timeout_seconds: float
    confidence_threshold: float
    log_level: str

    @classmethod
    def from_env(cls) -> Settings:
        raw_timeout = os.getenv("LLM_TIMEOUT_SECONDS", "45")
        try:
            timeout = float(raw_timeout)
            if not math.isfinite(timeout) or timeout <= 0:
                timeout = 45.0
        except ValueError:
            timeout = 45.0

        raw_threshold = os.getenv("CONFIDENCE_THRESHOLD", "0.60")
        try:
            threshold = float(raw_threshold)
            if not (0.0 <= threshold <= 1.0):
                threshold = 0.60
        except ValueError:
            threshold = 0.60

        return cls(
            database_url=os.getenv(
                "DATABASE_URL",
                "sqlite:///./glpi_triage_local.db",
            ),
            llm_provider=os.getenv("LLM_PROVIDER", "fake").strip().lower(),
            llm_base_url=os.getenv("LLM_BASE_URL", "").strip(),
            llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
            llm_model=os.getenv(
                "LLM_MODEL",
                "nvidia/nemotron-3.5-lightning-30b-a3b",
            ).strip(),
            llm_timeout_seconds=timeout,
            confidence_threshold=threshold,
            log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper(),
        )


def get_settings() -> Settings:
    return Settings.from_env()
