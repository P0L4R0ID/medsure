"""
letter_generator.py -- Generate a full patient empowerment package from a
flagged bill report. Local Ollama is the default, with a pure-Python template
fallback. Groq is opt-in only after a redacted payload preview and consent.

Pipeline: flagging.py's flag_bill() output -> build_prompt() -> TWO separate
call_llm() calls (short sections, then letters) -> merged into:
   {
     bill_summary, your_rights, action_steps,
     hospital_letter (english/bahasa_malaysia),
     escalation_guide, verbal_script
   }

Split into two calls rather than one because small local models (llama3.2,
3B parameters, used when Groq is unavailable) handle a focused 5-key or
1-key schema far more reliably than one giant 6-key schema with two full
bilingual letters embedded -- the single-call version reliably ran out of
its token budget partway through generating valid JSON, even at
num_predict=4096. Each call falls back independently to a pure-Python
template if both Groq and Ollama are unreachable or the response doesn't
parse -- this module must always return a usable package, LLM or not,
per-section.

Setup:
  Groq (opt-in): set GROQ_API_KEY in .env. No local install needed. Never
  send reviewed bill text without an explicit preview and consent.

  Ollama (local default, optional) -- also used if opted-in Groq fails:
    Mac/Linux:
      curl -fsSL https://ollama.ai/install.sh | sh
      ollama pull llama3.2
    Windows:
      Download installer from https://ollama.ai/download
      Then: ollama pull llama3.2
    Then start the server (if not already running as a service):
      ollama serve
"""

import json
import hashlib
import os
import re
import sys
from typing import Callable, Optional

import requests
from dotenv import load_dotenv
from groq import Groq

# Windows consoles default to a legacy codepage (cp1252) that can't encode
# the emoji used in the debug logging below (print("✅ ..."), print("❌ ..."))
# -- without this, those print() calls themselves raise UnicodeEncodeError,
# which then masks whatever the real underlying LLM error was. Fixed here
# (not just in main.py) so it also applies to direct script usage --
# test_letter_generator.py, `python letter_generator.py ...`, etc.
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

load_dotenv()

OLLAMA_URL = os.getenv("OLLAMA_URL") or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_MODEL = "llama-3.1-8b-instant"

PROMPT_SHORT = """
You are a Malaysian patient advocate. A patient has received a hospital bill
with suspicious charges. Generate ONLY this JSON object with EXACTLY these 5
keys -- no letters, no markdown, no extra text outside the JSON object:

{
  "bill_summary": "2-3 sentences in plain English explaining what was found and why it matters. No legal jargon. Write as if explaining to a friend.",
  "your_rights": "3-4 accurate bullet points: 2006 Private Hospitals Regulations reg. 26(3) gives a patient an itemised bill on request at no extra cost; reg. 40(4) requires the licensee/person in charge to reply within 10 working days AFTER they receive the complaint; the patient may request clarification. Do not imply the deadline starts with any first billing-department call.",
  "action_steps": ["an ordered list of 5-6 concrete steps the patient should take right now, starting from easiest (call hospital) to strongest (file complaint with MOH). Be specific -- include who to call, what to say, what documents to bring."],
  "escalation_guide": "Start with the hospital Patient Relations Officer, then its licensee/person in charge or management. Under 2006 Private Hospitals Regulations reg. 40(4), the 10-working-day reply period begins when the licensee/person in charge receives the complaint. If unresolved, explain the Ministry of Health CKAPS complaint route at myckaps.spab.gov.my and that CKAPS cannot itself compel a fee reduction or refund; any refund is up to the facility or a civil claim. Mention MMC only for professional conduct and other routes only when jurisdiction is confirmed.",
  "verbal_script": "a short, confident script (5-7 sentences) the patient can read when calling or visiting the hospital billing department. Simple conversational English. Example opening: 'Hello, I am calling about my bill dated [date]. I have reviewed my bill and found some charges I would like to discuss...'"
}

Never use: fraud, illegal, cheated, criminal.
Output ONLY valid JSON. No markdown, no explanation outside the JSON object.
"""

PROMPT_LETTERS = """
You are a Malaysian patient advocate. Generate ONLY this JSON object with
EXACTLY 1 key -- no other sections, no markdown, no extra text outside the
JSON object:

{
  "hospital_letter": {
    "english": "Full formal inquiry letter in English addressed to the Patient Relations Officer. Cite only the evidence attached to each flagged item: verified Schedule 13 for actual legal-cap findings; the June 2026 draft Hansard only as advisory context for room-item concerns; MyPriMe only as a non-binding price reference where applicable. Cite 2006 Private Hospitals Regulations reg. 26(3) for itemised billing on request at no extra cost and reg. 40(4) for the licensee/person-in-charge response period.",
    "bahasa_malaysia": "The same letter, fully translated into Bahasa Malaysia."
  }
}

Tone: firm but respectful -- requesting clarification, not accusing.
Never use: fraud, illegal, cheated, criminal.
Do not call an advisory PAC, drug-price or SST query an unlawful charge or a guaranteed refund.
For flagged medication, ask for the hospital's accessible selling-price list
under P.U. (A) 141/2025; it is distinct from MyPriMe's non-binding RRP.
For surgical or intrinsic-care context advisories, ask the hospital to explain
the operative circumstances. Never assert a breach from a bill line alone.
End both letters by requesting a written reply and noting that the licensee
or person in charge must reply within 10 working days after receiving the
complaint under regulation 40(4) of the 2006 Private Hospitals Regulations.
Add a disclaimer at the bottom of both letters: This letter was generated
based on publicly available Malaysian fee schedules and parliamentary
findings. It is not a legal document and does not constitute professional
legal advice.
Output ONLY valid JSON. No markdown, no explanation outside the JSON object.
"""


