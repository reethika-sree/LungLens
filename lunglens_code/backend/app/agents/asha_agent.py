"""
LungLens — AI ASHA Agent (LangGraph + LangChain + FAISS RAG + XGBoost + SHAP)
File: backend/app/agents/asha_agent.py

Architecture:
  1. TriageAgent    — LangGraph / State-machine triage: symptom_intake → rag_lookup → risk_score → done
  2. DOTSAgent      — Daily pill adherence tracking & escalation alerts
  3. RAGRetriever   — FAISS vector index over WHO TB Guidelines + NTEP/RNTCP protocols
  4. XGBoost + SHAP — Trained risk classifier with TreeExplainer feature attribution
"""

import os
import re
import json
import pickle
import logging
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("lunglens.asha_agent")

# ── Model paths ───────────────────────────────────────────────────────────────
_ML_DIR      = Path(__file__).parent.parent.parent / "ml"
_MODEL_PATH  = _ML_DIR / "tb_risk_model.json"
_SCALER_PATH = _ML_DIR / "tb_scaler.pkl"
_FEAT_PATH   = _ML_DIR / "feature_cols.json"

# ── Try importing LangGraph/LangChain ─────────────────────────────────────────
try:
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_anthropic import ChatAnthropic
    LANGGRAPH_AVAILABLE = True
    logger.info("LangGraph / LangChain-Anthropic available")
except ImportError:
    LANGGRAPH_AVAILABLE = False
    logger.warning("LangGraph/LangChain-Anthropic not installed — pip install langgraph langchain-anthropic")

# ── Try importing FAISS & Text Splitter ───────────────────────────────────────
try:
    import faiss
    FAISS_AVAILABLE = True
except ImportError:
    FAISS_AVAILABLE = False
    logger.warning("faiss-cpu not installed — RAG will use term-relevance fallback")

try:
    from langchain_text_splitters import RecursiveCharacterTextSplitter
except ImportError:
    try:
        from langchain.text_splitter import RecursiveCharacterTextSplitter
    except ImportError:
        RecursiveCharacterTextSplitter = None

RAG_AVAILABLE = FAISS_AVAILABLE

# ── Try importing SHAP ────────────────────────────────────────────────────────
try:
    import shap
    SHAP_AVAILABLE = True
except ImportError:
    shap = None
    SHAP_AVAILABLE = False
    logger.warning("SHAP not installed — pip install shap")

# ── Try importing XGBoost ──────────────────────────────────────────────────────
try:
    import sklearn.base
    if hasattr(sklearn.base, "ClassifierMixin") and hasattr(sklearn.base.ClassifierMixin, "__sklearn_tags__"):
        _orig_clf_tags = sklearn.base.ClassifierMixin.__sklearn_tags__
        def _safe_sklearn_tags(self):
            try:
                return _orig_clf_tags(self)
            except AttributeError:
                tags = sklearn.base.BaseEstimator.__sklearn_tags__(self)
                tags.estimator_type = "classifier"
                if hasattr(sklearn.base, "ClassifierTags"):
                    tags.classifier_tags = sklearn.base.ClassifierTags()
                tags.target_tags.required = True
                return tags
        sklearn.base.ClassifierMixin.__sklearn_tags__ = _safe_sklearn_tags

    import xgboost as xgb
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    XGBOOST_AVAILABLE = True
    logger.info("XGBoost available")
except ImportError:
    XGBOOST_AVAILABLE = False
    logger.warning("XGBoost not installed — pip install xgboost numpy")

# ─── TB Guideline Knowledge Base ──────────────────────────────────────────────
TB_GUIDELINES_TEXT = """
RNTCP / WHO TB Triage Guidelines — Key Clinical Decision Points

PRESUMPTIVE TB CRITERIA (any 2+ symptoms = refer for sputum test):
- Cough ≥ 2 weeks (persistent, productive)
- Fever > 2 weeks (often evening/night)
- Significant weight loss (> 5% body weight in 1 month)
- Night sweats
- Haemoptysis (blood in sputum — HIGH PRIORITY, refer immediately)
- Chest pain or difficulty breathing

HIGH RISK GROUPS (automatically upgrade priority by 1 level):
- HIV-positive individuals
- Household contacts of confirmed TB patients
- Underweight / malnourished (BMI < 18.5)
- Diabetic patients
- Miners, construction workers, slum dwellers
- Children under 5 in contact with TB

PRIORITY CLASSIFICATION:
- P1 CRITICAL: Haemoptysis + 2+ other symptoms, or severe dyspnea
- P2 HIGH: Cough ≥ 4 weeks + fever + weight loss (classic triad)
- P3 MODERATE: Cough ≥ 2 weeks + 1 other symptom
- P4 LOW: Single symptom < 2 weeks, no risk factors

DOTS (Directly Observed Treatment Short-course):
- First-line: Rifampicin, Isoniazid, Pyrazinamide, Ethambutol (2RHZE/4RH)
- ASHA worker role: daily pill observation, recording, reporting missed doses
- If 3+ consecutive doses missed: escalate to doctor immediately

AI ASHA AGENT REPLACEMENT CRITERIA:
- DOTS adherence can be tracked via IVR call / WhatsApp voice message
- Symptom screening can be done via multilingual AI chatbot
- Risk flagging can be automated via XGBoost model
- Human ASHA required only for: physical pill observation, home visits, severe cases
"""

# ─── Feature column order (must match training) ────────────────────────────────
DEFAULT_FEATURE_COLS = [
    "cough_weeks", "night_fever", "weight_loss", "hemoptysis",
    "dyspnea", "chest_pain", "contact_tb", "occupation_risk",
    "hiv_positive", "cough_phlegm", "night_sweats", "loss_appetite", "swollen_lymph",
]

FEATURE_LABELS = {
    "cough_weeks":     "Cough Duration (weeks)",
    "night_fever":     "Evening / Night Fever",
    "weight_loss":     "Unexplained Weight Loss",
    "hemoptysis":      "Blood in Sputum (Hemoptysis)",
    "dyspnea":         "Shortness of Breath",
    "chest_pain":      "Chest Pain",
    "contact_tb":      "Household / Close TB Contact",
    "occupation_risk": "Occupational Dust / Silica Risk",
    "hiv_positive":    "HIV-Positive / Immunocompromised",
    "cough_phlegm":    "Productive Cough with Phlegm",
    "night_sweats":    "Drenching Night Sweats",
    "loss_appetite":   "Loss of Appetite",
    "swollen_lymph":   "Swollen Lymph Nodes",
}

