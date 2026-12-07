# LungLens

**AI-Powered Multilingual Voice & Multimodal Pulmonary Tuberculosis (TB) Triage and Diagnostic Platform for Primary Health Centres (PHCs)**

LungLens is a full-stack clinical decision-support and screening ecosystem developed as a B.Tech Project (BTP) at the **Indian Institute of Information Technology Sri City (IIIT Sri City)**. It unifies multilingual Tier-1 (L1) primary TB symptom screening, explainable ML risk scoring, guideline-grounded RAG assistance, ASHA/DOTS treatment adherence tracking, and Tier-2 (L2) multimodal diagnostics inside a single unified web portal.

> **Research & Clinical Validation Notice:** The bundled ML/DL weights (`tb_risk_model.json`, `xgb_tb.pkl`, `densenet121_tb.pth`) and the experimental cough acoustic signal analyzer (`cough_classifier.py`) are research prototypes trained on synthetic data / signal-processing heuristics. They are **not clinically validated medical devices** and must be retrained and calibrated on IRB-approved, de-identified clinical cohorts before any clinical deployment.

---

## Repository Structure

```text
LungLens/
├── README.md                                 # Project overview (this file)
├── .gitignore                                # Repository ignore rules
├── .gitattributes                            # Git LFS tracking (*.mp4)
├── lunglens_code/                            # Full-stack application & ML/NLP codebase
│   ├── start_all.ps1                         # Unified 3-service launcher (Windows PowerShell)
│   ├── start_all.sh                          # Unified 3-service launcher (Linux / macOS)
│   ├── test_e2e_verification.py              # End-to-end NLP, dialogue & XGBoost verification script
│   ├── README.md                             # Codebase technical guide
│   ├── FINAL_PROJECT_REPORT.md               # Comprehensive technical project report
│   ├── REPLICATION_REPORT.md                 # System replication report
│   ├── VALIDATION_REPORT.md                  # Deep technical validation report
│   ├── LICENSE                               # MIT License
│   ├── frontend/                             # Unified React 18 + TypeScript + Vite + Redux Toolkit UI (:5000)
│   ├── backend/                              # Primary L1 FastAPI backend, NLP, RAG, XGBoost+SHAP, integrations (:8000)
│   └── L2-TbDetection/                       # L2 Multimodal Diagnostics (DenseNet-121 CXR, Blood XGBoost, GeneXpert, Fusion) (:8001)
└── lunglens_submission/                      # BTP evaluation deliverables & visual evidence
    ├── Technical_Verification_Summary.md     # Quantitative & architectural audit summary
    ├── Updated_Evaluation_Presentation.pptx  # Final 9-slide presentation deck
    ├── Updated_Evaluation_Presentation.mp4   # Recorded presentation walkthrough (Git LFS)
    ├── Updated_Evaluation_Report.pdf         # Final formatted evaluation report
    └── Implementation_Evidence/              # 8 verification figures (fig1–fig8)
```

---

## System Architecture