NRIC_RE = re.compile(r"(?<!\d)\d{6}-?\d{2}-?\d{4}(?!\d)")
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
PHONE_RE = re.compile(r"(?<![\w])(?:\+?60|0)(?:[-\s]?\d){8,10}(?!\d)")
MRN_RE = re.compile(
    r"\b(?:MRN|medical record(?: no\.?| number)?|patient\s*(?:ID|No)|"
    r"invoice\s*(?:no\.?|number|#)|bill\s*(?:no\.?|number))\s*[:#-]?\s*"
    r"([A-Z0-9][A-Z0-9/-]{2,})\b", re.I,
)
LABELED_NAME_RE = re.compile(r"\b(?:patient\s*name|nama\s*pesakit)\s*:\s*[^\n,;]+", re.I)


def scrub_pii(text: str, patient_name: str = "") -> str:
    """Mask structured identifiers; never use this to approve arbitrary raw OCR for cloud.

    Unknown item descriptions are omitted by build_cloud_payload because regex
    masking cannot reliably identify every free-form personal name.
    """
    text = NRIC_RE.sub("[NRIC_REDACTED]", text)
    text = EMAIL_RE.sub("[EMAIL_REDACTED]", text)
    text = PHONE_RE.sub("[PHONE_REDACTED]", text)
    text = MRN_RE.sub("[MRN_REDACTED]", text)
    text = LABELED_NAME_RE.sub("Patient: [PATIENT_NAME]", text)
    if patient_name and patient_name.lower() != "patient":
        text = re.sub(re.escape(patient_name), "[PATIENT_NAME]", text, flags=re.I)
    return text


def _safe_amount(value) -> str:
    return str(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else "unknown"


def build_cloud_payload(flagged_report: dict) -> dict:
    """Return the exact application-supplied Groq request bodies, including retries.

    No raw OCR, notes, free-text flag messages, patient details, or unrecognised
    item descriptions are included. The same request bodies drive preview and
    generation; the SHA-256 digest detects stale previews after edits.
    """
    facts = [
        "Hospital: [HOSPITAL_NAME]", "Patient: [PATIENT_NAME]",
        "Invoice: [INVOICE_REDACTED]", "Bill date: [BILL_DATE]",
        "Bill total: [BILL_TOTAL]", "Currency: RM",
        "Use the placeholders as written; do not invent patient identifiers.",
        "Only the following charge facts and rule codes were supplied:",
    ]
    for item in flagged_report.get("flagged_items", []):
        known = item.get("status") == "matched" and item.get("source_db") in {
            "schedule13", "reference_prices", "drug_prices"
        }
        name = item.get("matched_name") if known else None
        safe_name = scrub_pii(str(name), flagged_report.get("patient_name", "")) if name else "Unrecognised charge"
        for flag in item.get("flags", []):
            # Whitelist machine-coded rule identifiers, not free-text evidence.
            rule = re.sub(r"[^a-z0-9_]", "", str(flag.get("flag_type", ""))[:80].lower())
            severity = flag.get("severity") if flag.get("severity") in {"red", "yellow"} else "unknown"
            facts.append(
                f"- {safe_name}; billed RM{_safe_amount(item.get('total_price'))}; "
                f"reference RM{_safe_amount(flag.get('reference_max'))}; "
                f"rule {rule}; severity {severity}"
            )
    facts_text = "\n".join(facts)
    prompts = [
        ("short_primary", PROMPT_SHORT + "\n\n" + facts_text, 1536),
        ("short_retry", _STRICT_SHORT_REMINDER + "\n\n" + PROMPT_SHORT + "\n\n" + facts_text, 1536),
        ("letters_primary", PROMPT_LETTERS + "\n\n" + facts_text, 2048),
        ("letters_retry", _STRICT_LETTERS_REMINDER + "\n\n" + PROMPT_LETTERS + "\n\n" + facts_text, 2048),
    ]
    requests = [{"model": GROQ_MODEL,
                 "messages": [{"role": "user", "content": scrub_pii(prompt)}],
                 "temperature": 0.3, "max_tokens": tokens}
                for _label, prompt, tokens in prompts]
    serialized = json.dumps(requests, sort_keys=True, ensure_ascii=False)
    return {"requests": requests, "sha256": hashlib.sha256(serialized.encode("utf-8")).hexdigest()}


def local_rehydrate(result: dict, flagged_report: dict, private_context: str = "") -> dict:
    """Restore placeholders only after model text returns to this process."""
    context = "\n".join([private_context, flagged_report.get("patient_name", ""),
                         flagged_report.get("invoice_number", "")])
    replacements = {
        "[PATIENT_NAME]": flagged_report.get("patient_name") or "Patient",
        "[HOSPITAL_NAME]": flagged_report.get("hospital_name") or "Private Hospital",
        "[INVOICE_REDACTED]": flagged_report.get("invoice_number") or "number not provided",
        "[BILL_DATE]": flagged_report.get("bill_date") or "Date not provided",
        "[BILL_TOTAL]": str(flagged_report.get("total_amount") or "Amount not provided"),
    }
    for placeholder, pattern in (("[NRIC_REDACTED]", NRIC_RE),
                                 ("[PHONE_REDACTED]", PHONE_RE),
                                 ("[EMAIL_REDACTED]", EMAIL_RE),
                                 ("[MRN_REDACTED]", MRN_RE)):
        found = pattern.search(context)
        if found:
            replacements[placeholder] = found.group(1) if placeholder == "[MRN_REDACTED]" else found.group()

    def restore(value):
        if isinstance(value, str):
            for placeholder, original in replacements.items():
                value = value.replace(placeholder, original)
            return value
        if isinstance(value, list):
            return [restore(item) for item in value]
        if isinstance(value, dict):
            return {key: restore(item) for key, item in value.items()}
        return value

    return restore(result)


def masked_field_labels(flagged_report: dict, private_context: str = "") -> list[str]:
    """Only categories, never identifier values, are returned to the preview UI."""
    text = "\n".join([private_context, flagged_report.get("patient_name", ""),
                      flagged_report.get("invoice_number", ""),
                      *(str(item.get("raw_text", "")) for item in flagged_report.get("flagged_items", []))])
    labels = []
    if flagged_report.get("patient_name") not in {None, "", "Patient"} or LABELED_NAME_RE.search(text):
        labels.append("name")
    for label, pattern in (("nric", NRIC_RE), ("phone", PHONE_RE),
                           ("email", EMAIL_RE), ("mrn", MRN_RE)):
        if pattern.search(text):
            labels.append(label)
    if flagged_report.get("invoice_number"):
        labels.append("invoice")
    return labels


# ---------------------------------------------------------------------------
# Ollama call
# ---------------------------------------------------------------------------

def call_ollama(prompt: str, num_predict: int = 2048) -> str:
    response = requests.post(
        f"{OLLAMA_URL}/api/generate",
        json={
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": 0.3,
                "num_predict": num_predict,
            },
        },
        timeout=150,  # Ollama is slower than cloud APIs -- give it time
    )
    response.raise_for_status()
    return response.json()["response"]