# ─── ML Model (XGBoost + TreeExplainer) ────────────────────────────────────────
_xgb_model    = None
_xgb_scaler   = None
_shap_explainer = None
_feature_cols = DEFAULT_FEATURE_COLS


def _load_ml_model():
    """Load XGBoost model + scaler from disk and initialize SHAP TreeExplainer."""
    global _xgb_model, _xgb_scaler, _shap_explainer, _feature_cols

    if not XGBOOST_AVAILABLE:
        logger.warning("XGBoost not available — falling back to weighted rules")
        return False

    if not _MODEL_PATH.exists():
        logger.warning(
            f"ML model not found at {_MODEL_PATH}. "
            "Run: cd backend && python ml/train_tb_model.py"
        )
        return False

    try:
        _xgb_model = xgb.XGBClassifier()
        _xgb_model.load_model(str(_MODEL_PATH))

        if _SCALER_PATH.exists():
            with open(_SCALER_PATH, "rb") as f:
                _xgb_scaler = pickle.load(f)

        if _FEAT_PATH.exists():
            with open(_FEAT_PATH) as f:
                _feature_cols = json.load(f)

        if SHAP_AVAILABLE:
            try:
                _shap_explainer = shap.TreeExplainer(_xgb_model)
                logger.info("[SHAP] TreeExplainer initialized for L1 XGBoost model")
            except Exception as se:
                logger.warning(f"[SHAP] TreeExplainer init warning: {se}")

        logger.info(f"[ML] XGBoost model loaded from {_MODEL_PATH}")
        return True
    except Exception as e:
        logger.error(f"[ML] Failed to load model: {e}")
        return False


# Try loading on module import (non-fatal)
_ml_loaded = _load_ml_model()


# ─── State Definition ──────────────────────────────────────────────────────────
@dataclass
class TriageAgentState:
    """Full state for the LangGraph triage pipeline."""
    session_id:       str  = ""
    language:         str  = "English"
    messages:         list = field(default_factory=list)
    symptoms:         dict = field(default_factory=dict)
    question_index:   int  = 0
    rag_context:      str  = ""
    risk_score:       float = 0.0
    priority:         str  = "P4"
    done:             bool = False
    next_question:    str  = ""
    final_reply:      str  = ""
    final_reply_local: str = ""


# ─── TB Questions (multilingual) ───────────────────────────────────────────────
TB_QUESTIONS = {
    "English": [
        "Hello! I'm your AI health assistant. **How long have you had this cough?** (e.g., 2 weeks, 1 month)",
        "Do you have **fever**, especially at night or in the evenings?",
        "Have you **lost weight** recently without trying?",
        "Do you **cough up blood** or see blood in your sputum?",
        "Do you have **difficulty breathing or chest pain**?",
        "Has anyone in your **household been diagnosed with TB**?",
        "What is your **occupation**? Do you work in mining, construction, or a crowded area?",
    ],
    "Telugu": [
        "నమస్కారం! నేను మీ AI ఆరోగ్య సహాయకుడిని. **మీకు ఎంత కాలం నుండి దగ్గు వస్తోంది?**",
        "మీకు **జ్వరం వస్తోందా**, ముఖ్యంగా రాత్రిపూట?",
        "మీరు ఇటీవల **బరువు తగ్గారా** (ప్రయత్నించకుండా)?",
        "దగ్గుతో **రక్తం వస్తోందా**?",
        "**శ్వాస తీసుకోవడం కష్టంగా** అనిపిస్తోందా లేదా గుండె నొప్పిగా ఉందా?",
        "మీ **ఇంట్లో ఎవరైనా TB వ్యాధితో** బాధపడుతున్నారా?",
        "మీరు **ఏ పని చేస్తారు**? గనులు, నిర్మాణ పని లేదా రద్దీ ప్రదేశంలో పని చేస్తారా?",
    ],
    "Hindi": [
        "नमस्ते! मैं आपका AI स्वास्थ्य सहायक हूं। **आपको कितने समय से खांसी है?**",
        "क्या आपको **बुखार है**, खासकर रात में?",
        "क्या आपका **वजन बिना कोशिश** किए कम हुआ है?",
        "क्या खांसी में **खून आता है**?",
        "क्या **सांस लेने में तकलीफ** या सीने में दर्द है?",
        "क्या घर में किसी को **TB हुई है**?",
        "आप **क्या काम करते हैं**? क्या खदान, निर्माण या भीड़ वाली जगह पर काम करते हैं?",
    ],
    "Tamil": [
        "வணக்கம்! நான் உங்கள் AI சுகாதார உதவியாளர். **உங்களுக்கு எவ்வளவு காலமாக இருமல்** உள்ளது?",
        "உங்களுக்கு **காய்ச்சல் இருக்கிறதா**, குறிப்பாக இரவில்?",
        "சமீபத்தில் **எடை குறைந்திருக்கிறதா**?",
        "இருமலில் **இரத்தம் வருகிறதா**?",
        "**மூச்சு விடுவதில் சிரமம்** அல்லது மார்பு வலி உள்ளதா?",
        "வீட்டில் யாருக்காவது **TB இருக்கிறதா**?",
        "நீங்கள் **என்ன வேலை** செய்கிறீர்கள்?",
    ],
    "Kannada": [
        "ನಮಸ್ಕಾರ! ನಾನು ನಿಮ್ಮ AI ಆರೋಗ್ಯ ಸಹಾಯಕ. **ನಿಮಗೆ ಎಷ್ಟು ಕಾಲದಿಂದ ಕೆಮ್ಮು ಬರುತ್ತಿದೆ?**",
        "ನಿಮಗೆ **ಜ್ವರ ಬರುತ್ತಿದೆಯಾ**, ವಿಶೇಷವಾಗಿ ರಾತ್ರಿ?",
        "ಇತ್ತೀಚೆಗೆ **ತೂಕ ಕಡಿಮೆ ಆಗಿದೆಯಾ**?",
        "ಕೆಮ್ಮಿನಲ್ಲಿ **ರಕ್ತ ಬರುತ್ತಿದೆಯಾ**?",
        "**ಉಸಿರಾಟದಲ್ಲಿ ತೊಂದರೆ** ಅಥವಾ ಎದೆ ನೋವು ಇದೆಯಾ?",
        "ಮನೆಯಲ್ಲಿ ಯಾರಿಗಾದರೂ **TB ಆಗಿದೆಯಾ**?",
        "ನೀವು **ಯಾವ ಕೆಲಸ** ಮಾಡುತ್ತೀರಿ?",
    ],
}


