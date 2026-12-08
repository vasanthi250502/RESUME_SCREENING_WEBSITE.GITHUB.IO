"""Resume file validation, PDF/DOCX text extraction, and candidate metadata parsing."""

import io
import re
import zipfile
from typing import Dict, List, Optional

import docx
import pymupdf

ALLOWED_EXTENSIONS = {"pdf", "docx"}
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB per file
MIN_READABLE_ALNUM_CHARS = 40


class ResumeValidationError(ValueError):
    """Raised when an uploaded file fails extension, size, or format validation."""


class ResumeExtractionError(ValueError):
    """Raised when text cannot be reliably extracted from a resume file."""


def get_file_extension(filename: str) -> str:
    """Return lowercase extension without leading dot, or empty string."""
    if "." not in filename:
        return ""
    return filename.rsplit(".", 1)[1].strip().lower()


def validate_file_upload(filename: str, file_bytes: bytes) -> str:
    """Validate filename extension, non-empty size, max size, and file signature."""
    if not filename:
        raise ResumeValidationError("No file name was provided.")

    ext = get_file_extension(filename)
    if ext not in ALLOWED_EXTENSIONS:
        raise ResumeValidationError(
            f"Unsupported file type '.{ext or 'unknown'}'. Only PDF and DOCX files are allowed."
        )

    size = len(file_bytes)
    if size == 0:
        raise ResumeValidationError("The uploaded file is empty (0 bytes).")
    if size > MAX_FILE_SIZE_BYTES:
        max_mb = MAX_FILE_SIZE_BYTES // (1024 * 1024)
        raise ResumeValidationError(f"File exceeds the {max_mb} MB maximum allowed size.")

    if ext == "pdf":
        if not file_bytes.lstrip().startswith(b"%PDF-"):
            raise ResumeValidationError(
                "Invalid PDF file signature. Please upload a genuine PDF document."
            )
    elif ext == "docx":
        if not file_bytes.startswith(b"PK"):
            raise ResumeValidationError(
                "Invalid DOCX file signature. Please upload a genuine DOCX document."
            )
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
                if "word/document.xml" not in zf.namelist():
                    raise ResumeValidationError(
                        "The uploaded file is not a valid Word (.docx) document."
                    )
        except zipfile.BadZipFile as exc:
            raise ResumeValidationError("The uploaded DOCX file is corrupted.") from exc

    return ext


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """Extract readable text from a PDF using PyMuPDF."""
    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise ResumeExtractionError(
            "Unable to open PDF file. The document may be corrupted."
        ) from exc

    try:
        if doc.needs_pass:
            raise ResumeExtractionError(
                "This PDF is password-protected. Please upload an unlocked PDF."
            )
        pages_text: List[str] = []
        for page in doc:
            page_text = page.get_text("text") or ""
            if page_text.strip():
                pages_text.append(page_text)
        combined = "\n".join(pages_text).strip()
    finally:
        doc.close()

    alnum_count = len(re.findall(r"[A-Za-z0-9]", combined))
    if alnum_count < MIN_READABLE_ALNUM_CHARS:
        raise ResumeExtractionError(
            "Text extraction was unsuccessful. The uploaded PDF appears to be scanned, "
            "image-only, or contains insufficient readable text."
        )

    return combined


def extract_text_from_docx(file_bytes: bytes) -> str:
    """Extract readable text from DOCX paragraphs and tables using python-docx."""
    try:
        document = docx.Document(io.BytesIO(file_bytes))
    except Exception as exc:
        raise ResumeExtractionError(
            "Unable to read DOCX file. The document may be corrupted."
        ) from exc

    chunks: List[str] = []
    seen = set()

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text and text not in seen:
            chunks.append(text)
            seen.add(text)

    for table in document.tables:
        for row in table.rows:
            row_cells: List[str] = []
            for cell in row.cells:
                cell_text = " ".join(p.text.strip() for p in cell.paragraphs if p.text.strip())
                if cell_text and cell_text not in row_cells:
                    row_cells.append(cell_text)
            if row_cells:
                line = " | ".join(row_cells)
                if line not in seen:
                    chunks.append(line)
                    seen.add(line)

    combined = "\n".join(chunks).strip()
    alnum_count = len(re.findall(r"[A-Za-z0-9]", combined))
    if alnum_count < MIN_READABLE_ALNUM_CHARS:
        raise ResumeExtractionError(
            "Text extraction was unsuccessful. The uploaded DOCX contains insufficient readable text."
        )

    return combined