def call_llm(prompt: str, num_predict: int = 1536, provider: str = "auto",
             cloud_consent: bool = False, cloud_prepared: bool = False) -> str:
    """
    Use local Ollama unless Groq was explicitly chosen and consented to.
    If opted-in Groq fails, try Ollama; the caller then has a local template.
    """
    if provider == "groq" and not cloud_consent:
        raise PermissionError("Explicit cloud consent is required before contacting Groq")
    if provider == "groq" and not cloud_prepared:
        raise PermissionError("Groq requires a minimal prepared payload")
    if provider == "groq" and GROQ_API_KEY:
        try:
            print("🚀 Attempting Groq...")
            client = Groq(api_key=GROQ_API_KEY)
            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[{"role": "user", "content": scrub_pii(prompt)}],
                temperature=0.3,
                max_tokens=num_predict,
            )
            print("✅ Groq succeeded")
            return response.choices[0].message.content
        except Exception as e:
            print(f"❌ Groq failed: {e}")

    try:
        print("🔄 Attempting Ollama...")
        result = call_ollama(prompt, num_predict)
        print("✅ Ollama succeeded")
        return result
    except Exception as e:
        print(f"❌ Ollama failed: {e}")
        raise


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------

def build_prompt(flagged_report: dict) -> str:
    """
    Build the shared bill-facts prompt from a flagging.py flag_bill() result.
    This is appended to whichever task-specific prompt (PROMPT_SHORT or
    PROMPT_LETTERS) is making the call.

    Note on adaptation from the original spec: flag_bill()'s items carry a
    "flags" list (an item can have more than one flag, at different
    severities) rather than flat "billed"/"message"/"source" fields, and
    flag_bill() itself doesn't know the hospital name / patient name / bill
    date / total amount (ocr.py's _SKIP_PATTERNS discards those header
    lines as noise). Bill metadata is read via .get() with the same
    fallback defaults as the original spec, and each item's "flags" list is
    flattened into one bullet line per flag, tagged by that flag's own
    severity/source/message.
    """
    lines = [
        f"Hospital: {flagged_report.get('hospital_name', 'Unknown Hospital')}",
        f"Patient: {flagged_report.get('patient_name', 'Patient')}",
        f"Bill Date: {flagged_report.get('bill_date', 'Unknown')}",
        f"Total Amount: {_display_bill_total(flagged_report.get('total_amount'))}",
        f"Invoice Number: {flagged_report.get('invoice_number') or 'Not provided'}",
        "",
    ]

    red_lines = []
    yellow_lines = []

    for item in flagged_report.get("flagged_items", []):
        name = item.get("item_name") or "Unknown item"
        billed = item.get("total_price", "?")
        ref_max = item.get("reference_max")
        ref_max = "N/A" if ref_max is None else f"RM{ref_max}"

        for flag in item.get("flags", []):
            line = (
                f"- {name}: billed RM{billed}, cap/reference {ref_max}, "
                f"source: {flag['source']}, reason: {flag['message']}"
            )
            if flag["severity"] == "red":
                red_lines.append(line)
            else:
                yellow_lines.append(line)

    if red_lines:
        lines.append("RED FLAGS (serious — cite law/PAC):")
        lines.extend(red_lines)

    if yellow_lines:
        lines.append("\nYELLOW FLAGS (worth querying):")
        lines.extend(yellow_lines)

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Response parsing
# ---------------------------------------------------------------------------

_SHORT_REQUIRED_KEYS = [
    "bill_summary", "your_rights", "action_steps",
    "escalation_guide", "verbal_script",
]

# Top-level key names Ollama might invent instead of "hospital_letter".
_LETTER_KEY_ALIASES = {
    "letter": "hospital_letter",
    "letters": "hospital_letter",
    "formal_letter": "hospital_letter",
}

# Sub-key names within hospital_letter Ollama might invent instead of the
# expected "english" / "bahasa_malaysia".
_LETTER_SUBKEY_ALIASES = {
    "en": "english",
    "eng": "english",
    "bm": "bahasa_malaysia",
    "malay": "bahasa_malaysia",
    "bahasa": "bahasa_malaysia",
    "bahasa_melayu": "bahasa_malaysia",
}

_REQUIRED_LETTER_SUBKEYS = ["english", "bahasa_malaysia"]


def _repair_json(text: str) -> str:
    """
    llama3.2 reliably gets the JSON *content* right but frequently botches
    the outer syntax: it forgets the closing "}" for the object entirely
    (observed: zero "}" characters anywhere in the response, so the
    "\\{.*\\}" extraction regex below can't even find a candidate to
    match), and/or leaves a trailing comma before whatever closing brace it
    does write. Neither is a content problem -- just punctuation -- so a
    light structural repair is tried before parsing.
    """
    # Drop a trailing comma immediately before a closing brace/bracket.
    text = re.sub(r",(\s*[}\]])", r"\1", text)

    # Balance any unmatched opening braces/brackets by appending closers.
    # Safe here because "text" is already trimmed to start at the first
    # "{" -- any imbalance at this point means the model simply never
    # emitted the closer(s), not that there's trailing garbage to worry about.
    text = text.rstrip()
    open_braces = text.count("{") - text.count("}")
    open_brackets = text.count("[") - text.count("]")
    text += "]" * max(open_brackets, 0) + "}" * max(open_braces, 0)

    return text


