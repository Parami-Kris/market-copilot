from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    # Firstock (broker API for live market data / orders)
    firstock_user_id: str = ""
    firstock_password: str = ""
    firstock_totp_secret: str = ""
    firstock_vendor_code: str = ""
    firstock_api_key: str = ""
    firstock_imei: str = ""

    # LLM / agent providers
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    groq_api_key: str = ""

    # Web search fallback
    serp_api_key: str = ""
    bright_data_api_key: str = ""
    bright_data_serp_zone: str = ""

    # Vector DB
    chroma_persist_dir: str = "./data/chroma"

    @field_validator("chroma_persist_dir")
    @classmethod
    def _resolve_relative_to_project_root(cls, v: str) -> str:
        # A bare relative path here resolves against whatever the caller's
        # cwd happens to be (backend/ vs project root), silently landing the
        # Chroma DB in the wrong place — anchor it to the project root instead.
        path = Path(v)
        return str(path if path.is_absolute() else PROJECT_ROOT / path)

    # App DB
    database_url: str = ""

    # Voice: STT always goes through Groq Whisper; TTS uses ElevenLabs when a
    # key is set, otherwise the frontend falls back to the browser's own
    # speechSynthesis voice.
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "EXAVITQu4vr4xnSDxMaL"
    groq_stt_model: str = "whisper-large-v3-turbo"

    # One model for routing, narration and vision — Haiku keeps voice
    # round-trips fast enough to feel conversational.
    llm_model: str = "claude-haiku-5-5"

    # Comma-separated extra frontend origins for CORS once deployed.
    cors_origins: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
