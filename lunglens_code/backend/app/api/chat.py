"""
LungLens — AI Triage Chat API (asha_agent + FAISS RAG + XGBoost + Optional Claude)
File: backend/app/api/chat.py

Architecture:
  Browser  →  POST /api/v1/chat/triage
           →  asha_agent.run_triage_agent()
                ├── Claude / Multilingual Clause-Negation Extractor (dialogue.py + lexicon.py)
                ├── FAISS RAG Retriever (WHO/NTEP TB guidelines)
                ├── Dynamic Question Planner (avoids duplicate/answered targets)
                ├── XGBoost + TreeExplainer SHAP Scorer
                └── Optional Colab IndicTrans2 Translation + gTTS Audio
"""

import logging
import httpx
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional
from app.core.config import get_settings
from app.agents.asha_agent import run_triage_agent, get_rag_status

router = APIRouter()
logger = logging.getLogger("lunglens.chat")
_settings = get_settings()

# ── Shared HTTP client ────────────────────────────────────────────────────────
_client = httpx.AsyncClient(timeout=60.0)


def _colab(path: str) -> Optional[str]:
    """Build URL to Colab ngrok API."""
    base = getattr(get_settings(), "VOICE_API_URL", "").strip().rstrip("/")
    if not base:
        return None
    return f"{base}/{path.lstrip('/')}"


# ── TTS & Translation helpers (optional Colab proxy) ──────────────────────────

async def get_tts_audio(text: str, language: str) -> str:
    """
    Request gTTS audio from Colab when configured (Indic languages).
    English uses browser Web Speech API; gracefully returns '' if Colab unavailable.
    """
    if language == "English" or not text.strip():
        return ""

    colab_url = _colab("/tts")
    if not colab_url:
        return ""

    try:
        resp = await _client.post(colab_url, json={"text": text, "language": language}, timeout=20.0)
        if resp.status_code == 200:
            return resp.json().get("audio_b64", "")
    except Exception as e:
        logger.debug("TTS proxy skipped (%s)", e)
    return ""


async def translate_to_local(text: str, language: str) -> str:
    """Translate English final summary to local language via Colab IndicTrans2 when available."""
    if language == "English" or not text.strip():
        return text

    colab_url = _colab("/translate-text")
    if not colab_url:
        return text

    try:
        resp = await _client.post(colab_url, json={
            "text": text,
            "src_language": "English",
            "direction": "to_local",
            "target_language": language,
        }, timeout=20.0)
        if resp.status_code == 200:
            return resp.json().get("translated_text", text)
    except Exception as e:
        logger.debug("Translate proxy skipped (%s)", e)
    return text


# ── Pydantic schemas ──────────────────────────────────────────────────────────

class TriageState(BaseModel):
    model_config = ConfigDict(extra="allow")
    symptoms: dict = Field(default_factory=dict)
    asked_targets: list = Field(default_factory=list)
    current_target: Optional[str] = None
    rounds: int = 0
    questionIndex: int = 0
    done: bool = False
    riskScore: Optional[float] = None
    priority: Optional[str] = None


class ChatRequest(BaseModel):
    session_id: str
    language: str = "English"
    message: str
    message_local: Optional[str] = None
    triage_state: TriageState = Field(default_factory=TriageState)


# ── Main Chat Endpoint ────────────────────────────────────────────────────────

@router.post("/chat/triage")
async def triage_chat(req: ChatRequest):
    """
    Unified AI triage chat powered by asha_agent.run_triage_agent():
      - Multilingual negation-aware extraction (EN/TE/HI/TA/KN + optional Claude)
      - FAISS RAG WHO/NTEP context retrieval
      - Consistent XGBoost + TreeExplainer risk scoring
    """
    lang = req.language or "English"
    state_dict = req.triage_state.model_dump()

    # Run canonical agent pipeline
    result = await run_triage_agent(
        session_id=req.session_id,
        language=lang,
        message=req.message,
        state_dict=state_dict,
    )

    reply_en = result["reply"]
    reply_local = result.get("reply_local", reply_en)

    # Translate final English risk summary when non-English and Colab IndicTrans2 is online
    triage_state = result.get("triage_state", {})
    if triage_state.get("done") and lang != "English":
        reply_local = await translate_to_local(reply_en, lang)

    audio_b64 = result.get("audio_b64") or await get_tts_audio(reply_local, lang)

    return {
        "reply": reply_en,
        "reply_local": reply_local,
        "audio_b64": audio_b64,
        "rag_context": result.get("rag_context", ""),
        "triage_state": triage_state,
    }


@router.get("/chat/rag-status")
async def rag_status():
    """Inspect FAISS RAG index and guideline chunk status."""
    return get_rag_status()


# ── TTS endpoint (for PatientChatPage to call for arbitrary text) ─────────────

class TTSRequest(BaseModel):
    text: str
    language: str = "English"


@router.post("/voice/tts")
async def text_to_speech(req: TTSRequest):
    """
    Convert text to speech audio.
    English → returns empty (frontend uses Web Speech API)
    Indic   → proxies to Colab gTTS → returns base64 MP3
    """
    audio_b64 = await get_tts_audio(req.text, req.language)
    return {"audio_b64": audio_b64, "language": req.language}