def _extract_json(raw: str) -> dict:
    """Shared JSON extraction/repair logic used by both parse_short_response()
    and parse_letters_response()."""
    # Strip markdown fences -- Ollama sometimes adds them
    clean = re.sub(r"```json|```", "", raw).strip()

    # Find the JSON object if there's extra text around it. If the model
    # never wrote a closing "}" at all, this regex won't match anything --
    # fall back to everything from the first "{" onward and let
    # _repair_json() supply the missing closer.
    match = re.search(r"\{.*\}", clean, re.DOTALL)
    if match:
        clean = match.group()
    else:
        brace_start = clean.find("{")
        if brace_start != -1:
            clean = clean[brace_start:]

    try:
        return json.loads(clean)
    except json.JSONDecodeError:
        return json.loads(_repair_json(clean))


def _coerce_string_field(value):
    """
    your_rights/bill_summary/escalation_guide/verbal_script are specified as
    strings, but llama3.2 sometimes returns a JSON array of bullet strings
    instead of one string with embedded bullets. Left as-is, that renders
    as a raw Python list repr (e.g. "['You have the right...', ...]")
    wherever the value gets displayed. Coerce a list back into a proper
    bullet-point string; leave an already-correct string untouched.
    """
    if isinstance(value, list):
        bullet_lines = [
            f"- {item}" if not str(item).lstrip().startswith("-") else str(item)
            for item in value
        ]
        return "\n".join(bullet_lines)
    return value


def parse_short_response(raw: str) -> dict:
    """Validate the 5-key short-sections response (no hospital_letter)."""
    result = _extract_json(raw)

    if not all(k in result for k in _SHORT_REQUIRED_KEYS):
        raise ValueError(f"Missing required keys. Got: {list(result.keys())}")

    parsed = {k: result[k] for k in _SHORT_REQUIRED_KEYS}
    for key in ("bill_summary", "your_rights", "escalation_guide", "verbal_script"):
        parsed[key] = _coerce_string_field(parsed[key])

    return parsed


def parse_letters_response(raw: str) -> dict:
    """Validate the 1-key hospital_letter response (english/bahasa_malaysia)."""
    result = _extract_json(raw)

    for wrong, right in _LETTER_KEY_ALIASES.items():
        if wrong in result and right not in result:
            result[right] = result.pop(wrong)

    if "hospital_letter" not in result:
        raise ValueError(f"Missing hospital_letter key. Got: {list(result.keys())}")

    hospital_letter = result["hospital_letter"]
    if not isinstance(hospital_letter, dict):
        raise ValueError(f"hospital_letter must be an object, got: {type(hospital_letter)}")

    for wrong, right in _LETTER_SUBKEY_ALIASES.items():
        if wrong in hospital_letter and right not in hospital_letter:
            hospital_letter[right] = hospital_letter.pop(wrong)

    if not all(k in hospital_letter for k in _REQUIRED_LETTER_SUBKEYS):
        raise ValueError(
            f"Missing required hospital_letter keys. Got: {list(hospital_letter.keys())}"
        )

    return {"hospital_letter": {k: hospital_letter[k] for k in _REQUIRED_LETTER_SUBKEYS}}


# ---------------------------------------------------------------------------
# Template fallback (no LLM, no external dependencies)
# ---------------------------------------------------------------------------

_DISCLAIMER = (
    "This letter was generated based on publicly available Malaysian fee "
    "schedules and parliamentary findings. It is not a legal document and "
    "does not constitute professional legal advice."
)

_CLOSING = (
    "I request a written reply. Under regulation 40(4) of the Private "
    "Healthcare Facilities and Services (Private Hospitals and Other Private "
    "Healthcare Facilities) Regulations 2006, the licensee or person in charge "
    "must reply within 10 working days after receiving this complaint."
)

_CLOSING_BM = (
    "Saya memohon jawapan bertulis. Di bawah peraturan 40(4) Peraturan-Peraturan "
    "Kemudahan dan Perkhidmatan Jagaan Kesihatan Swasta (Hospital Swasta dan "
    "Kemudahan Jagaan Kesihatan Swasta Lain) 2006, pemegang lesen atau orang "
    "yang bertanggungjawab hendaklah menjawab dalam tempoh 10 hari bekerja "
    "selepas menerima aduan ini."
)

_DISCLAIMER_BM = (
    "Surat ini dijana berdasarkan skedul yuran Malaysia dan penemuan "
    "parlimen yang tersedia secara umum. Ini bukan dokumen undang-undang "
    "dan tidak merupakan nasihat guaman profesional."
)

_ESCALATION_GUIDE = """If the hospital does not address your concerns, escalate in this order:

1. Hospital Patient Relations Officer: ask for a written response and a complaint
number. Under regulation 26(3) of the 2006 Private Hospitals Regulations, you
may request an itemised bill for the whole treatment at no extra cost.

2. Hospital licensee/person in charge or management: if the Patient Relations
Officer cannot resolve the matter, ask that your complaint be referred in
writing. Under regulation 40(4), the licensee or person in charge must reply
within 10 working days AFTER receiving the complaint. Keep proof of receipt.

3. Ministry of Health Cawangan Kawalan Amalan Perubatan Swasta (CKAPS):
submit a private-facility complaint at myckaps.spab.gov.my/eApps/system/index.do.
CKAPS handles complaints but cannot itself compel a fee reduction or refund;
that remains at the facility's discretion or may require a civil claim.

4. Malaysian Medical Council (MMC): contact mmc.gov.my for a doctor's
professional conduct, not an ordinary request for a billing refund.

Keep copies of the bill, correspondence, dates, names and case numbers.
Seek independent legal advice before choosing a court or other claim route."""