def extract_resume_text(file_bytes: bytes, file_type: str) -> str:
    """Dispatch text extraction based on validated file type."""
    if file_type == "pdf":
        return extract_text_from_pdf(file_bytes)
    if file_type == "docx":
        return extract_text_from_docx(file_bytes)
    raise ResumeValidationError(f"Unsupported file type: {file_type}")


_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)"
)
_EXPERIENCE_PATTERNS = [
    re.compile(r"(\d+(?:\.\d+)?)\s*\+?\s*years?\s+(?:of\s+)?(?:professional\s+|work\s+|relevant\s+)?experience", re.I),
    re.compile(r"experience\s*[:\-]\s*(\d+(?:\.\d+)?)\s*\+?\s*years?", re.I),
    re.compile(r"over\s+(\d+(?:\.\d+)?)\s+years?\s+(?:of\s+)?experience", re.I),
]

_NON_NAME_WORDS = {
    "resume",
    "curriculum",
    "vitae",
    "cv",
    "profile",
    "summary",
    "objective",
    "contact",
    "email",
    "phone",
    "mobile",
    "address",
    "linkedin",
    "github",
    "portfolio",
    "experience",
    "education",
    "skills",
    "projects",
    "certifications",
    "languages",
    "references",
    "page",
    "confidential",
}


def _looks_like_name(line: str) -> bool:
    """Heuristically check whether a resume header line represents a person's name."""
    cleaned = line.strip(" |•·-–—:\t")
    if not cleaned or len(cleaned) < 3 or len(cleaned) > 60:
        return False
    lower = cleaned.lower()
    if any(tok in lower for tok in ("@", "http", "www.", ".com", ".org", ".net", ".io")):
        return False
    if re.search(r"\d", cleaned):
        return False

    words = cleaned.split()
    if not (2 <= len(words) <= 4):
        return False

    if any(w.strip(".,").lower() in _NON_NAME_WORDS for w in words):
        return False

    for word in words:
        stripped = word.strip(".,'-")
        if not stripped or not re.fullmatch(r"[A-Za-z]+", stripped):
            return False

    return True


def _normalize_name(name: str) -> str:
    """Format ALL-CAPS names cleanly while preserving mixed-case names."""
    cleaned = " ".join(name.strip(" |•·-–—:\t").split())
    if cleaned.isupper():
        return cleaned.title()
    return cleaned


def extract_candidate_info(text: str, original_filename: str = "") -> Dict[str, Optional[str]]:
    """Extract candidate name, email, phone, and stated years of experience from resume text."""
    email_match = _EMAIL_RE.search(text)
    email = email_match.group(0).strip() if email_match else ""

    phone_match = _PHONE_RE.search(text)
    phone = phone_match.group(0).strip() if phone_match else ""

    name = ""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for line in lines[:15]:
        segments = [seg.strip() for seg in re.split(r"\s*[|•·]\s*", line) if seg.strip()]
        for seg in segments:
            if _looks_like_name(seg):
                name = _normalize_name(seg)
                break
        if name:
            break

    if not name:
        name = "Unknown Candidate"

    experience_years: Optional[float] = None
    found_years: List[float] = []
    for pattern in _EXPERIENCE_PATTERNS:
        for match in pattern.finditer(text):
            try:
                val = float(match.group(1))
                if 0 <= val <= 50:
                    found_years.append(val)
            except (TypeError, ValueError):
                continue
    if found_years:
        experience_years = max(found_years)

    return {
        "name": name,
        "email": email,
        "phone": phone,
        "experience_years": experience_years,
    }
