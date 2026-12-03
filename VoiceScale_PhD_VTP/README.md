# LungLens — Dual-Tier AI Pulmonary TB Triage & Diagnostic Platform

AI-powered multilingual TB screening, SHAP explainability, L2 multimodal diagnostics, and DOTS adherence platform for Primary Health Centres.
**Unified Frontend + L1/L2 Backends · 4 roles · Full-stack React + TypeScript + FastAPI + MongoDB**

---

## Quick Start

### Unified Startup
```powershell
# Windows PowerShell (starts ports: 8000, 8001, 5000)
.\start_all.ps1
```
```bash
# Linux / macOS
./start_all.sh
```

| Service | Port | URL |
|---|---|---|
| L1 Backend (Main FastAPI + `/api/v1/l2/*`) | `8000` | `http://localhost:8000/api/v1/docs` |
| L2 Backend (Standalone Diagnostics API) | `8001` | `http://localhost:8001/docs` |
| Unified Frontend (Patient / Doctor / ASHA / Admin / L2 Detection) | `5000` | `http://localhost:5000` |

### Manual Startup
```bash
# 1. L1 Backend
cd backend && pip install -r requirements.txt && uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 2. L2 Backend (standalone diagnostics microservice)
cd L2-TbDetection/backend && pip install -r requirements.txt && uvicorn app:app --host 0.0.0.0 --port 8001 --reload

# 3. Unified Frontend (includes Patient L2 TB Detection at /patient/l2-detection)
cd frontend && npm install && npm run dev -- --port 5000
```

### Seeded Demo Credentials
- **Patient:** `patient@lunglens.in` / `patient123`
- **Doctor:** `doctor@lunglens.in` / `doctor123`
- **ASHA Worker:** `asha@lunglens.in` / `asha123`
- **Admin:** `admin@lunglens.in` / `admin123`

### Colab GPU Voice Service (Optional)
Open `backend/voice/VoiceCare_PHC.ipynb` (or follow `backend/voice/voicecare_colab_api.py`) in Google Colab, set `NGROK_AUTH_TOKEN` via environment/secret (never hardcoded), run all cells, and copy the ngrok URL into `VOICE_API_URL` in `backend/.env`.

---

## Environment Variables

```bash
cp backend/.env.example backend/.env
```

Edit `backend/.env` with `MONGODB_URL`, `MONGODB_DB_NAME=lunglens`, `JWT_SECRET_KEY`, optional `ANTHROPIC_API_KEY`, `VOICE_API_URL`, `NGROK_AUTH_TOKEN`, `WEB3_*`, `ABDM_*`, and `TWILIO_*`.

---

## Architecture

```mermaid
graph TD
    subgraph Frontend["Frontend — React 18 + Vite (port 5000)"]
        A[Landing Page] --> B[Login / Signup]
        B --> C{Role}
        C --> P[Patient Portal - 8 pages]
        C --> D[Doctor Portal - 9 pages]
        C --> AS[ASHA Portal - 5 pages]
        C --> AD[Admin Portal - 6 pages]
    end

    subgraph Auth["Auth Layer"]
        RG[RouteGuard - JWT + Role Check]
        RC[AuthContext]
    end

    subgraph Backend["Backend — FastAPI (port 8000)"]
        GW[API Gateway /api/v1/*]
        subgraph Routes["Role Routes"]
            R1["/patient/*"]
            R2["/doctor/*"]
            R3["/asha/*"]
            R4["/admin/*"]
        end
        AI[AI Triage Engine - SHAP + TB Model]
        AG[LangGraph ASHA Agent]
        RAG[RAG Chat - FAISS + Sentence Transformers]
        GW --> R1 & R2 & R3 & R4
        R2 --> AI
        R3 --> AG
    end

    subgraph Data["Data Layer"]
        MG[(MongoDB - lunglens db)]
        COL1[users]
        COL2[patient_records]
        COL3[dots_checkins]
        COL4[asha_visits]
        MG --> COL1 & COL2 & COL3 & COL4
    end

    subgraph L2["L2 TB Detection (separate service)"]
        XR[DenseNet-121 X-ray]
        BT[XGBoost Blood Test]
        LT[GeneXpert Rule Logic]
        FU[Weighted Fusion]
        XR & BT & LT --> FU
    end

    subgraph Voice["Voice Service (Colab / ngrok)"]
        WH[Whisper STT]
    end

    Frontend -->|REST / JSON| Auth
    Auth --> Backend
    Backend --> Data
    Backend -->|proxy| Voice
    R2 --> L2
```

