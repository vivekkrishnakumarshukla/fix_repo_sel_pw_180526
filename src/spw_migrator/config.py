from __future__ import annotations

from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field
import os


class Settings(BaseModel):
    llm_provider: Literal["deepseek", "openai", "offline"] = "deepseek"
    deepseek_api_key: str | None = None
    deepseek_model: str = "deepseek-chat"
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_reasoning_effort: str = "high"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4.1-mini"
    openai_base_url: str = "https://api.openai.com/v1"
    embedding_provider: Literal["local", "openai"] = "local"
    openai_embedding_model: str = "text-embedding-3-small"

    # RAG/prompt budget. Defaults are LLM-first for full Java-file conversion.
    # Use lower values only if your provider has strict context limits.
    max_context_chunks: int = Field(default=8, ge=0, le=50)
    max_context_chars: int = Field(default=24000, ge=1000)
    max_source_chars: int = Field(default=120000, ge=4000)
    max_llm_source_chars: int = Field(default=120000, ge=4000)

    llm_temperature: float = 0.02
    stream_llm: bool = False
    llm_timeout_seconds: float = Field(default=120.0, ge=10.0)
    llm_connect_timeout_seconds: float = Field(default=20.0, ge=3.0)
    llm_max_retries: int = Field(default=0, ge=0, le=10)
    llm_retry_backoff_seconds: float = Field(default=2.0, ge=0.0)
    llm_max_tokens: int = Field(default=12000, ge=1024)
    llm_heartbeat_seconds: float = Field(default=10.0, ge=3.0)
    llm_hard_timeout_seconds: float = Field(default=180.0, ge=5.0)
    llm_abort_on_protocol_error: bool = True

    # LLM gating. New default is LLM-first for both src/main and tests.
    # Each file gets at least one LLM attempt when API key/provider is configured.
    llm_mode: Literal["auto", "all", "off"] = "all"
    main_llm_mode: Literal["auto", "all", "off"] = "all"
    test_llm_mode: Literal["auto", "all", "off"] = "all"
    max_llm_files_per_run: int = Field(default=0, ge=0)  # 0 means unlimited
    llm_failure_circuit_breaker: int = Field(default=0, ge=0)  # 0 disables circuit breaker

    log_level: str = "INFO"


def _int_env(name: str, default: str) -> int:
    raw = os.getenv(name, default)
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer. Current value: {raw!r}") from exc


def _float_env(name: str, default: str) -> float:
    raw = os.getenv(name, default)
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number. Current value: {raw!r}") from exc


def _bool_env(name: str, default: str) -> bool:
    raw = os.getenv(name, default).strip().lower()
    if raw in {"1", "true", "yes", "y", "on"}:
        return True
    if raw in {"0", "false", "no", "n", "off"}:
        return False
    raise ValueError(f"{name} must be true or false. Current value: {raw!r}")


def _choice_env(name: str, default: str, choices: set[str]) -> str:
    raw = os.getenv(name, default).strip().lower()
    if raw not in choices:
        raise ValueError(f"{name} must be one of {sorted(choices)}. Current value: {raw!r}")
    return raw


def load_settings(env_file: Path | None = None) -> Settings:
    if env_file and env_file.exists():
        load_dotenv(env_file, override=True)
    else:
        load_dotenv()
    return Settings(
        llm_provider=_choice_env("LLM_PROVIDER", "deepseek", {"deepseek", "openai", "offline"}),
        deepseek_api_key=os.getenv("DEEPSEEK_API_KEY") or None,
        deepseek_model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
        deepseek_base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        deepseek_reasoning_effort=os.getenv("DEEPSEEK_REASONING_EFFORT", "high"),
        openai_api_key=os.getenv("OPENAI_API_KEY") or None,
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        embedding_provider=_choice_env("EMBEDDING_PROVIDER", "local", {"local", "openai"}),
        openai_embedding_model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
        max_context_chunks=_int_env("MAX_CONTEXT_CHUNKS", "8"),
        max_context_chars=_int_env("MAX_CONTEXT_CHARS", "24000"),
        max_source_chars=_int_env("MAX_SOURCE_CHARS", "120000"),
        max_llm_source_chars=_int_env("MAX_LLM_SOURCE_CHARS", "120000"),
        llm_temperature=_float_env("LLM_TEMPERATURE", "0.02"),
        stream_llm=os.getenv("STREAM_LLM", "false").lower() == "true",
        llm_timeout_seconds=_float_env("LLM_TIMEOUT_SECONDS", "120"),
        llm_connect_timeout_seconds=_float_env("LLM_CONNECT_TIMEOUT_SECONDS", "20"),
        llm_max_retries=_int_env("LLM_MAX_RETRIES", "0"),
        llm_retry_backoff_seconds=_float_env("LLM_RETRY_BACKOFF_SECONDS", "2"),
        llm_max_tokens=_int_env("LLM_MAX_TOKENS", "12000"),
        llm_heartbeat_seconds=_float_env("LLM_HEARTBEAT_SECONDS", "10"),
        llm_hard_timeout_seconds=_float_env("LLM_HARD_TIMEOUT_SECONDS", "180"),
        llm_abort_on_protocol_error=_bool_env("LLM_ABORT_ON_PROTOCOL_ERROR", "true"),
        llm_mode=_choice_env("LLM_MODE", "all", {"auto", "all", "off"}),
        main_llm_mode=_choice_env("LLM_MAIN_MODE", "all", {"auto", "all", "off"}),
        test_llm_mode=_choice_env("LLM_TEST_MODE", "all", {"auto", "all", "off"}),
        max_llm_files_per_run=_int_env("MAX_LLM_FILES_PER_RUN", "0"),
        llm_failure_circuit_breaker=_int_env("LLM_FAILURE_CIRCUIT_BREAKER", "0"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