# ─── FAISS Vector RAG Retriever ────────────────────────────────────────────────
_rag_store = None          # faiss IndexFlatIP when available
_rag_chunks: Optional[List[str]] = None
_rag_vectorizer = None     # local TF-IDF vectorizer backing FAISS offline
_rag_hf_model = None       # optional local SentenceTransformer if cached
_rag_backend: str = "uninitialized"


def _build_chunks() -> List[str]:
    if RecursiveCharacterTextSplitter is not None:
        try:
            splitter = RecursiveCharacterTextSplitter(chunk_size=320, chunk_overlap=40)
            chunks = splitter.split_text(TB_GUIDELINES_TEXT.strip())
            if chunks:
                return chunks
        except Exception:
            pass
    return [p.strip() for p in TB_GUIDELINES_TEXT.strip().split("\n\n") if p.strip()]


def _init_rag_store() -> None:
    """Initialize FAISS vector index over WHO/RNTCP guidelines (local cache or dense TF-IDF)."""
    global _rag_store, _rag_chunks, _rag_vectorizer, _rag_hf_model, _rag_backend
    if _rag_chunks is not None and (_rag_store is not None or not FAISS_AVAILABLE):
        return

    _rag_chunks = _build_chunks()
    if not FAISS_AVAILABLE or not XGBOOST_AVAILABLE:
        _rag_backend = "term-overlap-fallback"
        return

    # 1. Try locally cached SentenceTransformer without importing transformers unless cached
    _hf_cache = Path.home() / ".cache" / "huggingface" / "hub" / "models--sentence-transformers--all-MiniLM-L6-v2"
    if _hf_cache.exists() or os.environ.get("LUNGLENS_ENABLE_HF_DOWNLOAD") == "1":
        try:
            from sentence_transformers import SentenceTransformer
            hf_model = SentenceTransformer("all-MiniLM-L6-v2", local_files_only=not os.environ.get("LUNGLENS_ENABLE_HF_DOWNLOAD") == "1")
            embs = hf_model.encode(_rag_chunks, normalize_embeddings=True)
            embs = np.asarray(embs, dtype="float32")
            index = faiss.IndexFlatIP(embs.shape[1])
            index.add(embs)
            _rag_hf_model = hf_model
            _rag_store = index
            _rag_backend = "faiss+sentence-transformers(cached)"
            logger.info("[RAG] FAISS index initialized with all-MiniLM-L6-v2 (%d chunks)", len(_rag_chunks))
            return
        except Exception:
            pass

    # 2. Deterministic offline L2-normalized dense TF-IDF index in FAISS IndexFlatIP
    try:
        vec = TfidfVectorizer(ngram_range=(1, 2), lowercase=True)
        mat = vec.fit_transform(_rag_chunks).toarray().astype("float32")
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        mat = mat / norms
        index = faiss.IndexFlatIP(mat.shape[1])
        index.add(mat)
        _rag_vectorizer = vec
        _rag_store = index
        _rag_backend = "faiss+tfidf-dense"
        logger.info("[RAG] FAISS IndexFlatIP initialized with TF-IDF vectors (%d chunks)", len(_rag_chunks))
    except Exception as e:
        _rag_store = None
        _rag_backend = "term-overlap-fallback"
        logger.warning("[RAG] FAISS init failed (%s) — using term-overlap fallback", e)


def get_rag_status() -> dict:
    _init_rag_store()
    return {
        "faiss_available": FAISS_AVAILABLE,
        "backend": _rag_backend,
        "num_chunks": len(_rag_chunks or []),
    }


def get_rag_context(query: str, k: int = 3) -> str:
    """Retrieve top-k WHO/RNTCP guideline passages via FAISS similarity search (with keyword fallback)."""
    global _rag_store, _rag_chunks
    if not query:
        return ""
    _init_rag_store()

    if _rag_store is not None and _rag_chunks:
        try:
            k_eff = min(k, len(_rag_chunks))
            if _rag_hf_model is not None:
                q_vec = np.asarray(_rag_hf_model.encode([query], normalize_embeddings=True), dtype="float32")
                _, indices = _rag_store.search(q_vec, k_eff)
                docs = [_rag_chunks[int(idx)] for idx in indices[0] if 0 <= int(idx) < len(_rag_chunks)]
                if docs:
                    return "\n".join(docs)
            elif _rag_vectorizer is not None:
                q_mat = _rag_vectorizer.transform([query]).toarray().astype("float32")
                q_norm = np.linalg.norm(q_mat, axis=1, keepdims=True)
                q_norm[q_norm == 0] = 1.0
                q_mat = q_mat / q_norm
                scores, indices = _rag_store.search(q_mat, k_eff)
                docs = [
                    _rag_chunks[int(idx)]
                    for sc, idx in zip(scores[0], indices[0])
                    if 0 <= int(idx) < len(_rag_chunks) and sc > 0
                ]
                if docs:
                    return "\n".join(docs)
        except Exception as e:
            logger.warning("[RAG] FAISS query failed (%s) — using term-overlap fallback", e)

    # Term-relevance fallback when FAISS returns 0 dense hits or is unavailable
    q_words = set(re.findall(r'\w+', query.lower()))
    scored_chunks = []
    for chunk in (_rag_chunks or []):
        c_words = set(re.findall(r'\w+', chunk.lower()))
        overlap = len(q_words & c_words)
        if overlap > 0:
            scored_chunks.append((overlap, chunk))
    scored_chunks.sort(key=lambda x: x[0], reverse=True)
    if scored_chunks:
        return "\n".join(c[1] for c in scored_chunks[:k])
    return _rag_chunks[0] if _rag_chunks else ""


