"""Application configuration.

All settings are read from environment variables, optionally loaded from
``backend/.env``. Secrets (NASA_FIRMS_MAP_KEY, AI_FALLBACK_API_KEY) are only
ever read here and must never be logged or returned by the API.
"""
from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

# Load backend/.env regardless of the current working directory.
load_dotenv(BACKEND_DIR / ".env")


def _resolve_sqlite_url(url: str) -> str:
    """Make relative SQLite paths relative to the backend directory and ensure the folder exists."""
    prefix = "sqlite:///"
    if url.startswith(prefix) and not url.startswith("sqlite:////") and ":memory:" not in url:
        raw = url[len(prefix):]
        path = Path(raw)
        if not path.is_absolute():
            path = (BACKEND_DIR / path).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        return f"{prefix}{path.as_posix()}"
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(case_sensitive=False, extra="ignore")

    # Database
    database_url: str = "sqlite:///./data/fireline_360.db"

    # API
    api_prefix: str = "/api"
    debug: bool = False
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Ollama (local AI assistant, tried first)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model_name: str = ""  # Empty = auto-discover best model, or set specific model name
    ollama_timeout_seconds: int = 120
    # Small context/answer budget keeps the KV cache small enough for an 8 GB GPU.
    ollama_num_ctx: int = 4096
    ollama_num_predict: int = 512
    # Auto-discovery: if true, automatically select best available model on startup
    ollama_auto_discover: bool = True

    # Optional cloud fallback: disabled unless explicitly enabled AND a key is set
    ai_fallback_enabled: bool = False
    ai_fallback_provider: str = "openai"
    ai_fallback_model: str = "gpt-4o-mini"
    ai_fallback_api_key: str = ""

    # Region of interest (Nilgiris). Bounding box is west,south,east,north.
    default_latitude: float = 11.5
    default_longitude: float = 76.5
    region_name: str = "Nilgiris"
    region_bbox: str = "76.0,11.0,77.0,12.0"
    # Place search falls back to OpenStreetMap Nominatim (server-side) when the built-in gazetteer has no match.
    geocoding_external_enabled: bool = True

    # Rate limiting
    rate_limit_enabled: bool = True
    rate_limit_per_minute: int = 60

    # NASA FIRMS
    nasa_firms_map_key: str = ""
    # Near-real-time products queried for the live feed. VIIRS_SNPP_NRT is not included by
    # default because FIRMS reported its NRT stream ending 2026-11-02; add it back if it resumes.
    firms_live_sources: str = "VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT,MODIS_NRT"
    firms_cache_ttl_seconds: int = 600
    firms_timeout_seconds: int = 30

    # Open-Meteo
    weather_cache_ttl_seconds: int = 600
    weather_timeout_seconds: int = 20

    # ML artifacts directory (relative paths are resolved against backend/)
    ml_model_dir: str = "ml_models"

    # Platform layer (incidents, audit). Auth is not implemented yet: keep the API on localhost.
    platform_writes_enabled: bool = True

    # Identity & access (no secrets here: tokens are random and stored only as SHA-256 digests).
    auth_access_ttl_minutes: int = 15
    auth_refresh_ttl_days: int = 7
    auth_max_failed_logins: int = 5
    auth_lockout_minutes: int = 15
    auth_login_rate_limit: str = "10/minute"
    auth_self_registration: bool = False  # when true, self-registered accounts are created 'pending' (admin approval)
    auth_cookie_secure: bool = False  # set true behind HTTPS
    auth_activation_hours: int = 72
    auth_reset_hours: int = 2
    # Engine data (monitoring, forecasts, simulation, reports, assistant) requires login unless explicitly made public.
    auth_engine_reads_public: bool = False
    # scrypt work factor (OWASP minimum 2^17). Existing hashes with a lower cost are upgraded at the next successful login.
    auth_scrypt_n: int = 2 ** 17

    # Operations / hardening
    log_format: str = "text"  # text | json
    log_level: str = "INFO"
    expose_api_docs: bool = True  # set false in production to hide /docs and /openapi.json
    hsts_enabled: bool = False  # set true only when served over HTTPS
    backup_dir: str = ""  # default: <database dir>/backups
    backup_keep_days: int = 30
    backup_keep_min: int = 7
    backup_signing_key: str = ""  # optional secret: when set, backup manifests carry an HMAC that verify-backup checks

    @property
    def resolved_database_url(self) -> str:
        return _resolve_sqlite_url(self.database_url)

    @property
    def resolved_ml_model_dir(self) -> Path:
        p = Path(self.ml_model_dir)
        return p if p.is_absolute() else (BACKEND_DIR / p)

    @property
    def bbox_tuple(self) -> tuple[float, float, float, float]:
        w, s, e, n = (float(x) for x in self.region_bbox.split(","))
        return w, s, e, n

    @property
    def ai_fallback_usable(self) -> bool:
        key = (self.ai_fallback_api_key or "").strip()
        return self.ai_fallback_enabled and bool(key) and not key.lower().startswith("your_")

    @property
    def firms_configured(self) -> bool:
        key = (self.nasa_firms_map_key or "").strip()
        return bool(key) and key.lower() not in {"your_nasa_firms_map_key_here", "changeme"}


settings = Settings()
