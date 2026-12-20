from dataclasses import dataclass
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:
    pass


def normalize_tag(tag: str) -> str:
    clean = (tag or "").strip().upper()
    if clean and not clean.startswith("#"):
        clean = "#" + clean
    return clean


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass
class Settings:
    cr_api_base_url: str
    cr_api_token: str
    cr_clan_tag: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_timeout: int
    llm_price_input_per_1m: float
    llm_price_output_per_1m: float
    inactive_days: int
    min_donations_promote: int
    min_fame_promote: int
    min_fame_warn: int


def load_settings(tag_override: str | None = None) -> Settings:
    return Settings(
        cr_api_base_url=os.getenv("CR_API_BASE_URL", "https://proxy.royaleapi.dev/v1").rstrip("/"),
        cr_api_token=os.getenv("CR_API_TOKEN", "").strip(),
        cr_clan_tag=normalize_tag(tag_override or os.getenv("CR_CLAN_TAG", "#G9JUGR9U")),
        llm_base_url=os.getenv("LLM_BASE_URL", "").strip().rstrip("/"),
        llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
        llm_model=os.getenv("LLM_MODEL", "").strip(),
        llm_timeout=_env_int("LLM_TIMEOUT", 45),
        llm_price_input_per_1m=_env_float("LLM_PRICE_INPUT_PER_1M", 0.0),
        llm_price_output_per_1m=_env_float("LLM_PRICE_OUTPUT_PER_1M", 0.0),
        inactive_days=_env_int("INACTIVE_DAYS", 3),
        min_donations_promote=_env_int("MIN_DONATIONS_PROMOTE", 200),
        min_fame_promote=_env_int("MIN_FAME_PROMOTE", 1600),
        min_fame_warn=_env_int("MIN_FAME_WARN", 0),
    )