def _flatten_flags(flagged_report: dict) -> tuple:
    """Returns (red_entries, yellow_entries), each a list of
    (item_name, billed, reference_max, source, message)."""
    red, yellow = [], []
    for item in flagged_report.get("flagged_items", []):
        name = item.get("item_name") or "Unknown item"
        billed = item.get("total_price", "?")
        ref_max = item.get("reference_max")
        ref_max = "N/A" if ref_max is None else f"RM{ref_max}"
        for flag in item.get("flags", []):
            entry = (name, billed, ref_max, flag["source"], flag["message"])
            if flag["severity"] == "red":
                red.append(entry)
            else:
                yellow.append(entry)
    return red, yellow


_MEDICINE_PRICE_EN = (
    "For the medicine charge(s), please confirm that each billed unit price "
    "matches your price marking or, for medicines not displayed for sale, "
    "your accessible medicine selling-price list showing the "
    "generic/active ingredient, strength, trade name and selling price per "
    "unit. I refer to the Price Control and Anti-Profiteering (Price Marking "
    "for Drug) Order 2025 [P.U. (A) 141/2025], effective 1 May 2025. "
    "This request concerns your displayed selling price; the MyPriMe "
    "reference price is a separate, non-binding benchmark."
)
_MEDICINE_PRICE_BM = (
    "Bagi caj ubat, sila sahkan bahawa setiap harga seunit yang dibilkan "
    "sepadan dengan tanda harga atau, bagi ubat yang tidak dipamerkan "
    "untuk jualan, senarai harga jualan ubat hospital yang boleh diakses "
    "pengguna dan menunjukkan nama generik/bahan aktif, kekuatan, nama "
    "dagangan dan harga jualan seunit. Saya merujuk Perintah Kawalan Harga "
    "dan Antipencatutan (Penandaan Harga bagi Ubat) 2025 [P.U. (A) 141/2025], "
    "berkuat kuasa 1 Mei 2025. Permintaan ini mengenai harga jualan yang "
    "dipaparkan oleh hospital; harga rujukan MyPriMe ialah penanda aras "
    "berasingan yang tidak mengikat."
)
_SURGICAL_CONTEXT_EN = (
    "For the surgical/anaesthetic items, please confirm whether procedures "
    "shared the same incision and occasion, and whether local anaesthesia "
    "was administered by the operating practitioner. If applicable, please "
    "explain the Thirteenth Schedule's 50% rule for other-than-intended "
    "procedures and its 20%-or-RM125 (whichever is lower) additional-fee "
    "limit for non-routine operator-administered local anaesthesia. I am "
    "asking for context, not asserting an overcharge."
)
_SURGICAL_CONTEXT_BM = (
    "Bagi item pembedahan/anestesia, sila sahkan sama ada tatacara berkongsi "
    "insisi dan dilakukan pada masa yang sama, serta sama ada anestesia "
    "setempat diberikan oleh pengamal yang menjalankan tatacara. Jika "
    "berkenaan, sila jelaskan kaedah 50% Jadual Ketiga Belas bagi tatacara "
    "selain tatacara utama dan had fi tambahan 20% atau RM125 (yang mana "
    "lebih rendah) bagi anestesia setempat bukan rutin oleh pengamal "
    "tersebut. Saya meminta penjelasan, bukan mendakwa caj berlebihan."
)
_INTRINSIC_CARE_EN = (
    "For wound dressing, suture removal or plaster-cast charges, please "
    "clarify whether each was a separate service or intrinsic to the "
    "primary procedure, with the applicable basis under MOH's Charging "
    "Protocols for Selected Medical Procedures."
)
_INTRINSIC_CARE_BM = (
    "Bagi caj balutan luka, penanggalan jahitan atau pemasangan simen, "
    "sila jelaskan sama ada setiap satu ialah perkhidmatan berasingan "
    "atau sebahagian daripada tatacara utama, berserta asas yang terpakai "
    "di bawah Panduan Pengenaan Caj Bagi Tatacara Perubatan Terpilih KKM."
)


def _append_advisory_clauses(letters: dict, report: dict) -> dict:
    """Add source-specific questions deterministically to EN/BM LLM or template letters."""
    flagged = report.get("flagged_items", [])
    medication = any(
        item.get("source_db") == "drug_prices"
        or str(item.get("matched_id") or "").startswith("drug_")
        or any(flag.get("flag_type") == "drug_overcharge" for flag in item.get("flags", []))
        for item in flagged
    )
    types = {
        flag.get("flag_type")
        for item in flagged
        for flag in item.get("flags", [])
    }
    clauses = []
    if medication:
        clauses.append((_MEDICINE_PRICE_EN, _MEDICINE_PRICE_BM))
    if "surgical_context_needed" in types:
        clauses.append((_SURGICAL_CONTEXT_EN, _SURGICAL_CONTEXT_BM))
    if "intrinsic_care_context_needed" in types:
        clauses.append((_INTRINSIC_CARE_EN, _INTRINSIC_CARE_BM))

    result = {"hospital_letter": dict(letters["hospital_letter"])}

    def insert_before_signoff(letter: str, clause: str, language: str) -> str:
        if clause in letter:
            return letter
        signoffs = (
            ("\nI request a written reply.", "\nYours faithfully,", "\nSincerely,")
            if language == "english" else
            ("\nSaya memohon jawapan bertulis.", "\nYang benar,", "\nSekian,")
        )
        for signoff in signoffs:
            if signoff in letter:
                return letter.replace(signoff, "\n" + clause + "\n" + signoff, 1)
        disclaimer = "This letter was generated" if language == "english" else "Surat ini dijana"
        if disclaimer in letter:
            return letter.replace(disclaimer, clause + "\n\n" + disclaimer, 1)
        return letter + "\n\n" + clause

    for english, bahasa in clauses:
        for language, clause in (("english", english), ("bahasa_malaysia", bahasa)):
            result["hospital_letter"][language] = insert_before_signoff(
                result["hospital_letter"][language], clause, language,
            )
    return result