# Initialize RAG index non-fatally on import
_init_rag_store()


# ─── LLM Symptom Extractor (Anthropic Claude + Safe Fallback) ─────────────────
def _get_anthropic_api_key() -> tuple[str, str]:
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    model = os.environ.get("CLAUDE_MODEL", "claude-3-5-haiku-20241022").strip()
    try:
        from app.core.config import get_settings
        s = get_settings()
        if getattr(s, "ANTHROPIC_API_KEY", ""):
            key = s.ANTHROPIC_API_KEY.strip()
        if getattr(s, "CLAUDE_MODEL", ""):
            model = s.CLAUDE_MODEL.strip()
    except Exception:
        pass
    return key, model


async def llm_extract_symptoms(message: str, existing: dict, rag_context: str = "", language: str = "English") -> dict:
    api_key, claude_model = _get_anthropic_api_key()
    if not LANGGRAPH_AVAILABLE or not api_key:
        return _keyword_extract(message, existing, language)
    try:
        llm = ChatAnthropic(model=claude_model, api_key=api_key, max_tokens=500)
        system = f"""You are a medical symptom extractor for TB triage.
Extract symptoms from patient messages and return ONLY valid JSON.

TB Context:
{rag_context or 'Standard WHO TB symptom criteria apply.'}

Return JSON with these fields (null if not mentioned):
{{
  "cough_weeks": <number or null>,
  "night_fever": <true/false/null>,
  "weight_loss": <true/false/null>,
  "hemoptysis": <true/false/null>,
  "dyspnea": <true/false/null>,
  "chest_pain": <true/false/null>,
  "contact_tb": <true/false/null>,
  "occupation_risk": <true/false/null>,
  "hiv_positive": <true/false/null>,
  "cough_phlegm": <true/false/null>,
  "night_sweats": <true/false/null>,
  "loss_appetite": <true/false/null>,
  "swollen_lymph": <true/false/null>
}}

Existing symptoms: {json.dumps(existing)}
Only update fields mentioned in the new message."""

        response = await llm.ainvoke([
            SystemMessage(content=system),
            HumanMessage(content=f"Patient said ({language}): {message}"),
        ])
        text = response.content.strip().replace("```json", "").replace("```", "").strip()
        extracted = json.loads(text)
        merged = dict(existing)
        for k, v in extracted.items():
            if v is not None:
                merged[k] = v
        return merged
    except Exception as e:
        logger.warning("LLM extraction failed (%s) — multilingual NLP fallback", e)
        return _keyword_extract(message, existing, language)


# ─── Multilingual Negation & Keyword Symptom Extraction ───────────────────────
_SYMPTOM_LEXICON = {
    "night_fever": [
        "fever", "night fever", "high temp", "temperature",
        "జ్వరం", "రాత్రి జ్వరం",
        "बुखार", "रात का बुखार", "ताप",
        "காய்ச்சல்", "இரவு காய்ச்சல்",
        "ಜ್ವರ", "ರಾತ್ರಿ ಜ್ವರ"
    ],
    "weight_loss": [
        "weight", "weight loss", "losing weight", "lost weight", "thin",
        "బరువు", "బరువు తగ్గడం", "బరువు తగ్గింది",
        "वजन", "वजन कम", "वजन घट",
        "எடை", "எடை குறைவு", "உடல் மெலிதல்",
        "ತೂಕ", "ತೂಕ ಕಡಿಮೆ", "ತೂಕ ಇಳಿಕೆ", "ತೂಕ ಇಳಿದಿದೆ"
    ],
    "hemoptysis": [
        "blood", "coughing blood", "blood in sputum", "blood in phlegm", "hemoptysis", "haemoptysis",
        "రక్తం", "దగ్గులో రక్తం", "నెత్తురు",
        "खून", "बलगम में खून", "रक्त",
        "இரத்தம்", "கபத்தில் இரத்தம்", "சளியில் இரத்தம்",
        "ರಕ್ತ", "ಕೆಮ್ಮಿನಲ್ಲಿ ರಕ್ತ", "ಕಫದಲ್ಲಿ ರಕ್ತ"
    ],
    "dyspnea": [
        "breath", "shortness of breath", "breathless", "breathing difficulty", "dyspnea",
        "శ్వాస", "శ్వాస ఆడకపోవడం", "ఆయాసం",
        "सांस", "सांस फूलना", "दम फूलना",
        "மூச்சு", "மூச்சுத்திணறல்", "மூச்சு திணறல்",
        "ಉಸಿರು", "ಉಸಿರಾಟ", "ಉಸಿರಾಟದ ತೊಂದರೆ"
    ],
    "chest_pain": [
        "chest pain", "chest", "pain in chest",
        "ఛాతీ", "ఛాతీ నొప్పి",
        "छाती", "सीने में दर्द", "छाती में दर्द",
        "நெஞ்சு", "நெஞ்சு வலி",
        "ಎದೆ", "ಎದೆ ನೋವು"
    ],
    "contact_tb": [
        "contact", "household", "family tb", "contact with tb",
        "టీబీ పరిచయం", "ఇంట్లో టీబీ", "ఇంట్లో",
        "टीबी संपर्क", "घर में टीबी", "घर",
        "குடும்பத்தில் காசநோய்", "காசநோய் தொடர்பு",
        "ಕುಟುಂಬದಲ್ಲಿ ಕ್ಷಯ", "ಟಿಬಿ ಸಂಪರ್ಕ"
    ],
    "occupation_risk": [
        "mine", "mining", "quarry", "dust", "construction",
        "గని", "మైనింగ్", "ధూళి",
        "खदान", "खनन", "धूल",
        "சுரங்கம்", "தூசி",
        "ಗಣಿ", "ಧೂಳು"
    ],
    "hiv_positive": [
        "hiv", "hiv positive", "aids",
        "హెచ్ఐవి",
        "एचआईवी",
        "எச்ஐவி",
        "ಎಚ್ಐವಿ"
    ],
    "cough_phlegm": [
        "phlegm", "sputum", "mucus", "productive cough", "wet cough",
        "కఫం", "తెమడ",
        "बलगम", "कफ",
        "சளி", "கோழை",
        "ಕಫ", "ನೆಗಡಿ"
    ],
    "night_sweats": [
        "night sweat", "sweat", "sweating at night",
        "రాత్రి చెమట", "చెమటలు",
        "रात में पसीना", "पसीना",
        "இரவு வியர்வை", "வியர்வை",
        "ರಾತ್ರಿ ಬೆವರು", "ಬೆವರು"
    ],
    "loss_appetite": [
        "appetite", "loss of appetite", "not eating", "poor appetite",
        "ఆకలి", "ఆకలి లేకపోవడం", "తినడం లేదు",
        "भूख", "भूख न लगना", "भूख कम",
        "பசி", "பசியின்மை", "பசி இல்லை",
        "ಹಸಿವು", "ಹಸಿವು ಇಲ್ಲ", "ಊಟ ಸೇರುತ್ತಿಲ್ಲ"
    ],
    "swollen_lymph": [
        "lymph", "swollen", "lump", "neck lump", "armpit",
        "మెడ గడ్డలు", "గడ్డలు",
        "गले की गांठ", "गांठ", "सूजन",
        "கழுத்து கட்டி", "கட்டி",
        "ಕುತ್ತಿಗೆ ಗಡ್ಡೆ", "ಗಡ್ಡೆ"
    ]
}

