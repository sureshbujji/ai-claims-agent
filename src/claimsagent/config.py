"""Configuration for ai-claims-agent.

Precedence: explicit keyword argument > AI_CLAIMS_AGENT_* env var > default.

The data directory is explicit-only: there is no implicit default path and the
code never writes to the user's home directory. A caller must pass ``data_dir``
or set ``AI_CLAIMS_AGENT_DATA_DIR``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _env_float(name: str, default: float) -> float:
    raw = _env(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid float for {name}: {raw!r}") from exc


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid int for {name}: {raw!r}") from exc


@dataclass(frozen=True)
class Config:
    """Runtime configuration. All fields have explicit defaults except data_dir."""

    data_dir: str
    fraud_high_threshold: float = 60.0
    fraud_siu_threshold: float = 85.0
    reserve_breach_ratio: float = 1.0  # reserve point above limit x ratio
    sla_days: int = 30
    alert_cooldown_minutes: int = 60
    min_peers_for_analogs: int = 3
    api_host: str = "127.0.0.1"
    api_port: int = 8080
    llm_provider: str = "fake"  # "fake" | "openai-compatible"
    llm_base_url: str | None = None
    llm_model: str = "fake-claims-summariser"
    llm_api_key: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls, data_dir: str | None = None, **overrides) -> "Config":
        """Build a Config from env vars, overridden by explicit kwargs."""
        env_data_dir = _env("AI_CLAIMS_AGENT_DATA_DIR")
        resolved_dir = data_dir if data_dir is not None else env_data_dir
        if not resolved_dir:
            raise ValueError(
                "data_dir is required: pass it explicitly or set "
                "AI_CLAIMS_AGENT_DATA_DIR"
            )
        kwargs: dict = {
            "data_dir": resolved_dir,
            "fraud_high_threshold": _env_float(
                "AI_CLAIMS_AGENT_FRAUD_HIGH_THRESHOLD", 60.0
            ),
            "fraud_siu_threshold": _env_float(
                "AI_CLAIMS_AGENT_FRAUD_SIU_THRESHOLD", 85.0
            ),
            "reserve_breach_ratio": _env_float(
                "AI_CLAIMS_AGENT_RESERVE_BREACH_RATIO", 1.0
            ),
            "sla_days": _env_int("AI_CLAIMS_AGENT_SLA_DAYS", 30),
            "alert_cooldown_minutes": _env_int(
                "AI_CLAIMS_AGENT_ALERT_COOLDOWN_MIN", 60
            ),
            "min_peers_for_analogs": _env_int(
                "AI_CLAIMS_AGENT_MIN_PEERS_ANALOGS", 3
            ),
            "api_host": _env("AI_CLAIMS_AGENT_API_HOST", "127.0.0.1") or "127.0.0.1",
            "api_port": _env_int("AI_CLAIMS_AGENT_API_PORT", 8080),
            "llm_provider": _env("AI_CLAIMS_AGENT_LLM_PROVIDER", "fake") or "fake",
            "llm_base_url": _env("AI_CLAIMS_AGENT_LLM_BASE_URL"),
            "llm_model": _env("AI_CLAIMS_AGENT_LLM_MODEL", "fake-claims-summariser")
            or "fake-claims-summariser",
            "llm_api_key": _env("AI_CLAIMS_AGENT_LLM_API_KEY"),
        }
        kwargs.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**kwargs)
