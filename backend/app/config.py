"""Runtime configuration.

All secrets are read from the environment / .env file only. Values are never
printed, logged, or returned by the API -- callers can ask `settings.has_key()`
for a boolean.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- credentials -------------------------------------------------------
    fireworks_api_key: str = ""
    trongrid_api_key: str = ""
    etherscan_api_key: str = ""
    coingecko_api_key: str = ""

    # --- runtime -----------------------------------------------------------
    azimuth_mode: Literal["live", "replay"] = "live"
    # Live requests per client IP per hour across investigate and follow-up.
    # Set 0 to disable. Replay mode is never limited.
    azimuth_rate_limit_per_hour: int = 15
    # Data sources can replay from fixtures while inference stays live (used by
    # the latency benchmark). Empty means "same as azimuth_mode".
    azimuth_data_mode: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # --- nexus -------------------------------------------------------------
    fireworks_base_url: str = "https://api.fireworks.ai/inference/v1"
    lane_auto: str = "auto"
    lane_fast: str = "accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast"
    model_timeout_s: float = 45.0
    # Structured extraction does not need chain-of-thought; "none" cuts reasoning
    # tokens (and truncation risk) on reasoning-capable models. Set to "" to omit.
    reasoning_effort: str = "none"

    # --- budgets -----------------------------------------------------------
    max_llm_turns: int = 8
    max_tool_calls: int = 40
    soft_seconds: int = 120
    hard_seconds: int = 180
    synthesis_reserve_seconds: int = 25
    max_prompt_tokens_total: int = 120_000
    max_fanout_addresses: int = 25
    max_hop_depth: int = 3

    # --- storage -----------------------------------------------------------
    db_path: Path = BACKEND_DIR / "azimuth.db"
    cache_dir: Path = BACKEND_DIR / ".cache"

    # --- http --------------------------------------------------------------
    http_timeout_s: float = 20.0
    cache_ttl_transfers_s: int = 600
    cache_ttl_account_s: int = 300
    cache_ttl_prices_s: int = 60

    def has_key(self, name: str) -> bool:
        return bool(getattr(self, name, ""))

    @property
    def live(self) -> bool:
        return self.azimuth_mode == "live" and bool(self.fireworks_api_key)

    @property
    def resolved_data_mode(self) -> str:
        return self.azimuth_data_mode or self.azimuth_mode


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