_COUGH_KEYWORDS = ["cough", "దగ్గు", "खांसी", "இருமல்", "ಕೆಮ್ಮು"]

_NEGATION_TERMS = [
    # English
    "no", "not", "dont", "don't", "doesnt", "doesn't", "didnt", "didn't",
    "havent", "haven't", "without", "never", "denies", "none", "neither",
    # Telugu
    "లేదు", "కాదు", "లేవు", "పడలేదు", "రాలేదు", "తగ్గలేదు", "రావడం లేదు",
    # Hindi
    "नहीं", "नही", "ना", "बिना", "नहीं है", "नहीं आया",
    # Tamil
    "இல்லை", "இல்ல", "வரவில்லை", "இல்லாமல்",
    # Kannada
    "ಇಲ್ಲ", "ಬಂದಿಲ್ಲ", "ಆಗಿಲ್ಲ", "ಕಡಿಮೆ ಆಗಿಲ್ಲ", "ಇಲ್ಲವೇ ಇಲ್ಲ"
]


def _is_negated_in_clause(clause: str, match_pos: int, match_len: int) -> bool:
    start = max(0, match_pos - 40)
    end = min(len(clause), match_pos + match_len + 40)
    window = clause[start:end].lower()
    for neg in _NEGATION_TERMS:
        if neg in window:
            return True
    return False


from app.nlp.dialogue import extract_symptoms_from_speech, DynamicDialogueManager, parse_direct_answer

def _is_truthy(v) -> Optional[bool]:
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    s = str(v).strip().lower()
    if s in ("yes", "true", "1", "y", "positive", "present"):
        return True
    if s in ("no", "false", "0", "n", "negative", "absent"):
        return False
    return None


def normalize_symptoms(symptoms: Optional[dict]) -> dict:
    """
    Canonicalize both PatientQuestionsPage camelCase answers and dialogue/API snake_case
    symptom dicts into the 13-feature XGBoost schema.
    """
    src = dict(symptoms or {})
    out: Dict[str, Any] = {}

    def _pick(*keys) -> Optional[bool]:
        saw_false = False
        for k in keys:
            if k in src:
                val = _is_truthy(src[k])
                if val is True:
                    return True
                if val is False:
                    saw_false = True
        return False if saw_false else None

    mapping = {
        "night_fever":     ("night_fever", "fever"),
        "weight_loss":     ("weight_loss", "weightLoss"),
        "hemoptysis":      ("hemoptysis", "coughingBlood", "sputumBlood", "coughing_blood", "sputum_blood"),
        "dyspnea":         ("dyspnea", "shortnessBreath", "shortness_breath"),
        "chest_pain":      ("chest_pain", "chestPain"),
        "contact_tb":      ("contact_tb", "contactTb"),
        "occupation_risk": ("occupation_risk", "occupationRisk"),
        "hiv_positive":    ("hiv_positive", "hivPositive"),
        "cough_phlegm":    ("cough_phlegm", "coughPhlegm"),
        "night_sweats":    ("night_sweats", "nightSweats"),
        "loss_appetite":   ("loss_appetite", "lossAppetite"),
        "swollen_lymph":   ("swollen_lymph", "swollenLymph", "lumpsArmpitsNeck"),
    }

    for canon, keys in mapping.items():
        val = _pick(*keys)
        if val is not None:
            out[canon] = val

    # Handle cough_weeks from numeric, qualitative, or camelCase questionnaire keys
    cw = src.get("cough_weeks") if "cough_weeks" in src else src.get("coughWeeks")
    if cw is not None and cw != "":
        out["cough_weeks"] = cw
    elif out.get("cough_phlegm") is True:
        # Productive cough reported on form without explicit duration: use presumptive 2w threshold
        out["cough_weeks"] = 2
    elif out.get("cough_phlegm") is False:
        out["cough_weeks"] = 0

    return out


def _keyword_extract(message: str, existing: dict, language: str = "English") -> dict:
    updated = extract_symptoms_from_speech(message, existing, language)
    # Additional clause check for Tamil / Kannada / fallback transliterations
    clauses = re.split(r"[,;\.\n!\?]|(?:\b(?:but|however|and|while)\b)", message or "", flags=re.IGNORECASE)
    for clause in clauses:
        cl = clause.lower().strip()
        if not cl:
            continue
        for kw in _COUGH_KEYWORDS:
            pos = cl.find(kw.lower())
            if pos != -1:
                if _is_negated_in_clause(cl, pos, len(kw)):
                    updated["cough_weeks"] = 0
                elif updated.get("cough_weeks") is None:
                    updated["cough_weeks"] = "mentioned_unknown_duration"
                break
        for sym_key, terms in _SYMPTOM_LEXICON.items():
            if sym_key in updated and updated[sym_key] is not None:
                continue
            for term in terms:
                pos = cl.find(term.lower())
                if pos != -1:
                    updated[sym_key] = not _is_negated_in_clause(cl, pos, len(term))
                    break
    return updated


