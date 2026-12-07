# MedSure

MedSure helps Malaysian patients review **private-hospital** bills. It reads a PDF or photo, lets the patient correct extracted charges, and separates potential excess above a source-verified professional-fee cap from advisory questions. It is not a legal determination or a guaranteed refund estimate.

## What it does

- Opens a clearly labelled **synthetic sample audit in one click**, without uploading a real bill.
- Extracts selectable PDF text first; scanned PDFs and photos use local **RapidOCR**, with **Tesseract** as a fallback. Patients verify item names and RM amounts before analysis.
- Matches against indexed **PHFSA Schedule 13** procedures and MOH **MyPriMe** drug benchmarks. Legal-cap findings require verified source and applicable context; drug and room-item findings remain advisory. RMCD SST checks ask for clarification where the invoice supports it.
- Provides English/Bahasa Malaysia inquiry or **Regulation 26(3)** itemised-bill request letters, with a **Regulation 40(4)** grievance and CKAPS escalation guide.
- Drafts locally with **Ollama** by default, falling back to an offline template. **Groq** is optional and requires a preview of the PII-redacted payload and explicit consent before cloud drafting.

MedSure currently accepts **private-hospital bills only**. It does not apply Schedule 13 specialist caps to GP-clinic or government-hospital bills.

## Setup

Python 3, Node.js/npm, and [Ollama](https://ollama.com/download) are needed for the full local experience. Tesseract is the optional OCR fallback; Poppler is needed when rasterising scanned PDFs. On Windows, make `tesseract.exe` and `pdftoppm.exe` available on `PATH`. On macOS, install `tesseract` and `poppler` with Homebrew; on Debian/Ubuntu, use the `tesseract-ocr` and `poppler-utils` packages.

From the repository root, in separate terminals:

```powershell
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

```powershell
cd frontend
npm ci
npm run dev
```

```powershell
ollama pull llama3.2
ollama serve
```

Open [http://localhost:5173](http://localhost:5173). For optional cloud letter drafting, copy `.env.example` to `.env` and set `GROQ_API_KEY`; never commit `.env`. Ollama is optional at runtime because MedSure can use its offline letter template.

On macOS/Linux, activate the backend environment with `source venv/bin/activate` and run `python -m pip install -r requirements-dev.txt` / `python -m uvicorn main:app --reload --port 8000`.

## Deploy to Render + Vercel

The repository includes a Render Blueprint (`render.yaml`) and a Dockerfile for the API. Docker installs the **Poppler** and **Tesseract** executables required by scanned-PDF/OCR fallback; Python dependencies alone are not enough. In Render, create a Blueprint from this repository and set `CORS_ORIGINS` to your exact Vercel origin, for example `https://medsure.vercel.app` (comma-separate additional origins). The service runs `uvicorn main:app --host 0.0.0.0 --port $PORT` from `backend/`; check `https://<your-render-service>.onrender.com/health` for `{"status":"ok"}`. Render's Docker build uses `pip install -r requirements.txt`. Do not put credentials in `render.yaml`; configure optional `GROQ_API_KEY` privately in Render if cloud letter drafting is needed. A local Ollama server is not available inside the Render service, so without one or Groq the offline letter template is used.

In Vercel, import this repository with **Root Directory** `frontend`, **Framework Preset** Vite, build command `npm run build`, and output directory `dist`. Set `VITE_API_BASE_URL` to the Render HTTPS origin (without a trailing slash), then redeploy: Vite embeds this value at build time. `frontend/vercel.json` rewrites deep links such as `/results` to the SPA. Local Vite development still defaults to `http://localhost:8000` when `VITE_API_BASE_URL` is unset. Uploaded patient bills are processed by the Render backend in this deployment, even when Groq cloud drafting is off.

## Verify

The original **89 backend tests** remain, with two deployment checks added (**91 passing tests** total). Frontend advisory copy and API configuration also have separate unit tests.

```powershell
cd backend
.\venv\Scripts\python.exe -m pytest -q
```

```powershell
cd frontend
node --test src/resultsAdvisory.test.js src/apiBase.test.js
npm run build
```

The synthetic sample demonstrates the Results screen; real uploads follow **01 Upload → 02 Review → 03 Results**. Reference data and verification metadata live in `data/`; `scripts/audit_data.py` audits their provenance. No patient bills should be committed.