def _display_bill_total(value) -> str:
    """Avoid rendering an unconfirmed amount as an RM figure."""
    return f"RM{value}" if value and str(value) != "Not provided" else "amount not confirmed"


def _build_bill_summary(hospital: str, bill_date: str, total_amount, red: list, yellow: list) -> str:
    parts = [
        f"We reviewed your bill from {hospital} (dated {bill_date}, total "
        f"{_display_bill_total(total_amount)}) and found {len(red)} charge(s) "
        f"that may exceed a verified professional-fee cap, and {len(yellow)} charge(s) "
        f"that are worth asking the hospital about."
    ]
    if red:
        parts.append(
            "The serious findings concern charges above verified professional "
            "fee caps; check the cited visit type and any permitted surcharge "
            "before requesting a correction."
        )
    if yellow:
        parts.append(
            "The rest are smaller concerns -- prices above the usual "
            "reference range, or charges that might be duplicated or split "
            "up unnecessarily -- worth a polite question rather than a "
            "formal dispute."
        )
    return " ".join(parts)


_YOUR_RIGHTS = """- Regulation 26(3) of the Private Healthcare Facilities and
Services (Private Hospitals and Other Private Healthcare Facilities)
Regulations 2006 gives you an itemised bill for your treatment on request,
at no extra cost.
- You may submit a grievance orally or in writing to the hospital's Patient
Relations Officer under regulation 40(1).
- If the officer cannot resolve it, regulation 40(3) requires referral to
the licensee or person in charge within three working days.
- Under regulation 40(4), the licensee or person in charge must investigate
and reply within 10 working days after THEY receive the complaint. This is
not automatically 10 days from your initial call to the billing department."""


def _build_action_steps(red: list, yellow: list) -> list:
    steps = [
        "Call the hospital's billing department or Patient Relations Officer "
        "and ask them to explain the specific charges listed below -- have "
        "your invoice number and the item names ready.",
        "Request a fully itemised bill for your whole treatment at no extra "
        "cost under regulation 26(3) of the 2006 Private Hospitals Regulations.",
    ]
    if red:
        steps.append(
            "For the items exceeding the legal maximum fee, specifically ask "
            "the billing department to explain the charge against PHFSA "
            "Schedule 13, and request a corrected invoice."
        )
    if yellow:
        steps.append(
            "For the remaining items, ask whether they should have been "
            "included in an existing room, nursing, or procedure charge "
            "instead of billed separately."
        )
    steps.extend([
        "Send the enclosed formal letter (English or Bahasa Malaysia) to the "
        "hospital's Patient Relations Officer, by email or in person, and "
        "keep a copy plus proof of submission.",
        "If unresolved, ask for referral to the hospital licensee or person "
        "in charge; their 10-working-day reply period under regulation 40(4) "
        "starts when they receive the complaint. Follow the escalation guide "
        "if you remain dissatisfied.",
    ])
    return steps


_VERBAL_SCRIPT_TEMPLATE = """Hello, I am calling about my bill from {hospital}, dated {bill_date}, \
totalling {total_amount}. I have reviewed the bill and found a few charges \
I would like to discuss -- some appear to be above the legal maximum fee, \
and a few others I'd like explained. Could you connect me with your Patient \
Relations Officer, or someone who can walk through the itemised charges with \
me? I have the specific line items and reference amounts ready to go through. \
I'd appreciate a written response, and if needed I'm happy to follow up by \
email so there's a record of our conversation. Thank you for your help."""


def generate_template_short(flagged_report: dict) -> dict:
    """Pure-Python fallback for the 5 short sections (no letters)."""
    hospital = flagged_report.get("hospital_name", "Unknown Hospital")
    bill_date = flagged_report.get("bill_date", "Unknown")
    total_amount = flagged_report.get("total_amount", "Not provided")

    red, yellow = _flatten_flags(flagged_report)

    return {
        "bill_summary": _build_bill_summary(hospital, bill_date, total_amount, red, yellow),
        "your_rights": _YOUR_RIGHTS,
        "action_steps": _build_action_steps(red, yellow),
        "escalation_guide": _ESCALATION_GUIDE,
        "verbal_script": _VERBAL_SCRIPT_TEMPLATE.format(
            hospital=hospital, bill_date=bill_date, total_amount=_display_bill_total(total_amount),
        ),
    }