```mermaid
flowchart TD
    subgraph UI["Unified Web Portal — React 18 + TypeScript + Redux Toolkit (:5000)"]
        LP["Landing & Role Auth (JWT)"]
        PP["Patient Portal (/patient/*) — Intake, Voice, Chat, L2 Detection, PDF History"]
        DP["Doctor Portal (/doctor/*) — Queue, SHAP Explanations, Referrals, Trace"]
        AP["ASHA Portal (/asha/*) — Roster, DOTS Check-ins, Home Visit Vitals"]
        ADP["Admin Portal (/admin/*) — Overview, Map, Audit Log, User Management"]
        LP --> PP & DP & AP & ADP
    end

    subgraph L1["Primary L1 FastAPI Service (:8000 /api/v1/*)"]
        AUTH["Auth & RBAC (JWT + bcrypt)"]
        AGENT["ASHA Triage Agent (asha_agent.py)"]
        NLP["Multilingual NLP & Dynamic Dialogue (lexicon.py, dialogue.py)"]
        RAG["FAISS + SentenceTransformers RAG (WHO / NTEP Guidelines)"]
        XGB["XGBoost Risk Classifier + SHAP TreeExplainer (13 features)"]
        COUGH["Cough Acoustic Analyzer (MFCC / Spectral Heuristics)"]
        INT["Integrations: ABDM FHIR R4 · Ethereum Web3 · Twilio"]
        VOICE["Colab Voice Proxy (/api/v1/voice/*)"]
        L2M["Mounted L2 Router (/api/v1/l2/*)"]
        AGENT --> NLP & RAG & XGB
    end

    subgraph L2["Tier-2 Multimodal Diagnostics (:8001 or /api/v1/l2)"]
        CXR["Chest X-Ray — PyTorch DenseNet-121"]
        BLOOD["Blood Biomarkers — XGBoost Pipeline (Hb, WBC, ESR, CRP)"]
        LAB["GeneXpert MTB/RIF — Rule-Based + Rifampicin Resistance"]
        FUSION["Weighted Late Fusion (50% Lab · 30% CXR · 20% Blood)"]
        CXR & BLOOD & LAB --> FUSION
    end

    subgraph DATA["Persistence & External Services"]
        MONGO[("MongoDB (Motor async) + Seeded In-Memory Fallback")]
        COLAB["Optional Colab GPU Voice API (Whisper + IndicTrans2 + gTTS via ngrok)"]
        EXT["Optional External APIs: Anthropic Claude · Sepolia EVM RPC · ABDM Sandbox · Twilio"]
    end

    UI -->|"/api & /health Vite Proxy"| L1
    L1 --> DATA
    L2M --> L2
    VOICE -->|"Server-side proxy"| COLAB
    INT --> EXT
    AGENT --> EXT
```

---

## What We Have Built So Far

### 1. Unified 4-Role Frontend Portal ([`lunglens_code/frontend`](./lunglens_code/frontend))
Served via Vite on port `5000` with role-based route protection (`RouteGuard`), JWT authentication (`AuthContext`), Redux Toolkit state management (`store/`), theme switching, and multilingual UI translations (`translations.ts` supporting 11 Indian & English UI languages: English, Telugu, Hindi, Tamil, Kannada, Marathi, Bengali, Gujarati, Punjabi, Odia, and Malayalam):

- **Patient Portal (`/patient/*`):** Language selection, voice capture (`/patient/voice`), dynamic non-repetitive symptom dialogue (`/patient/dialogue`), structured questionnaire (`/patient/questions`), AI TB risk prediction (`/patient/prediction`), integrated L2 TB diagnostic workflow (`/patient/l2-detection`), RAG-backed AI chat (`/patient/chat`), confirmation & PHC queue ticket (`/patient/confirm`, `/patient/ticket`), and consultation history with client-side PDF export via `jsPDF` (`/patient/history`).
- **Doctor Portal (`/doctor/*`):** Risk-prioritized triage queue (`/doctor/queue`), clinical patient inspection (`/doctor/patient`), per-feature SHAP attribution visualizations (`/doctor/shap`), clinical actions & prescriptions (`/doctor/action`), teleconsultation (`/doctor/tele`), blockchain & ABDM traceability (`/doctor/trace`), and L2 diagnostic referral (`/doctor/referral`).
- **ASHA Worker Portal (`/asha/*`):** Assigned patient roster (`/asha/patients`), daily DOTS pill adherence check-ins (`/asha/checkin`), field patient registration (`/asha/register`), and home-visit vitals logging (`/asha/visits`).
- **Admin (NHM/DHO) Portal (`/admin/*`, `/user-management`):** Facility overview, epidemiological map (`/admin/map`), system activity logs (`/admin/log`), threshold & feature settings (`/admin/settings`), and user role management.

### 2. Tier-1 (L1) Primary Screening, NLP, RAG & Explainable ML ([`lunglens_code/backend`](./lunglens_code/backend))
FastAPI application (`app.main:app`, port `8000`) providing:

