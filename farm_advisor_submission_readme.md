# Farm Advisor — Voice-First Multilingual Agri & Dairy AI Platform

**Farm Advisor** is a production-deployed, voice-first Progressive Web Application (PWA) and WhatsApp AI advisory platform built for Karnataka farmers, dairy cooperative members, agri-input shops, milk collection centers, and rural service providers. Engineered to run reliably within **Render's 512 MB Free Tier**, it combines **SQL-grounded Agentic RAG**, **offline-trained Quantile ML price forecasting**, **4-mode Gemini Vision**, **Indic speech failover**, and **automated daily Agmarknet syncing**.

- **Live Web App (Cloudflare Pages):** https://farm-advisor-2ni.pages.dev
- **Backend API (Render):** https://farm-advisor-1.onrender.com/health
- **YouTube Demonstration Video:** https://youtu.be/EnJJ6oxY1tM
- **Author:** Lokesh K G (`SCA25MSD044`)

---

## Key Features

### 1. Farmer Portal (`?role=farmer`)
- **Agentic Voice Farm Advisor & WhatsApp Bot:** Multi-turn Gemini tool-calling RAG (`GEMINI_TOOLS`) grounded in live Open-Meteo 16-day weather, Neon PostgreSQL mandi prices, and verified shop inventory, with unlimited daily advisory.
- **4-Mode AI Vision Scanner:** Crop identification, disease diagnosis, acre/barrel agrochemical dosage, soil cues, and Karnataka Bhoomi RTC (Pahani) OCR—validated via strict Pydantic JSON schemas.
- **Market Intelligence & Quantile Forecasting:** 6-year Krishi Marata Vahini (KMV) price history (**96,614** deduplicated rows, 2021–2026), **501** precomputed quantile forecast series (`P10`/`P50`/`P90` with **0 quantile crossings**), unified *Hold vs. Sell* advisory, and **Nearest Mandi Same-Variety Comparison**.
- **Dairy Passbook & Health Advisory:** Tracks AM/PM milk pours, flags 3–4 day continuous yield/SNF declines with a partial-day guard, and calculates exact missed **Ksheera Dhare** (`₹5/L`, `SNF < 8.5%`) incentives.
- **Indic Speech Failover:** Triple-tier STT (`browser` → `Sarvam saarika:v2.5` → `Gemini Native Audio`) and automatic HTTP 402 cooldown failover from `Sarvam bulbul:v3` TTS to cached `edge-tts`.

### 2. Role-Isolated Partner Portals
- **Agri-Shop Portal (`?role=shop_owner`):** Daily sales/stock ledger, anonymized local crop outbreak & input demand radar.
- **Milk Collection Center Portal (`?role=collection_center`):** AMCS CSV sync, hardware Fat/SNF range checks, and **SHA-256 tamper-evident** milk collection logs.
- **Service Provider Portal (`?role=service_provider`):** Daily job/earnings tracker and pre-season crop diversification demand.

---

## System Architecture

| Layer | Technologies & Models | Production Role |
| :--- | :--- | :--- |
| **Frontend** | React, Vite, Tailwind CSS, PWA Service Worker | Role-isolated portals, EN/KN UI, client-side image compression |
| **Backend** | Python 3.12, FastAPI, Uvicorn (1 worker), SQLAlchemy, Alembic, Pydantic | Async REST APIs, SQL-pushed queries, 30-min circuit breaker, `?compact=1` cron mode |
| **Forecasting (ML)** | **Quantile GBDT** (LightGBM, 398 series) + **Ridge Seasonal** (103 series) | Offline-trained 15/30/90-day `P10`/`P50`/`P90` bands loaded into Neon |
| **LLM & Vision (DL)** | Google Gemini (`3.5-flash-lite` → `3.8-flash` → `3.6-flash`) | Agentic tool-calling SQL-RAG, 4-mode Vision Scanner, RTC & bill OCR |
| **Speech (DL)** | Sarvam AI (`saarika:v2.5`, `bulbul:v3`) + Microsoft `edge-tts` | Multilingual Indic STT/TTS with automatic 402 failover & audio caching |
| **Database** | Neon Serverless PostgreSQL (`pool_pre_ping`), SQLite (tests) | 96,614 KMV rows, 501 forecast series, WhatsApp sessions, dairy & shop ledgers |
| **DevOps & Edge** | Cloudflare Pages, Render Free, Cloudflare Workers (`aws:ap-south-1`), `cron-job.org` | Mumbai-pinned Worker bypasses NIC firewall on `data.gov.in`; 4 daily IST cron jobs |

---

## Project Structure

```text
farm-advisor/
├── backend/
│   ├── routers/            # FastAPI endpoints (voice, scan, markets, dairy, alerts, whatsapp, weather, etc.)
│   ├── services/           # Agmarknet sync & circuit breaker, dairy health advisory, ledger OCR, TTS cache
│   ├── scripts/            # Offline KMV ETL cleaning & Quantile GBDT/Ridge training scripts
│   ├── tests/              # 194+ automated pytest unit & integration tests
│   ├── requirements.txt    # Lean production dependencies (512 MB Render tier)
│   └── requirements-ml.txt # Offline ML training dependencies (lightgbm, scikit-learn, pandas)
├── frontend/
│   ├── src/
│   │   ├── api/            # Modular REST API client (client.js)
│   │   ├── components/     # Scanner, VoiceAssistant, VarietyDetailView, Modals
│   │   └── pages/          # Role-isolated Farmer, Agri-Shop, Milk Center, Service Pro, Admin views
│   └── package.json
└── docs/
    ├── Farm_Advisor_Research_Paper.pdf
    ├── Farm_Advisor_Patent_Form2_Draft.pdf
    └── Farm_Advisor_Project_Report.pdf
```

---

## Local Setup & Running

### 1. Backend (FastAPI)
```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Configure `backend/.env` with your keys:
```env
DATABASE_URL=postgresql://...
GEMINI_API_KEY=...
SARVAM_API_KEY=...
DATA_GOV_API_KEY=...
DATA_GOV_BASE_URL=https://agmarknet-relay.lokeshkagodu.workers.dev
WHATSAPP_TOKEN=...
WHATSAPP_PHONE_NUMBER_ID=...
WHATSAPP_VERIFY_TOKEN=...
CRON_SECRET=...
```

### 2. Frontend (React + Vite)
```bash
cd frontend
npm install
npm run dev
```
Set `VITE_API_BASE_URL=http://127.0.0.1:8000` in `frontend/.env` for local development.

### 3. Run Automated Tests
```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

---

## Documentation & Deliverables

- **Research Paper:** `docs/KrishiMitra_Farm_Advisor_IEEE_Paper_Aligned.docx`
- **Patent Specification (Draft — Indian Patent Form 2):** `docs/Farm_Advisor_Complete_Specification-v2.docx`
- **Project Report:** `docs/Farm Advisor — Final Project Report.docx`