---

## Roles

| Role | Route | Pages | Device |
|------|-------|-------|--------|
| Patient | `/patient/*` | 8 | Desktop + Mobile |
| PHC Doctor | `/doctor/*` | 9 | Desktop + Tablet |
| ASHA Worker | `/asha/*` | 5 | Mobile-first |
| Admin (NHM) | `/admin/*` | 6 | Desktop |

---

## Features

- **Voice-first symptom intake** — patients speak in their local language; Whisper STT transcribes and LangGraph structures the data
- **TB risk prediction** — XGBoost model with SHAP explainability scores each patient consultation
- **L2 TB Detection module** — DenseNet-121 chest X-ray analysis fused with XGBoost blood-test inference and rule-based GeneXpert lab logic
- **DOTS adherence tracking** — daily pill check-in logs and ASHA visit records
- **JWT authentication** — bcrypt password hashing and role-based route guards
- **ABDM FHIR R4 alignment** — data models designed for India's Ayushman Bharat Digital Mission
- **Multi-language support** — `LanguageContext` with `translations.ts` covering regional languages
- **RAG chat assistant** — FAISS vector store + Sentence Transformers for document-grounded Q&A

---

## Project Structure

```
LungLens/ (active codebase under VoiceScale_PhD_VTP/)
├── frontend/                        # React 18 + Vite + TypeScript
│   └── src/
│       ├── api/client.ts            # Axios API client
│       ├── contexts/                # Auth, Language, Theme
│       ├── hooks/useVoiceProcess.ts # Voice capture hook
│       ├── components/              # RouteGuard, ModalProvider, etc.
│       └── pages/
│           ├── patient/             # 8 patient pages
│           ├── doctor/              # Doctor portal
│           ├── asha/                # ASHA worker portal
│           └── admin/               # Admin portal
│
├── backend/                         # FastAPI + Motor + MongoDB
│   ├── app/
│   │   ├── main.py                  # App entry, CORS, router registration
│   │   ├── api/                     # Route handlers per role
│   │   │   ├── auth.py
│   │   │   ├── patient.py
│   │   │   ├── doctor.py
│   │   │   ├── asha.py
│   │   │   ├── admin.py
│   │   │   ├── voice.py
│   │   │   └── chat.py
│   │   ├── agents/asha_agent.py     # LangGraph agent
│   │   ├── core/config.py           # Pydantic settings
│   │   └── db/
│   │       ├── database.py          # Motor connection + indexes
│   │       └── models.py            # Pydantic request/response models
│   ├── ml/
│   │   ├── tb_risk_model.json       # XGBoost model
│   │   ├── tb_scaler.pkl            # Feature scaler
│   │   └── train_tb_model.py        # Training script
│   ├── services/                # blockchain.py, abdm_fhir.py, notifications.py
│   ├── audio/cough_classifier.py # Spectral/MFCC cough signal screening
│   ├── contracts/               # LungLensRecordRegistry.sol
│   ├── voice/
│   │   └── voicecare_colab_api.py   # Whisper STT + IndicTrans2 + gTTS Colab reference
│   └── requirements.txt
│
└── L2-TbDetection/                  # L2 ML weights & standalone diagnostics API (UI integrated in frontend/:5000)
    └── backend/
        ├── app.py                   # FastAPI entry (:8001)
        ├── chest_xray/              # DenseNet-121 model + inference
        ├── blood_test/              # XGBoost model + inference
        ├── lab_test/logic.py        # GeneXpert rule engine
        └── fusion/combine.py        # Weighted multi-modal fusion
```

---

## API Overview

All routes are prefixed with `/api/v1`.