def generate_template_letters(flagged_report: dict) -> dict:
    """Pure-Python fallback for the hospital_letter section only."""
    hospital = flagged_report.get("hospital_name", "Unknown Hospital")
    patient = flagged_report.get("patient_name", "Patient")
    bill_date = flagged_report.get("bill_date", "Unknown")
    total_amount = _display_bill_total(flagged_report.get("total_amount"))
    invoice = flagged_report.get("invoice_number") or "number not provided"

    red, yellow = _flatten_flags(flagged_report)

    def format_items(entries, heading):
        if not entries:
            return ""
        body = "\n".join(
            f"  - {name}: billed RM{billed} (reference {ref_max}) -- {message} "
            f"[{source}]"
            for name, billed, ref_max, source, message in entries
        )
        return f"\n{heading}\n{body}\n"

    red_block = format_items(red, "Charges that may exceed a verified professional-fee cap:")
    yellow_block = format_items(yellow, "Advisory items worth querying, not automatic legal violations:")

    letter_english = f"""To the Patient Relations Officer,
{hospital}

Re: Formal Inquiry Regarding Invoice {invoice} Dated {bill_date} -- Patient: {patient}

Dear Sir/Madam,

I am writing to request clarification on the charges below in my recent bill \
(total {total_amount}). Verified professional-fee caps are cited only for the \
relevant red findings; separately billed room items and price comparisons \
are advisory questions, not automatic legal violations.
{red_block}{yellow_block}
Under regulation 26(3) of the 2006 Private Hospitals Regulations, please \
provide an itemised bill for the whole treatment at no extra cost if one has \
not already been supplied. I would appreciate a written explanation for each \
item above, and a corrected invoice where appropriate. This is a request for \
clarification, not an accusation of wrongdoing.

{_CLOSING}

Yours faithfully,
{patient}

---
{_DISCLAIMER}
"""

    def format_items_bm(entries, heading, explanation):
        if not entries:
            return ""
        body = "\n".join(
            f"  - {name}: dicaj RM{billed} (rujukan {ref_max}) -- {explanation} "
            f"[{source}]"
            for name, billed, ref_max, source, _message in entries
        )
        return f"\n{heading}\n{body}\n"

    red_block_bm = format_items_bm(
        red, "Caj yang mungkin melebihi had fi profesional yang disahkan:",
        "Sila sahkan jenis perkhidmatan, waktu lawatan dan surcaj yang dibenarkan; "
        "jelaskan perbezaan antara caj dan had fi yang dirujuk."
    )
    yellow_block_bm = format_items_bm(
        yellow, "Item nasihat yang wajar ditanya, bukan pelanggaran undang-undang secara automatik:",
        "Sila jelaskan asas caj ini dan berikan butiran atau kadar rujukan "
        "yang berkenaan. Ini bukan tuntutan bayaran balik automatik."
    )

    letter_bahasa_malaysia = f"""Kepada Pegawai Perhubungan Pesakit,
{hospital}

Perihal: Pertanyaan Rasmi Berkenaan Invois {invoice} Bertarikh {bill_date} -- Pesakit: {patient}

Tuan/Puan,

Saya menulis untuk memohon penjelasan berkenaan caj di bawah dalam bil saya \
(jumlah {total_amount}). Had fi profesional yang disahkan hanya dirujuk bagi \
dapatan merah yang berkenaan; caj bilik berasingan dan perbandingan harga ialah \
perkara nasihat untuk ditanya, bukan pelanggaran undang-undang secara automatik.
{red_block_bm}{yellow_block_bm}
Di bawah peraturan 26(3) Peraturan-Peraturan Hospital Swasta 2006, sila \
berikan bil terperinci bagi keseluruhan rawatan tanpa caj tambahan sekiranya \
belum dibekalkan. Saya memohon penjelasan bertulis bagi setiap item di atas \
dan invois yang dibetulkan jika berkenaan. Ini permohonan penjelasan, bukan \
tuduhan kesalahan.

{_CLOSING_BM}

Yang benar,
{patient}

---
{_DISCLAIMER_BM}
"""

    return _append_advisory_clauses({
        "hospital_letter": {
            "english": letter_english,
            "bahasa_malaysia": letter_bahasa_malaysia,
        },
    }, flagged_report)


def generate_template_letter(flagged_report: dict) -> dict:
    """Full pure-Python fallback (all 6 keys) -- convenience wrapper merging
    generate_template_short() and generate_template_letters()."""
    return {
        **generate_template_short(flagged_report),
        **generate_template_letters(flagged_report),
    }


