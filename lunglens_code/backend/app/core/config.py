"""
LungLens - Backend Configuration
"""
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    APP_NAME: str = "LungLens"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # MongoDB (default to local instance; configure Atlas URL in .env)
    MONGODB_URL: str = "mongodb://localhost:27017/lunglens"
    MONGODB_DB_NAME: str = "lunglens"
    # Note: Set ALLOW_INMEMORY_FALLBACK=false in strict production environments
    ALLOW_INMEMORY_FALLBACK: bool = True

    # JWT
    JWT_SECRET_KEY: str = "lunglens-dev-secret-key-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # Colab GPU Voice API (Whisper STT + IndicTrans2 + gTTS)
    # Example: VOICE_API_URL=https://abc123.ngrok-free.app
    VOICE_API_URL: str = ""
    NGROK_AUTH_TOKEN: str = ""

    # L2 Secondary Diagnostics Service
    L2_API_URL: str = "http://localhost:8001"

    # Optional Anthropic Claude API for LLM Symptom Extraction
    ANTHROPIC_API_KEY: str = ""
    CLAUDE_MODEL: str = "claude-3-5-haiku-20241022"

    # Optional Ethereum / Web3 Hash Anchoring (SHA-256 hashes only, never PII)
    WEB3_RPC_URL: str = ""
    WEB3_PRIVATE_KEY: str = ""
    WEB3_CONTRACT_ADDRESS: str = ""
    WEB3_CHAIN_ID: int = 11155111  # Sepolia testnet default

    # Optional ABDM / ABHA Sandbox Integration
    ABDM_BASE_URL: str = "https://dev.abdm.gov.in/gateway"
    ABDM_CLIENT_ID: str = ""
    ABDM_CLIENT_SECRET: str = ""
    ABDM_FACILITY_ID: str = "IN3410000001"

    # Optional Twilio WhatsApp / SMS Reminders
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_WHATSAPP_FROM: str = ""
    TWILIO_SMS_FROM: str = ""

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