| Group | Prefix | Description |
|-------|--------|-------------|
| Auth | `/auth` | Signup, login, password change, profile |
| Patient | `/patient` | Records, history, predictions, voice intake |
| Doctor | `/doctor` | Patient queue, consultation notes, SHAP results |
| ASHA Worker | `/asha` | Visit logs, DOTS check-ins, patient list |
| Admin | `/admin` | User management, analytics, NHM reporting |
| Voice | `/voice` | Whisper STT + IndicTrans2 + gTTS proxy to Colab service |
| Chat | `/chat` | Unified `asha_agent` + FAISS RAG + optional Claude chat triage |
| Blockchain | `/blockchain` | Ethereum / Web3 non-PII SHA-256 record hash anchoring & verify |
| ABDM FHIR | `/abdm` | ABHA linking & HL7 FHIR R4 Bundle export |
| Notifications | `/notifications` | Twilio WhatsApp / SMS reminders & audit log |
| Cough Audio | `/audio` | Experimental spectral/MFCC cough signal analysis |

Full interactive docs: `http://localhost:8000/api/v1/docs`

---

## ML Models & Clinical Data Boundaries

> **Important Research & Validation Notice:** The bundled L1 XGBoost (`tb_risk_model.json`), L2 Blood XGBoost (`xgb_tb.pkl`), L2 Chest X-ray DenseNet-121 (`densenet121_tb.pth`), and experimental cough acoustic pipeline are **prototype / synthetic-data models**. They are **not clinically validated diagnostic devices** and must be re-trained and calibrated on IRB-approved, de-identified clinical cohorts (e.g., NIH Montgomery/Shenzhen CXR, TBX11K, institutional NTEP records) before any clinical deployment.

### TB Risk Model (L1 — main backend)

- **Algorithm:** XGBoost (13 clinical indicators) with `shap.TreeExplainer` attributions
- **Input:** Structured symptom features from multilingual chat/voice/questionnaire intake
- **Output:** Risk probability, priority (`P1`–`P4`), real confidence, and per-feature SHAP contributions
- **Files:** `backend/ml/tb_risk_model.json`, `backend/ml/tb_scaler.pkl`

### L2 TB Detection (multi-modal fusion)

| Module | Model | Input |
|--------|-------|-------|
| Chest X-ray | DenseNet-121 (`train.py` supports `TB/` + `Normal/` cohorts) | JPEG/PNG image |
| Blood test | XGBoost Pipeline (`retrain_blood_model.py` / `blood_test/train.py`) | Hemoglobin, WBC, ESR, CRP |
| Lab test | Rule-based logic | GeneXpert result codes |
| Fusion | Weighted average (0.50 Lab / 0.30 CXR / 0.20 Blood) | All available modalities |

---

## Security

- **Authentication:** JWT tokens via `python-jose`
- **Passwords:** bcrypt hashing via `passlib`
- **Authorisation:** Role-based access control on both frontend (`RouteGuard`) and backend (dependency injection per router)
- **CORS:** Strict origin allowlist; configurable via `CORS_ORIGINS` env variable

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | React 18, TypeScript, Vite, Bootstrap Icons |
| Backend | FastAPI 0.115, Python 3.10+, Uvicorn |
| Database | MongoDB Atlas, Motor (async driver) |
| Auth | JWT (python-jose), bcrypt (passlib) |
| ML — Risk | XGBoost 2.1, scikit-learn 1.6, SHAP |
| ML — Imaging | PyTorch, DenseNet-121 |
| AI Agents | LangGraph, LangChain, Anthropic Claude |
| Voice STT | OpenAI Whisper |
| RAG | FAISS, Sentence Transformers |
| Scheduling | APScheduler |

---

## Deployment Notes

- Set `CORS_ORIGINS` to your production frontend URL in the server environment.
- The voice service requires a running Colab session with a public ngrok URL; for production, consider hosting Whisper on a dedicated GPU instance.
- MongoDB Atlas free tier (M0) is sufficient for development; upgrade to M10+ for production workloads.
- The L2 detection service can be deployed independently behind a reverse proxy.

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

© 2026 LungLens · Whisper STT · FAISS RAG · XGBoost + SHAP · DenseNet-121 · FHIR R4 · Web3 Integrity · IIIT Sri City