def generate_itemised_bill_request(flagged_report: dict) -> dict:
    """Offline, ready-to-send request; a sparse bill needs no LLM speculation."""
    hospital = flagged_report.get("hospital_name") or "Private Hospital"
    patient = flagged_report.get("patient_name") or "Patient"
    bill_date = flagged_report.get("bill_date") or "Date not provided"
    invoice = flagged_report.get("invoice_number") or "not provided"
    english = f"""To the Billing Department / Patient Relations Officer,
{hospital}

Re: Request for an itemised bill — invoice {invoice}, dated {bill_date}

Dear Sir/Madam,

I am writing to request a complete itemised bill for my treatment. The bill available to me does not show enough individual charges to verify the professional fees, medicines, and other services. Please provide a breakdown covering the whole course of treatment, including each service or medicine, its quantity, unit price and charged amount, where applicable.

Regulation 26(3) of the Private Healthcare Facilities and Services (Private Hospitals and Other Private Healthcare Facilities) Regulations 2006 entitles a patient to obtain, upon request, itemised billing for the whole course of treatment at no extra cost. Please provide that bill at no additional charge and confirm when I may receive it.

This is a request for information, not an allegation about the charges. I would appreciate a written reply and will review the charges once I have the full breakdown.

Yours faithfully,
{patient}

---
{_DISCLAIMER}
"""
    bahasa = f"""Kepada Jabatan Bil / Pegawai Perhubungan Pesakit,
{hospital}

Perihal: Permohonan bil terperinci — invois {invoice}, bertarikh {bill_date}

Tuan/Puan,

Saya memohon bil terperinci bagi keseluruhan rawatan saya. Bil yang saya terima tidak menunjukkan caj individu yang mencukupi untuk menyemak fi profesional, ubat-ubatan dan perkhidmatan lain. Sila berikan pecahan bagi setiap perkhidmatan atau ubat, termasuk kuantiti, harga seunit dan amaun yang dicaj, jika berkenaan.

Peraturan 26(3) Peraturan-Peraturan Kemudahan dan Perkhidmatan Jagaan Kesihatan Swasta (Hospital Swasta dan Kemudahan Jagaan Kesihatan Swasta Lain) 2006 memberi pesakit hak untuk mendapatkan bil terperinci bagi keseluruhan rawatan atas permintaan tanpa caj tambahan. Sila berikan bil tersebut tanpa bayaran tambahan dan maklumkan bila saya boleh menerimanya.

Ini permohonan maklumat, bukan tuduhan berkenaan caj. Saya menghargai jawapan bertulis dan akan menyemak caj selepas menerima pecahan penuh.

Yang benar,
{patient}

---
{_DISCLAIMER_BM}
"""
    return {
        "bill_summary": "The bill does not provide enough separate charges for a reliable fee check. Request the full itemised bill first; no overcharge or refund is established from this summary.",
        "your_rights": "- Regulation 26(3) of the 2006 Private Hospitals Regulations gives patients an itemised bill for the whole course of treatment on request at no extra cost.\n- You can ask the billing department to clarify each charge.\n- If a formal grievance is referred to the licensee or person in charge, regulation 40(4) requires a reply within 10 working days after they receive it.",
        "action_steps": [
            "Send the itemised-bill request below to hospital billing or Patient Relations and keep proof of delivery.",
            "Once received, check each procedure, medicine, quantity and amount against your records.",
            "If the request remains unresolved, submit a formal written grievance to the hospital licensee or person in charge.",
        ],
        "hospital_letter": {"english": english, "bahasa_malaysia": bahasa},
        "escalation_guide": _ESCALATION_GUIDE,
        "verbal_script": f"Hello, I am calling about invoice {invoice} from {hospital}. Could you provide a full itemised bill for my treatment? Regulation 26(3) provides this on request at no extra cost. Please let me know when it will be available and how I can receive it. I would appreciate a written confirmation. Thank you.",
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def call_llm_with_retry(
    prompt: str, parse_fn: Callable[[str], dict], strict_reminder: str,
    num_predict: int = 2048, provider: str = "auto", cloud_consent: bool = False,
    cloud_prepared: bool = False,
) -> dict:
    """
    Try the chosen provider (and local fallback, see call_llm()) once; if the
    response doesn't parse (small models sometimes invent extra keys or
    truncate the JSON), retry once with a stricter, more explicit
    instruction before giving up.
    """
    try:
        raw = call_llm(prompt, num_predict=num_predict, provider=provider,
                       cloud_consent=cloud_consent, cloud_prepared=cloud_prepared)
        return parse_fn(raw)
    except Exception as e:
        print(f"First attempt failed: {e} — retrying with stricter prompt")

    raw = call_llm(strict_reminder + "\n\n" + prompt, num_predict=num_predict,
                   provider=provider, cloud_consent=cloud_consent,
                   cloud_prepared=cloud_prepared)
    return parse_fn(raw)


_STRICT_SHORT_REMINDER = (
    "IMPORTANT: Respond with ONLY a JSON object. No extra text, no markdown, "
    "no additional keys, no letters. The JSON must have EXACTLY these 5 "
    "keys: bill_summary, your_rights, action_steps, escalation_guide, "
    "verbal_script."
)

_STRICT_LETTERS_REMINDER = (
    "IMPORTANT: Respond with ONLY a JSON object. No extra text, no markdown, "
    "no additional keys. The JSON must have EXACTLY 1 key: hospital_letter "
    "(an object with exactly \"english\" and \"bahasa_malaysia\" keys)."
)


def generate_letter(flagged_report: dict, provider: str = "auto", mode: str = "inquiry",
                    cloud_consent: bool = False, private_context: str = "") -> dict:
    """
    Generate a patient empowerment package from a flag_bill() result, via
    two independent LLM calls (short sections, then letters) merged
    together. Local Ollama is the default; Groq requires explicit consent.
    Each section has a template fallback, so a working letters response is
    kept even if the short-sections call happened to fail, and vice versa.

    Always returns:
      {
        "bill_summary":      str,
        "your_rights":       str,
        "action_steps":      list[str],
        "hospital_letter":   {"english": str, "bahasa_malaysia": str},
        "escalation_guide":  str,
        "verbal_script":     str,
      }
    """
    if mode not in {"inquiry", "itemisation_request"}:
        raise ValueError("Unsupported letter mode")
    if provider not in {"auto", "local", "groq", "template"}:
        raise ValueError("Unsupported letter provider")
    if mode == "itemisation_request":
        return generate_itemised_bill_request(flagged_report)
    if provider == "template":
        return generate_template_letter(flagged_report)
    if provider == "groq" and not cloud_consent:
        raise PermissionError("Explicit cloud consent is required before contacting Groq")

    if provider == "groq":
        cloud_payload = build_cloud_payload(flagged_report)["requests"]
        short_prompt = cloud_payload[0]["messages"][0]["content"]
        letters_prompt = cloud_payload[2]["messages"][0]["content"]
    else:
        prompt = build_prompt(flagged_report)
        short_prompt = PROMPT_SHORT + "\n\n" + prompt
        letters_prompt = PROMPT_LETTERS + "\n\n" + prompt

    try:
        short_parsed = call_llm_with_retry(
            short_prompt, parse_short_response,
            _STRICT_SHORT_REMINDER, num_predict=1536, provider=provider,
            cloud_consent=cloud_consent, cloud_prepared=provider == "groq",
        )
        print("Short sections generated via LLM")
    except requests.exceptions.ConnectionError:
        print("Ollama not running — start it with: ollama serve")
        short_parsed = generate_template_short(flagged_report)
    except Exception as e:
        print(f"Short sections failed: {e} — using template")
        short_parsed = generate_template_short(flagged_report)

    try:
        letters_parsed = call_llm_with_retry(
            letters_prompt, parse_letters_response,
            _STRICT_LETTERS_REMINDER, num_predict=2048, provider=provider,
            cloud_consent=cloud_consent, cloud_prepared=provider == "groq",
        )
        print("Hospital letters generated via LLM")
    except requests.exceptions.ConnectionError:
        print("Ollama not running — start it with: ollama serve")
        letters_parsed = generate_template_letters(flagged_report)
    except Exception as e:
        print(f"Letters failed: {e} — using template")
        letters_parsed = generate_template_letters(flagged_report)

    result = {**short_parsed, **_append_advisory_clauses(letters_parsed, flagged_report)}
    return local_rehydrate(result, flagged_report, private_context) if provider == "groq" else result


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python letter_generator.py <flagged_report.json>")
        sys.exit(1)
    with open(sys.argv[1], encoding="utf-8") as f:
        report = json.load(f)
    result = generate_letter(report)
    print(json.dumps(result, indent=2, ensure_ascii=False))
