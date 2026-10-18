"""PDF validation + optimisation helpers."""
import io

import pikepdf
from django.conf import settings
from django.core.files.base import ContentFile
from pikepdf import ObjectStreamMode

# Reuses MAX_UPLOAD_SIZE from settings.py (5 MB)
MAX_UPLOAD_BYTES = getattr(settings, "MAX_UPLOAD_SIZE", 5 * 1024 * 1024)


def optimize_pdf(uploaded):
    """
    Validate and losslessly shrink an uploaded PDF.
    Returns a ContentFile ready to be saved, or raises ValueError.
    """
    uploaded.seek(0)
    raw = uploaded.read()

    if not raw.startswith(b"%PDF-"):
        raise ValueError("File is not a valid PDF.")

    try:
        with pikepdf.open(io.BytesIO(raw)) as pdf:
            pdf.remove_unreferenced_resources()
            out = io.BytesIO()
            pdf.save(
                out,
                compress_streams=True,
                recompress_flate=True,
                object_stream_mode=ObjectStreamMode.generate,
            )
    except pikepdf.PasswordError:
        raise ValueError("Password-protected PDFs are not allowed.")
    except pikepdf.PdfError:
        raise ValueError("PDF file is corrupt or unreadable.")

    optimized = out.getvalue()
    data = optimized if len(optimized) < len(raw) else raw
    return ContentFile(data, name=uploaded.name)