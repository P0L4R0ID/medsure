"""Upload route accepts both formats and preserves CORS on unexpected errors."""

import tempfile
from unittest.mock import patch

import pytest
from fastapi import UploadFile
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import Headers, MutableHeaders

import main
from test_upload_security import run_upload_without_windows_loop


@pytest.mark.parametrize("filename,content", [
    ("bill.pdf", b"%PDF-1.4"),
    ("bill.jpg", b"synthetic image bytes"),
])
def test_upload_accepts_pdf_and_image(filename, content):
    extracted = {"pages": 1, "line_items": [], "raw_text": "", "total_lines_extracted": 0}
    with tempfile.SpooledTemporaryFile(max_size=len(content) + 1) as backing_file:
        backing_file.write(content)
        backing_file.seek(0)
        file = UploadFile(file=backing_file, filename=filename)
        with patch.object(main, "process_bill", return_value=extracted) as ocr:
            response = run_upload_without_windows_loop(file)

    assert response["status"] == "review_required"
    assert response["file_info"]["filename"] == filename
    ocr.assert_called_once()


def test_unhandled_upload_error_returns_json_with_cors_headers():
    handler = main.unhandled_exception(None, RuntimeError("unexpected upload error"))
    with pytest.raises(StopIteration) as completed:
        handler.send(None)
    response = completed.value.value
    assert response.status_code == 500
    assert response.body == b'{"detail":"unexpected upload error"}'
    # The app is wrapped outside FastAPI's ServerErrorMiddleware. Applying
    # its actual CORS header function to a 500 verifies the allowed origin.
    assert isinstance(main.app, CORSMiddleware)
    assert Exception in main.app.app.exception_handlers
    message = {"type": "http.response.start", "status": 500, "headers": []}
    main.app.allow_explicit_origin(MutableHeaders(scope=message), "http://localhost:5173")
    assert Headers(raw=message["headers"])["access-control-allow-origin"] == "http://localhost:5173"