# ─── Risk Scorer & SHAP Explainability ────────────────────────────────────────
def _safe_cough_weeks(v) -> float:
    """Safely convert numeric or qualitative cough duration values to weeks."""
    if v is None or v is False:
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if v == "mentioned_unknown_duration":
        return 1.5
    s = str(v).strip()
    digits = "".join(ch for ch in s if ch.isdigit() or ch == ".")
    try:
        return float(digits) if digits else 0.0
    except ValueError:
        return 0.0


def symptom_dict_to_vector(symptoms: dict) -> list:
    """Convert symptom dict → ordered 13-feature vector for XGBoost inference."""
    norm = normalize_symptoms(symptoms)
    def _bool(v):
        if v is True or v == "yes" or v == 1:
            return 1.0
        return 0.0

    return [
        _safe_cough_weeks(norm.get("cough_weeks")),
        _bool(norm.get("night_fever")),
        _bool(norm.get("weight_loss")),
        _bool(norm.get("hemoptysis")),
        _bool(norm.get("dyspnea")),
        _bool(norm.get("chest_pain")),
        _bool(norm.get("contact_tb")),
        _bool(norm.get("occupation_risk")),
        _bool(norm.get("hiv_positive")),
        _bool(norm.get("cough_phlegm")),
        _bool(norm.get("night_sweats")),
        _bool(norm.get("loss_appetite")),
        _bool(norm.get("swollen_lymph")),
    ]


def compute_shap_explanation(symptoms: dict) -> dict:
    """
    Compute per-feature SHAP contributions using shap.TreeExplainer on the trained XGBoost model.
    Returns base_value, sorted feature contributions, and attribution method.
    """
    norm = normalize_symptoms(symptoms)
    vector = symptom_dict_to_vector(norm)

    if _ml_loaded and _xgb_model is not None and SHAP_AVAILABLE:
        try:
            global _shap_explainer
            if _shap_explainer is None:
                _shap_explainer = shap.TreeExplainer(_xgb_model)

            X = np.array([vector], dtype=np.float32)
            X_scaled = _xgb_scaler.transform(X) if _xgb_scaler is not None else X
            raw_shap = _shap_explainer.shap_values(X_scaled)

            if isinstance(raw_shap, list):
                sv = np.asarray(raw_shap[1] if len(raw_shap) > 1 else raw_shap[0])[0]
            else:
                arr = np.asarray(raw_shap)
                if arr.ndim == 3:
                    sv = arr[0, :, 1]
                elif arr.ndim == 2:
                    sv = arr[0]
                else:
                    sv = arr.flatten()

            ev = _shap_explainer.expected_value
            if isinstance(ev, (list, np.ndarray)):
                ev_arr = np.asarray(ev).flatten()
                base_val = float(ev_arr[1] if len(ev_arr) > 1 else ev_arr[0])
            else:
                base_val = float(ev)

            total_abs = float(np.sum(np.abs(sv))) or 1.0
            contributions = []
            for idx, feat in enumerate(_feature_cols):
                val = vector[idx] if idx < len(vector) else 0.0
                s_val = float(sv[idx]) if idx < len(sv) else 0.0
                contributions.append({
                    "feature": feat,
                    "label": FEATURE_LABELS.get(feat, feat),
                    "value": val,
                    "present": bool(val > 0),
                    "shap_value": round(s_val, 4),
                    "abs_shap": round(abs(s_val), 4),
                    "contribution_pct": round(abs(s_val) / total_abs * 100.0, 1),
                    "direction": "increases_risk" if s_val > 0.001 else ("reduces_risk" if s_val < -0.001 else "neutral"),
                })

            contributions.sort(key=lambda c: c["abs_shap"], reverse=True)
            return {
                "method": "shap.TreeExplainer",
                "base_value": round(base_val, 4),
                "contributions": contributions,
            }
        except Exception as e:
            logger.warning(f"[SHAP] TreeExplainer calculation failed: {e}")

    # Deterministic fallback when SHAP or model is unavailable
    fallback_weights = [0.28, 0.14, 0.12, 0.25, 0.08, 0.06, 0.15, 0.09, 0.18, 0.05, 0.08, 0.06, 0.10]
    contributions = []
    raw_scores = []
    for idx, feat in enumerate(_feature_cols):
        val = vector[idx] if idx < len(vector) else 0.0
        w = fallback_weights[idx] if idx < len(fallback_weights) else 0.05
        signed = (min(val / 4.0, 2.0) * w) if val > 0 else (-0.35 * w)
        raw_scores.append(signed)
    total_abs = sum(abs(x) for x in raw_scores) or 1.0
    for idx, feat in enumerate(_feature_cols):
        val = vector[idx] if idx < len(vector) else 0.0
        s_val = raw_scores[idx]
        contributions.append({
            "feature": feat,
            "label": FEATURE_LABELS.get(feat, feat),
            "value": val,
            "present": bool(val > 0),
            "shap_value": round(s_val, 4),
            "abs_shap": round(abs(s_val), 4),
            "contribution_pct": round(abs(s_val) / total_abs * 100.0, 1),
            "direction": "increases_risk" if s_val > 0 else "reduces_risk",
        })
    contributions.sort(key=lambda c: c["abs_shap"], reverse=True)
    return {
        "method": "rule-weight-fallback",
        "base_value": 0.0,
        "contributions": contributions,
    }


