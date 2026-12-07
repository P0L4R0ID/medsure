"""
main.py -- FastAPI entry point wiring OCR -> matcher -> flagging ->
letter_generator into one running API.

Run:
  uvicorn main:app --reload --port 8000
"""

import asyncio
import logging
import os
import re
import sys
import tempfile
import traceback
import uuid
from typing import Literal

import uvicorn
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ocr import ExtractionLimitError, OCREngineError, process_bill
from matcher import match_bill
from flagging import flag_bill
from letter_generator import build_cloud_payload, generate_letter, masked_field_labels
from impact import build_impact
from demo_sample import build_demo_bill
from itemisation import detect_non_itemised

app = FastAPI(title="MedSure API")


def cors_origins_from_env(value: str | None = None) -> list[str]:
    """Allow local development plus explicit comma-separated deployment origins."""
    origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
    for origin in (value if value is not None else os.getenv("CORS_ORIGINS", "")).split(","):
        origin = origin.strip().rstrip("/")
        if origin and origin not in origins:
            origins.append(origin)
    return origins


@app.exception_handler(Exception)
async def unhandled_exception(_request: Request, exc: Exception):
    traceback.print_exception(type(exc), exc, exc.__traceback__, file=sys.stdout)
    return JSONResponse(status_code=500, content={"detail": str(exc)})

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_FILE_SIZE_MB = 10
MAX_UPLOAD_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
OCR_TIMEOUT_SECONDS = 120
logger = logging.getLogger(__name__)

# tempfile.gettempdir() rather than a hardcoded "/tmp/" -- "/tmp/" is not a
# real path on Windows (this project's dev environment), only on Linux/Mac.
TEMP_DIR = tempfile.gettempdir()


class ReviewedLineItem(BaseModel):
    item_name: str = Field(min_length=1)
    total_price: float = Field(ge=0, allow_inf_nan=False)
    quantity: int | None = Field(default=None, ge=1)
    unit_price: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    page_number: int | None = None
    line_number: int | None = None
    raw_text: str = ""


class PrivacyPreviewRequest(BaseModel):
    bill_type: Literal["private", "gp", "government"]
    facility_type: Literal["private_hospital"] = "private_hospital"
    letter_purpose: Literal["inquiry", "itemisation_request"] = "inquiry"
    raw_text: str = ""
    hospital_name: str = Field(default="", max_length=200)
    patient_name: str = Field(default="", max_length=200)
    bill_date: str = Field(default="", max_length=100)
    invoice_number: str = Field(default="", max_length=100)
    total_amount: str = Field(default="", max_length=100)
    line_items: list[ReviewedLineItem] = Field(default_factory=list)


class ReviewedBill(PrivacyPreviewRequest):
    letter_mode: Literal["local", "groq", "template"] = "local"
    currency: Literal["RM"]
    confirmed: Literal[True]
    filename: str = "bill"
    pages: int = 1
    cloud_consent: bool = False
    privacy_preview_hash: str = ""


def extract_metadata(ocr_result: dict) -> dict:
    """
    Pull bill header fields (hospital name, patient name, bill date, total
    amount) out of the raw OCR text so letter_generator.py's build_prompt()/
    generate_template_letter() don't have to fall back to placeholders like
    "Unknown Hospital" or a literal "[Bill Date]".

    Note: each pattern's *capture group* is used, not the whole match --
    matching on match.group() (group 0) here would keep the field label in
    the extracted value, e.g. total_amount would come out as
    "TOTAL AMOUNT DUE: RM 4,695.80" instead of "4,695.80", which then
    duplicates the label when build_prompt() writes
    f"Total Amount: RM{total_amount}". The hospital_name pattern also
    matches the whole line (not just from the "hospital"/"klinik" keyword
    onward), since matching from the keyword itself would truncate a prefix
    like "GLENEAGLES " off "GLENEAGLES HOSPITAL KUALA LUMPUR".
    """
    raw = ocr_result.get("raw_text", "")
    metadata = {
        "hospital_name": "Private Hospital",
        "patient_name": "Patient",
        "bill_date": "Unknown",
        "total_amount": "Unknown",
    }

    hospital_match = re.search(
        r"(?im)^.*(?:hospital|klinik|clinic|medical centre).*$", raw
    )
    if hospital_match:
        metadata["hospital_name"] = hospital_match.group().strip()

    patient_match = re.search(r"(?i)patient\s*name[:\s]+([^\n]+)", raw)
    if patient_match:
        metadata["patient_name"] = patient_match.group(1).strip()

    date_match = re.search(r"(?i)(?:invoice|bill)\s*date[:\s]+([^\n]+)", raw)
    if date_match:
        metadata["bill_date"] = date_match.group(1).strip()

    total_match = re.search(
        r"(?i)total\s*amount\s*due[:\s]*RM\s*([\d,]+\.?\d*)", raw
    )
    if total_match:
        metadata["total_amount"] = total_match.group(1).strip()

    return metadata


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/demo/sample")
def demo_sample():
    """Instant synthetic result, deliberately separate from real bill intake."""
    return build_demo_bill()