- **Multilingual Symptom Extraction & Dynamic Dialogue (`app/nlp/lexicon.py`, `app/nlp/dialogue.py`):**
  - 15 clinical symptom categories (`EXPANDED_SYMPTOM_LEXICON`) covering native scripts and transliterations (English, Telugu, and Hindi in `lexicon.py`, with Telugu, Hindi, English, Tamil, and Kannada clinical question banks and negation support in `dialogue.py` / `asha_agent.py`).
  - Duration extraction (days/weeks/months normalized to `cough_weeks`), clause-level negation detection, and non-repetitive follow-up question planning (`DynamicDialogueManager`).
  - Optional Anthropic Claude symptom extraction fallback/enhancement when `ANTHROPIC_API_KEY` is configured.
- **XGBoost + SHAP Risk Classifier (`ml/tb_risk_model.json`, `ml/tb_scaler.pkl`, `ml/feature_cols.json`):**
  - Scores 13 clinical indicators (`cough_weeks`, `night_fever`, `weight_loss`, `hemoptysis`, `dyspnea`, `chest_pain`, `contact_tb`, `occupation_risk`, `hiv_positive`, `cough_phlegm`, `night_sweats`, `loss_appetite`, `swollen_lymph`).
  - Generates per-patient feature contributions using `shap.TreeExplainer` and assigns clinical priority tiers (`P1`–`P4`).
  - On the held-out synthetic evaluation split (`N = 240`), verified metrics documented in [`Technical_Verification_Summary.md`](./lunglens_submission/Technical_Verification_Summary.md) are **AUC-ROC: `0.9814`**, **Accuracy: `92.50%`** (222/240), **Sensitivity: `93.88%`**, and **Specificity: `90.32%`**.
- **FAISS Guideline RAG Assistant (`app/agents/asha_agent.py`, `app/api/chat.py`):**
  - Indexes WHO & NTEP/RNTCP TB clinical guidance using `faiss-cpu` and `sentence-transformers` (with automatic term-relevance fallback when FAISS/embeddings are unavailable).
- **Optional Colab GPU Voice Pipeline Proxy (`app/api/voice.py`, `backend/voice/`):**
  - Server-side proxy to a Google Colab + ngrok service (`VOICE_API_URL`) running OpenAI Whisper STT, IndicTrans2 translation, and gTTS audio synthesis (`VoiceCare_PHC.ipynb`, `voicecare_colab_api.py`).
- **Experimental Cough Acoustic Signal Analyzer (`app/audio/cough_classifier.py`, `POST /api/v1/audio/classify-cough`):**
  - Extracts MFCCs, zero-crossing rate, spectral centroid, spectral rolloff, and RMS energy bursts using `soundfile`/`wave`, `numpy`/`scipy`, and `librosa` fallback.
- **Database Resilience (`app/db/database.py`):**
  - Async MongoDB via `motor`, with seamless seeded in-memory fallback (`ALLOW_INMEMORY_FALLBACK=True`) so the full application works locally even without a running MongoDB server.

### 3. Tier-2 (L2) Multimodal TB Diagnostics ([`lunglens_code/L2-TbDetection`](./lunglens_code/L2-TbDetection))
Available both as a standalone FastAPI microservice on port `8001` and mounted directly inside the main backend under `/api/v1/l2/*`:

- **Chest X-Ray (`chest_xray/`):** PyTorch `DenseNet-121` binary classifier (`weights/densenet121_tb.pth`) with a two-phase fine-tuning script (`chest_xray/train.py`).
- **Blood Biomarker Pipeline (`blood_test/`):** `StandardScaler` + `XGBoost` pipeline (`weights/xgb_tb.pkl`, `retrain_blood_model.py`) over 8 engineered features (raw `hemoglobin`, `wbc_count`, `esr`, `crp` + 4 healthy-range abnormality flags).
- **GeneXpert Molecular Interpreter (`lab_test/logic.py`):** Deterministic interpretation of GeneXpert MTB/RIF positivity and Rifampicin resistance (MDR-TB alerting).
- **Weighted Late Fusion (`fusion/combine.py`):** Combines available diagnostic modalities using base weights **50% GeneXpert Lab · 30% Chest X-Ray · 20% Blood**, automatically renormalizing weights if any modality is omitted.

