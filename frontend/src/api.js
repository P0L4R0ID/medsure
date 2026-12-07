import { resolveApiBaseUrl } from './apiBase.js';

// Production builds use the Render origin supplied by Vercel. Local dev can
// keep talking to the separately running FastAPI server without an env file.
const API_BASE = resolveApiBaseUrl(import.meta.env.VITE_API_BASE_URL, import.meta.env.DEV);
const API_HINT = import.meta.env.DEV
  ? 'Start the backend with: uvicorn main:app --reload --port 8000'
  : 'Check VITE_API_BASE_URL on Vercel and CORS_ORIGINS on Render.';
const FACILITY_TYPE = 'private_hospital';

/**
 * Upload a bill file to the backend for OCR -> match -> flag -> letter
 * generation. Throws an Error whose `.message` and `.hint` mirror the
 * backend's { status: "error", message, hint? } error shape so callers can
 * show both fields directly.
 */
export async function uploadBill(file) {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("facility_type", FACILITY_TYPE);

  let response;
  try {
    response = await fetch(`${API_BASE}/upload`, {
      method: "POST",
      body: formData,
    });
  } catch {
    const err = new Error(
      "Could not reach the MedSure API."
    );
    err.hint = API_HINT;
    throw err;
  }

  let body;
  try {
    body = await response.json();
  } catch {
    const err = new Error(`Server returned an unexpected response (HTTP ${response.status}).`);
    throw err;
  }

  if (!response.ok || body.status === "error") {
    const err = new Error(body.message || `Request failed (HTTP ${response.status}).`);
    err.hint = body.hint;
    err.step = body.step;
    throw err;
  }

  return body;
}

export async function analyseBill(reviewedBill) {
  let response;
  try {
    response = await fetch(`${API_BASE}/analyse`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...reviewedBill, facility_type: FACILITY_TYPE }),
    });
  } catch {
    throw new Error(`Could not reach the MedSure API. ${API_HINT}`);
  }
  const body = await response.json();
  if (!response.ok || body.status === 'error') {
    throw new Error(body.message || `Analysis failed (HTTP ${response.status}).`);
  }
  return body;
}

export async function previewCloudPayload(reviewedBill) {
  const response = await fetch(`${API_BASE}/privacy-preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(reviewedBill),
  })
  const body = await response.json()
  if (!response.ok || body.status !== 'success') {
    throw new Error(body.message || `Privacy preview failed (HTTP ${response.status}).`)
  }
  return body
}

export async function regenerateLetter(reviewedBill) {
  const response = await fetch(`${API_BASE}/regenerate-letter`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(reviewedBill),
  })
  const body = await response.json()
  if (!response.ok || body.status !== 'success') {
    throw new Error(body.message || `Letter regeneration failed (HTTP ${response.status}).`)
  }
  return body
}

export async function loadDemoSample() {
  const response = await fetch(`${API_BASE}/demo/sample`);
  const body = await response.json();
  if (!response.ok || body.status !== 'success' || body.sample_demo !== true) {
    throw new Error(body.message || `Could not load the synthetic sample. ${API_HINT}`);
  }
  return body;
}