@app.post("/upload")
async def upload_bill(
    file: UploadFile = File(...),
    facility_type: Literal["private_hospital"] = Form("private_hospital"),
):

    # 1. Validate file type
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return JSONResponse(status_code=415, content={
            "status": "error",
            "message": f"File type '{ext}' not supported. Upload PDF, JPG, or PNG."
        })

    # 2. Validate file size
    contents = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(contents) > MAX_UPLOAD_BYTES:
        return JSONResponse(status_code=413, content={
            "status": "error",
            "message": f"File too large. Maximum size is {MAX_FILE_SIZE_MB}MB."
        })

    # 3. Save to temp file with unique name (avoid conflicts)
    temp_path = os.path.join(TEMP_DIR, f"bill_{uuid.uuid4().hex}{ext}")
    with open(temp_path, "wb") as f:
        f.write(contents)

    cleanup_deferred = False
    try:
        # 4. OCR
        try:
            extraction = asyncio.create_task(asyncio.to_thread(process_bill, temp_path))
            ocr_result = await asyncio.wait_for(asyncio.shield(extraction), OCR_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            cleanup_deferred = True
            extraction.add_done_callback(lambda _task: os.path.exists(temp_path) and os.remove(temp_path))
            return JSONResponse(status_code=422, content={
                "status": "error", "step": "ocr",
                "message": "Bill extraction timed out.",
                "hint": "Try a shorter PDF (15 pages or fewer) or a lower-resolution scan.",
            })
        except ExtractionLimitError as error:
            return JSONResponse(status_code=422, content={
                "status": "error", "step": "ocr", "message": str(error),
            })
        except OCREngineError:
            logger.exception("Local OCR engine unavailable")
            return JSONResponse(status_code=422, content={
                "status": "error", "step": "ocr",
                "message": "Local Tesseract OCR is unavailable or could not read its language data.",
                "hint": "Install the Tesseract binary and English language pack, then restart MedSure.",
            })
        except Exception:
            logger.exception("Bill OCR failed")
            return JSONResponse(status_code=422, content={
                "status": "error", "step": "ocr",
                "message": "Could not read this bill.",
                "hint": "Ensure the bill is clear, well-lit, and not blurry"
            })

        # OCR only. No match/flags/letter until the patient reviews the data.
        return {
            "status": "review_required",
            "file_info": {
                "filename": file.filename,
                "pages": ocr_result.get("pages", 1),
                "total_lines": ocr_result.get("total_lines_extracted", 0)
            },
            "line_items": ocr_result["line_items"],
            "non_itemised": detect_non_itemised(
                ocr_result["line_items"], ocr_result.get("raw_text", "")
            ),
            "raw_text": ocr_result.get("raw_text", ""),
            "metadata_suggestions": extract_metadata(ocr_result),
        }

    finally:
        # Always clean up temp file
        if not cleanup_deferred and os.path.exists(temp_path):
            os.remove(temp_path)


@app.post("/privacy-preview")
def preview_cloud_payload(bill: PrivacyPreviewRequest):
    """Prepare the Groq request bodies locally; this endpoint never calls Groq."""
    if bill.bill_type != "private" or bill.letter_purpose != "inquiry":
        return JSONResponse(status_code=422, content={
            "status": "error", "message": "Cloud preview is only available for private-bill inquiries."
        })
    reviewed_items = [item.model_dump() for item in bill.line_items]
    if detect_non_itemised(reviewed_items, bill.raw_text)["detected"] or not reviewed_items:
        return JSONResponse(status_code=422, content={
            "status": "error", "message": "Request an itemised bill before cloud analysis."
        })
    try:
        flagged = flag_bill(match_bill([
            {**item, "facility_type": bill.facility_type} for item in reviewed_items
        ]))
        flagged.update({
            "hospital_name": bill.hospital_name.strip() or "Private Hospital",
            "patient_name": bill.patient_name.strip() or "Patient",
            "invoice_number": bill.invoice_number.strip(),
        })
        payload = build_cloud_payload(flagged)
    except Exception:
        logger.exception("Cloud preview preparation failed")
        return JSONResponse(status_code=500, content={
            "status": "error", "message": "Could not prepare the privacy preview."
        })
    return {"status": "success", "outbound_payloads": payload["requests"],
            "preview_hash": payload["sha256"],
            "masked_fields": masked_field_labels(flagged, bill.raw_text)}


@app.post("/analyse")
def analyse_reviewed_bill(bill: ReviewedBill):
    if bill.bill_type != "private":
        return JSONResponse(status_code=422, content={
            "status": "error",
            "message": "GP and government bills are OCR-only until their fee rules are verified; Schedule 13 specialist checks do not apply."
        })

    # Rebuild from allowed input fields. Never trust client-supplied matches
    # or flags; both are recalculated from the confirmed names and prices.
    reviewed_items = [item.model_dump() for item in bill.line_items]
    non_itemised = detect_non_itemised(reviewed_items, bill.raw_text)
    if not reviewed_items and not non_itemised["detected"]:
        return JSONResponse(status_code=422, content={
            "status": "error",
            "message": "No charge rows or readable bill total were found. Try a clearer scan or add a verified row."
        })
    try:
        # Recalculate server-side even for sparse reviewed rows; do not expose
        # those tentative findings as a complete bill audit.
        matched = match_bill([
            {**item, "facility_type": bill.facility_type} for item in reviewed_items
        ]) if reviewed_items else []
        assessed = flag_bill(matched) if reviewed_items else None
        if non_itemised["detected"]:
            # A sparse/package bill cannot substantiate fee-cap conclusions.
            flagged = {"flagged_items": [], "clean_items": [], "summary": {
                "total_items": len(reviewed_items), "total_flags": 0,
                "red_flags": 0, "yellow_flags": 0, "unrecognised_items": 0,
            }}
        else:
            flagged = assessed
    except Exception:
        logger.exception("Reviewed bill analysis failed")
        return JSONResponse(status_code=500, content={
            "status": "error", "message": "Could not analyse the bill items. Please try again."
        })

    # OCR metadata is only a suggestion. Letters use the patient's reviewed
    # fields, never an unconfirmed name or date from raw OCR.
    flagged.update({
        "hospital_name": bill.hospital_name.strip() or "Private Hospital",
        "patient_name": bill.patient_name.strip() or "Patient",
        "bill_date": bill.bill_date.strip() or "Date not provided",
        "invoice_number": bill.invoice_number.strip(),
        "total_amount": bill.total_amount.strip() or "Not provided",
    })
    letter_purpose = "itemisation_request" if non_itemised["detected"] else bill.letter_purpose
    if bill.letter_mode == "groq" and letter_purpose == "inquiry":
        if not bill.cloud_consent:
            return JSONResponse(status_code=403, content={
                "status": "error", "message": "Review the redacted payload and consent before using Groq."
            })
        if bill.privacy_preview_hash != build_cloud_payload(flagged)["sha256"]:
            return JSONResponse(status_code=409, content={
                "status": "error", "message": "The cloud preview is out of date. Review it again before sending."
            })
    if letter_purpose == "itemisation_request":
        letter = generate_letter(flagged, provider=bill.letter_mode, mode=letter_purpose)
    elif bill.letter_mode == "groq":
        letter = generate_letter(flagged, provider="groq", cloud_consent=True,
                                 private_context=bill.raw_text)
    else:
        letter = generate_letter(flagged, provider=bill.letter_mode)
    return {
        "status": "success",
        "file_info": {
            "filename": bill.filename,
            "pages": bill.pages,
            "total_lines": len(reviewed_items),
        },
        "line_items": reviewed_items,
        "flags": flagged,
        "non_itemised": non_itemised,
        "letter_purpose": letter_purpose,
        "impact": build_impact(flagged),
        "letter": letter,
    }


@app.post("/regenerate-letter")
def regenerate_letter(bill: ReviewedBill):
    """Reuse the full server-side consent and preview checks; return only the letter."""
    result = analyse_reviewed_bill(bill)
    if isinstance(result, JSONResponse):
        return result
    return {"status": "success", "letter": result["letter"],
            "letter_purpose": result["letter_purpose"]}


# CORS must wrap ServerErrorMiddleware too, so even unhandled 500s carry it.
app = CORSMiddleware(
    app,
    allow_origins=cors_origins_from_env(),
    allow_methods=["*"],
    allow_headers=["*"],
)

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