### 4. Healthcare Interoperability, Integrity & Notifications ([`integrations.py`](./lunglens_code/backend/app/api/integrations.py))
- **ABDM / ABHA & HL7 FHIR R4 (`services/abdm_fhir.py`):** Validates 14-digit ABHA numbers and serializes patient triage/diagnostic records into HL7 FHIR R4 Bundles (`Composition`, `Patient`, `Observation`, `DiagnosticReport`), operating against the ABDM Sandbox Gateway when credentials are provided or offline serialization/mock consent mode otherwise.
- **Ethereum / Web3 Record Hash Anchoring (`services/blockchain.py`, [`LungLensRecordRegistry.sol`](./lunglens_code/backend/contracts/LungLensRecordRegistry.sol)):** Anchors non-PII SHA-256 content commitments on EVM networks (`web3.py`, Sepolia default chain ID `11155111`) when RPC/key/contract variables are configured, or falls back to a local cryptographic commitment ledger.
- **Twilio WhatsApp / SMS Notifications (`services/notifications.py`):** Dispatches DOTS reminders and ticket updates via Twilio when configured, or persists auditable local log entries (`logged_unconfigured`) when offline.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 18, TypeScript, Vite 6, Redux Toolkit, React Router 6, Axios, jsPDF, html2canvas |
| **L1 Backend & API** | FastAPI, Uvicorn, Pydantic v2, Motor (Async MongoDB), PyJWT / python-jose, Passlib + bcrypt, ReportLab |
| **ML, DL & Explainability** | XGBoost, scikit-learn, SHAP (`TreeExplainer`), PyTorch, torchvision (`DenseNet-121`), NumPy, Pandas, Pillow |
| **AI Agents, RAG & Speech** | LangGraph, LangChain, Anthropic Claude (optional), FAISS (`faiss-cpu`), Sentence Transformers, Whisper / IndicTrans2 / gTTS (Colab proxy) |
| **Audio & Integrations** | SciPy, SoundFile, Librosa, Web3.py + Solidity (`^0.8.20`), HL7 FHIR R4 / ABDM, Twilio, APScheduler |

---

## Quick Start

### Prerequisites
- **Python 3.10+**
- **Node.js 18+** and `npm`
- **Git LFS** (optional, required only to fetch the `.mp4` presentation binary in `lunglens_submission/`)
- **MongoDB** (optional — the backend automatically falls back to a seeded in-memory store when `ALLOW_INMEMORY_FALLBACK=True`)

### 1. Environment Setup
```bash
cp lunglens_code/backend/.env.example lunglens_code/backend/.env
```
Edit `lunglens_code/backend/.env` if you want to connect MongoDB Atlas (`MONGODB_URL`), Anthropic (`ANTHROPIC_API_KEY`), Colab Voice (`VOICE_API_URL`), Web3 (`WEB3_*`), ABDM (`ABDM_*`), or Twilio (`TWILIO_*`). All external integrations are optional and degrade cleanly for local development.

### 2. Install Dependencies
```bash
# L1 Backend
pip install -r lunglens_code/backend/requirements.txt

# L2 Backend (if running the standalone :8001 service separately)
pip install -r lunglens_code/L2-TbDetection/backend/requirements.txt

# Unified Frontend
cd lunglens_code/frontend
npm install
```

### 3. Launch All Services
Use the unified launcher from inside `lunglens_code/`:

```powershell
# Windows PowerShell
cd lunglens_code
.\start_all.ps1
```

```bash
# Linux / macOS
cd lunglens_code
./start_all.sh
```

Or start each service manually:
```bash
# 1. L1 Backend (:8000)
cd lunglens_code/backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 2. L2 Standalone Diagnostics Backend (:8001)
cd lunglens_code/L2-TbDetection/backend
uvicorn app:app --host 0.0.0.0 --port 8001 --reload

# 3. Unified Frontend (:5000)
cd lunglens_code/frontend
npm run dev -- --port 5000
```

### Service Endpoints
| Service | URL |
| :--- | :--- |
| **Unified Web Portal** | `http://localhost:5000` |
| **L1 Backend Swagger Docs** | `http://localhost:8000/api/v1/docs` |
| **L1 Health Probe** | `http://localhost:8000/health` |
| **L2 Standalone Swagger Docs** | `http://localhost:8001/docs` |

### Seeded Demo Accounts
Defined in [`lunglens_code/backend/app/db/database.py`](./lunglens_code/backend/app/db/database.py):