def compute_risk_score_detailed(symptoms: dict) -> dict:
    """
    Full TB triage risk inference + real probability confidence + TreeExplainer SHAP.
    """
    global _xgb_model, _xgb_scaler, _ml_loaded
    norm = normalize_symptoms(symptoms)

    if _ml_loaded and _xgb_model is not None:
        try:
            vector = symptom_dict_to_vector(norm)
            X = np.array([vector], dtype=np.float32)
            if _xgb_scaler is not None:
                X = _xgb_scaler.transform(X)
            proba = float(_xgb_model.predict_proba(X)[0][1])
            pct = round(proba * 100, 1)
            confidence = round(max(proba, 1.0 - proba), 4)

            if norm.get("hemoptysis"):
                priority = "P1"
            elif pct >= 65:
                priority = "P1"
            elif pct >= 42:
                priority = "P2"
            elif pct >= 22:
                priority = "P3"
            else:
                priority = "P4"

            shap_info = compute_shap_explanation(norm)
            logger.info(f"[ML] XGBoost risk: {pct}% (conf {confidence:.2%}) → {priority}")
            return {
                "risk_score": pct,
                "probability": round(proba, 4),
                "confidence": confidence,
                "priority": priority,
                "ml_model": "XGBoost (13-feature synthetic WHO-criteria classifier)",
                "normalized_symptoms": norm,
                "shap": shap_info,
            }
        except Exception as e:
            logger.warning(f"[ML] XGBoost inference failed: {e} — falling back to weighted rules")

    weights = {
        "cough_weeks":      lambda v: min(_safe_cough_weeks(v) / 8.0, 1.0) * 2.0 if _safe_cough_weeks(v) > 0 else 0,
        "night_fever":      lambda v: 1.8 if v else 0,
        "weight_loss":      lambda v: 1.5 if v else 0,
        "hemoptysis":       lambda v: 3.0 if v else 0,
        "dyspnea":          lambda v: 1.0 if v else 0,
        "chest_pain":       lambda v: 0.8 if v else 0,
        "contact_tb":       lambda v: 2.0 if v else 0,
        "occupation_risk":  lambda v: 1.2 if v else 0,
        "hiv_positive":     lambda v: 2.5 if v else 0,
        "cough_phlegm":     lambda v: 0.6 if v else 0,
        "night_sweats":     lambda v: 1.0 if v else 0,
        "loss_appetite":    lambda v: 0.8 if v else 0,
        "swollen_lymph":    lambda v: 1.2 if v else 0,
    }
    score = sum(fn(norm.get(k)) for k, fn in weights.items())
    max_score = 17.4
    proba = min(score / max_score, 1.0)
    pct = round(proba * 100, 1)
    confidence = round(max(proba, 1.0 - proba), 4)

    if norm.get("hemoptysis") or pct >= 60:
        priority = "P1"
    elif pct >= 40:
        priority = "P2"
    elif pct >= 22:
        priority = "P3"
    else:
        priority = "P4"

    return {
        "risk_score": pct,
        "probability": round(proba, 4),
        "confidence": confidence,
        "priority": priority,
        "ml_model": "Weighted Clinical Rules Fallback",
        "normalized_symptoms": norm,
        "shap": compute_shap_explanation(norm),
    }


def compute_risk_score(symptoms: dict) -> tuple:
    """
    Backwards-compatible wrapper returning (risk_percentage: float, priority: str).
    Priority: P1 (Critical) > P2 (High) > P3 (Moderate) > P4 (Low)
    """
    res = compute_risk_score_detailed(symptoms)
    return res["risk_score"], res["priority"]


# ─── DOTS Agent ────────────────────────────────────────────────────────────────
class DOTSAgent:
    """
    AI agent replacing ASHA worker for DOTS adherence tracking.
    Capabilities:
      - Daily IVR/WhatsApp check-in to confirm pill taken
      - Missed dose detection and escalation
      - Side effect monitoring
      - Adherence prediction (who will miss tomorrow?)
      - Auto-schedule home visits when 3+ doses missed
    """

    def __init__(self):
        self.adherence_threshold = 0.70

    def predict_missed_dose(self, patient_history: list) -> float:
        """Predict probability of missing tomorrow's dose (recency-weighted)."""
        if not patient_history:
            return 0.3
        recent = patient_history[-7:]
        missed = sum(1 for d in recent if not d.get("taken", True))
        return missed / len(recent)

    def should_escalate(self, consecutive_missed: int, adherence_pct: float) -> bool:
        return consecutive_missed >= 3 or adherence_pct < 0.5

    def get_escalation_message(self, patient_name: str, consecutive_missed: int) -> str:
        return (
            f"🚨 DOTS Alert: {patient_name} has missed {consecutive_missed} consecutive doses. "
            f"Immediate follow-up required. AI ASHA agent has sent WhatsApp reminder."
        )

    def generate_reminder_message(self, patient_name: str, language: str, day: int) -> str:
        templates = {
            "Telugu":  f"నమస్కారం {patient_name}! మీ TB మాత్ర తీసుకున్నారా? (రోజు {day}) ✅ అవును కోసం 1 నొక్కండి",
            "Hindi":   f"नमस्ते {patient_name}! क्या आपने TB की दवाई ली? (दिन {day}) ✅ हाँ के लिए 1 दबाएं",
            "Tamil":   f"வணக்கம் {patient_name}! TB மாத்திரை எடுத்தீர்களா? (நாள் {day}) ✅ ஆமாம் என்றால் 1 அழுத்தவும்",
            "Kannada": f"ನಮಸ್ಕಾರ {patient_name}! TB ಮಾತ್ರೆ ತೆಗೆದುಕೊಂಡಿದ್ದೀರಾ? (ದಿನ {day}) ✅ ಹೌದು ಎಂದರೆ 1 ಒತ್ತಿ",
            "English": f"Hello {patient_name}! Did you take your TB medicine today? (Day {day}) Press 1 for Yes.",
        }
        return templates.get(language, templates["English"])

    def compute_adherence_stats(self, checkins: list) -> dict:
        """Compute real adherence stats from checkin records."""
        if not checkins:
            return {"pct": 0, "taken": 0, "missed": 0, "consecutive_missed": 0}

        taken    = sum(1 for c in checkins if c.get("taken"))
        missed   = len(checkins) - taken
        pct      = round((taken / len(checkins)) * 100) if checkins else 0

        # Count current consecutive misses (from most recent)
        consecutive_missed = 0
        for c in sorted(checkins, key=lambda x: x.get("date", ""), reverse=True):
            if not c.get("taken"):
                consecutive_missed += 1
            else:
                break

        return {
            "pct": pct,
            "taken": taken,
            "missed": missed,
            "consecutive_missed": consecutive_missed,
        }


