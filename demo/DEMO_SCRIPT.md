# MedSure Demo Script

## Pre-demo checklist

- [ ] Start backend: `cd backend; uvicorn main:app --reload --port 8000`
- [ ] Start frontend: `cd frontend; npm run dev`
- [ ] Open `http://localhost:5173` and click **Load sample bill** once to check the live API.
- [ ] Keep a real PDF/image ready to demonstrate the separate Upload → Review → Results route.
- [ ] If demonstrating cloud-generated letters, confirm Groq separately. The one-click sample intentionally uses the offline bilingual template for immediate results.

## Three-minute flow

### 0:00–0:30 — The problem

“Hospital bills are hard to interpret. MedSure separates potentially excessive professional fees from other charges that simply deserve a question. It never presents every flagged amount as a refund.”

### 0:30–1:10 — True one-click synthetic sample

Click **Load sample bill**. The result opens immediately without OCR, row editing, or an LLM call. Point out the prominent **SAMPLE DEMO BILL (Synthetic Malaysian Private Hospital)** label. Its 7 lines are intentionally constructed for this demonstration; it is not a real patient record.

The current live engine returns **2 red flags**, **4 yellow flags**, and **1 item without a flag**. Do not equate flags with unique charges unless you check the summary.

### 1:10–2:00 — Evidence-backed impact

Show **Potential Excess Above Verified Cap: RM90.00**:

- Initial specialist consultation: **RM280.00 − RM235.00 = RM45.00**.
- Follow-up specialist consultation: **RM150.00 − RM105.00 = RM45.00**.

Explain that the cap comparison still depends on confirming the service, initial versus follow-up status, ordinary hours, permitted surcharges, and quantity. These are *potential* excess amounts, not an awarded refund.

Show **Advisory Charges Worth Querying: RM160.00**, calculated from pillowcase **RM12**, clinical waste disposal **RM20**, alcohol swabs **RM8**, and paracetamol **RM120**. These whole charges are *not* a recoverable-savings estimate. Ask the hospital for an explanation and the applicable itemised bill. Do not describe PAC/Hansard-consumable concerns as automatic legal violations.

### 2:00–2:30 — Patient package

Open the English and Bahasa Malaysia inquiry letters, then the phone script. The sample’s letters are generated locally from the live findings using a deterministic template. The normal reviewed-bill route retains the optional LLM providers.

### 2:30–3:00 — Real bill workflow

Click **Reset / Upload Real Bill**. Upload a real PDF/image, inspect OCR in **02 Review**, correct names and RM amounts, confirm, then analyse. This is intentionally slower than the synthetic sample because a real bill requires human verification.

## Backup plan

- [ ] If the LLM is unavailable, choose the offline template for real bills.
- [ ] If the API is unavailable, discuss the two arithmetic examples above; do not present old cached JSON as current engine output.
- [ ] If a real scan is unclear, explain the review step instead of claiming the OCR is certain.

The old `cached_bill1.json`, `cached_bill2.json`, and `cached_bill3.json` files were removed because their counts and wording were stale. Re-run the live sample before each presentation if the rules or reference data change.