| Role | Email | Password |
| :--- | :--- | :--- |
| **Patient** | `patient@lunglens.in` | `patient123` |
| **Doctor** | `doctor@lunglens.in` | `doctor123` |
| **ASHA Worker** | `asha@lunglens.in` | `asha123` |
| **Admin** | `admin@lunglens.in` | `admin123` |

---

## API Overview

All primary backend routes are mounted under `/api/v1` (except `/health`):

| Route Group | Base Prefix | Purpose |
| :--- | :--- | :--- |
| **Health** | `/health` | Service, DB fallback, ML model, RAG, and voice config status |
| **Auth** | `/api/v1/auth` | Signup, login, JWT tokens, password & profile management |
| **Patient** | `/api/v1/patient` | Intake records, symptoms, TB predictions, history, queue tickets |
| **Doctor** | `/api/v1/doctor` | Priority queue, SHAP explanations, clinical review, L2 referrals |
| **ASHA Worker** | `/api/v1/asha` | Patient roster, DOTS daily check-ins, home visits & vitals |
| **Admin** | `/api/v1/admin` | PHC metrics, facility map data, audit logs, settings, user management |
| **Chat (RAG)** | `/api/v1/chat/triage` | `asha_agent` multi-turn triage with FAISS RAG & XGBoost/SHAP |
| **Voice** | `/api/v1/voice` | Colab GPU Whisper STT, IndicTrans2 translation, and gTTS proxy |
| **L2 Diagnostics** | `/api/v1/l2` | Unified CXR (`/predict/xray`), Blood (`/predict/blood`), Lab (`/predict/lab`), Fusion (`/predict/final`) |
| **Integrations** | `/api/v1/blockchain`, `/api/v1/abdm`, `/api/v1/notifications`, `/api/v1/audio` | Web3 hash anchoring, ABHA/FHIR R4 export, Twilio notifications, cough acoustic screening |

---

## Verification & Testing

Run the end-to-end verification suite (from the repository root or `lunglens_code/`):
```bash
python lunglens_code/test_e2e_verification.py
```
This verifies:
1. Multilingual symptom lexicon coverage and Telugu affirmative/negation direct-answer parsing
2. Telugu, Hindi, and English speech extraction with duration conversion and negation detection
3. Non-repetitive dynamic dialogue follow-up selection
4. 13-feature XGBoost risk inference and clinical contributing-factor explanations

Unit tests for dialogue and negation handling can also be run from `lunglens_code/backend/`:
```bash
cd lunglens_code/backend
python test_nlp_dialogue.py
```

---

## Evaluation Reports & Submission Deliverables

- **Technical Reports ([`lunglens_code/`](./lunglens_code/)):**
  - [`FINAL_PROJECT_REPORT.md`](./lunglens_code/FINAL_PROJECT_REPORT.md)
  - [`REPLICATION_REPORT.md`](./lunglens_code/REPLICATION_REPORT.md)
  - [`VALIDATION_REPORT.md`](./lunglens_code/VALIDATION_REPORT.md)
- **BTP Submission Deliverables ([`lunglens_submission/`](./lunglens_submission/)):**
  - [`Technical_Verification_Summary.md`](./lunglens_submission/Technical_Verification_Summary.md)
  - [`Updated_Evaluation_Presentation.pptx`](./lunglens_submission/Updated_Evaluation_Presentation.pptx) & [`Updated_Evaluation_Presentation.mp4`](./lunglens_submission/Updated_Evaluation_Presentation.mp4)
  - [`Updated_Evaluation_Report.pdf`](./lunglens_submission/Updated_Evaluation_Report.pdf)
  - [`Implementation_Evidence/`](./lunglens_submission/Implementation_Evidence/) (`fig1_system_architecture.png` through `fig8_frontend_triage_dashboard.png`)

---

## Contributors & License

- **Institution:** Indian Institute of Information Technology Sri City (IIIT Sri City)
- **Researchers:** Aakash Reddy (`Aakashreddy-16`) & Reethika Sree (`reethika-sree`)
- **License:** MIT License — see [`lunglens_code/LICENSE`](./lunglens_code/LICENSE)