# ─── Main Agent Runner ─────────────────────────────────────────────────────────
async def run_triage_agent(
    session_id:  str,
    language:    str,
    message:     str,
    state_dict:  dict,
) -> dict:
    """
    Main entry point for dynamic triage.
    Extracts symptoms from speech, detects negations, tracks answered targets,
    and dynamically asks only contextually relevant follow-up questions.
    """
    symptoms = dict(state_dict.get("symptoms", {}))
    asked_targets = list(state_dict.get("asked_targets", []))
    current_target = state_dict.get("current_target")
    rounds = state_dict.get("rounds", 0)

    # Initial start
    if message == "__START__":
        initial_greetings = {
            "English": "Hello! I am LungLens AI, your health assistant. Please describe how you are feeling and what symptoms you have been experiencing.",
            "Telugu": "నమస్కారం! నేను LungLens AI, మీ ఆరోగ్య సహాయకుడిని. మీకు ఎలాంటి ఆరోగ్య సమస్యలు లేదా లక్షణాలు ఉన్నాయో దయచేసి చెప్పండి.",
            "Hindi": "नमस्ते! मैं LungLens AI, आपका स्वास्थ्य सहायक हूं। कृपया बताएं कि आप कैसा महसूस कर रहे हैं और आपको क्या लक्षण हैं।",
            "Tamil": "வணக்கம்! நான் LungLens AI. உங்களுக்கு என்ன அறிகுறிகள் அல்லது உடல்நலப் பிரச்சனைகள் உள்ளன என்பதை கூறுங்கள்.",
            "Kannada": "ನಮಸ್ಕಾರ! ನಾನು LungLens AI. ನಿಮಗೆ ಯಾವ ಲಕ್ಷಣಗಳು ಅಥವಾ ಆರೋಗ್ಯ ಸಮಸ್ಯೆಗಳಿವೆ ಎಂದು ದಯವಿಟ್ಟು ತಿಳಿಸಿ.",
        }
        greeting = initial_greetings.get(language, initial_greetings["English"])
        rag_intro = get_rag_context("TB screening cough fever initial intake guidelines", k=1)
        return {
            "reply":       greeting,
            "reply_local": greeting,
            "audio_b64":   "",
            "rag_context": rag_intro,
            "triage_state": {
                "symptoms":       {},
                "asked_targets":  ["initial"],
                "current_target": None,
                "rounds":         0,
                "questionIndex":  0,
                "done":           False,
                "ml_model":       "XGBoost" if _ml_loaded else "weighted-rules",
            },
        }

    # If answering a specific targeted question (e.g. Avunu, Ledhu, Yes, No)
    if current_target:
        val, is_clear = parse_direct_answer(message, current_target, language)
        if is_clear and val is not None:
            symptoms[current_target] = val

    # Retrieve relevant WHO/NTEP guideline snippet via FAISS RAG
    active_keys = [k for k, v in symptoms.items() if v is True or (isinstance(v, (int, float)) and v > 0)]
    rag_query = f"{message} {' '.join(active_keys)}".strip()
    rag_context = get_rag_context(rag_query, k=2)

    # Extract symptoms using Claude (when API key configured) + multilingual clause-negation NLP
    api_key, _ = _get_anthropic_api_key()
    if api_key and LANGGRAPH_AVAILABLE:
        symptoms = await llm_extract_symptoms(message, symptoms, rag_context=rag_context, language=language)
    else:
        symptoms = _keyword_extract(message, symptoms, language)
    rounds += 1

    # Check if session has collected sufficient clinical information
    is_done = DynamicDialogueManager.should_terminate(symptoms, rounds, asked_targets)
    next_q_info = None if is_done else DynamicDialogueManager.select_next_question(symptoms, asked_targets, language)

    if is_done or not next_q_info:
        detailed = compute_risk_score_detailed(symptoms)
        risk_pct = detailed["risk_score"]
        priority = detailed["priority"]

        reply_map = {
            "P1": (
                f"⚠️ Based on your symptoms, you have been assigned **{priority} — CRITICAL** priority "
                f"({risk_pct:.0f}% TB risk). Please see the doctor immediately. "
                f"A sputum smear / GeneXpert test and chest X-ray will be arranged urgently."
            ),
            "P2": (
                f"Based on your symptoms, you have **{priority} — HIGH** priority ({risk_pct:.0f}% TB risk). "
                f"You will be seen shortly. Sputum / diagnostic testing will be arranged."
            ),
            "P3": (
                f"You have **{priority} — MODERATE** risk ({risk_pct:.0f}%). "
                f"Please register at the front desk for clinical evaluation and sputum testing."
            ),
            "P4": (
                f"You have **{priority} — LOW** risk ({risk_pct:.0f}%). "
                f"Please register for a routine check-up and continue monitoring symptoms."
            ),
        }
        reply = reply_map.get(priority, reply_map["P4"])

        return {
            "reply":       reply,
            "reply_local": reply,
            "audio_b64":   "",
            "rag_context": rag_context,
            "triage_state": {
                "symptoms":       detailed["normalized_symptoms"] or symptoms,
                "asked_targets":  asked_targets,
                "current_target": None,
                "rounds":         rounds,
                "questionIndex":  rounds,
                "done":           True,
                "riskScore":      risk_pct,
                "priority":       priority,
                "confidence":     detailed["confidence"],
                "ml_model":       detailed["ml_model"],
                "shap_values":    detailed["shap"]["contributions"],
            },
        }

    # Next dynamic follow-up question
    q_key = next_q_info["key"]
    q_target = next_q_info["target"]
    q_text = next_q_info["text"]

    new_asked = list(asked_targets)
    new_asked.append(q_key)

    return {
        "reply":       q_text,
        "reply_local": q_text,
        "audio_b64":   "",
        "rag_context": rag_context,
        "triage_state": {
            "symptoms":       symptoms,
            "asked_targets":  new_asked,
            "current_target": q_target,
            "rounds":         rounds,
            "questionIndex":  rounds,
            "done":           False,
            "ml_model":       "XGBoost" if _ml_loaded else "weighted-rules",
        },
    }