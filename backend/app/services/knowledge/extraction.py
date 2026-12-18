"""Text extraction. Supports .txt/.md and text-based PDFs (scanned PDFs need OCR: not supported)."""
import io

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_BYTES = 10 * 1024 * 1024


class ExtractionError(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ExtractionError("File exceeds 10 MB")
    name = filename.lower()
    if name.endswith((".txt", ".md")):
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ExtractionError("Text files must be UTF-8")
    if name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(data))
            text = "\n\n".join((p.extract_text() or "") for p in reader.pages)
        except (PyPdfError, ValueError, KeyError) as e:
            raise ExtractionError(f"Could not read PDF: {e}")
        if not text.strip():
            raise ExtractionError("No extractable text (scanned PDF? OCR is not supported)")
        return text
    raise ExtractionError("Unsupported file type; use .txt, .md or .pdf")
