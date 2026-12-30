"""Extract and assess text from local resume files."""

from dataclasses import dataclass
from enum import StrEnum
import hashlib
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import unicodedata
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError
import pymupdf


MAX_RESUME_BYTES = 20 * 1024 * 1024
MAX_MANUAL_RESUME_BYTES = 10 * 1024 * 1024
MAX_DOCX_MEMBERS = 2000
MAX_DOCX_EXPANDED_BYTES = 50_000_000
MAX_PDF_PAGES = 200
MAX_EXTRACTED_CHARACTERS = 500_000


class InvalidResume(ValueError):
    """Fixed, safe diagnostics for rejected input documents."""


def validate_docx_archive(source) -> None:
    """Check ZIP metadata before python-docx allocates or parses any XML."""
    with ZipFile(source) as archive:
        members = archive.infolist()
        names = {member.filename for member in members}
        if (
            len(members) > MAX_DOCX_MEMBERS
            or len(names) != len(members)
            or not {"word/document.xml", "[Content_Types].xml", "_rels/.rels"} <= names
            or sum(member.file_size for member in members) > MAX_DOCX_EXPANDED_BYTES
        ):
            raise InvalidResume("DOCX archive has an invalid structure or exceeds safe limits.")
        for member in members:
            # ZipInfo may sanitize embedded NUL or normalize Windows separators.
            # Validate the original name before trusting that normalized value.
            name = member.orig_filename
            parts = name.rstrip("/").split("/")
            if (
                member.flag_bits & 1
                or member.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                or stat.S_ISLNK(member.external_attr >> 16)
                or "\\" in name or "\x00" in name
                or any(part in {"", ".", ".."} or ":" in part for part in parts)
            ):
                raise InvalidResume("DOCX archive contains unsupported or unsafe entries.")


def validate_pdf_document(document) -> None:
    if not document.is_pdf:
        raise InvalidResume("The file is not a PDF.")
    if document.needs_pass:
        raise InvalidResume("The PDF requires a password.")
    if document.is_repaired or not 1 <= document.page_count <= MAX_PDF_PAGES:
        raise InvalidResume("The PDF is damaged, empty, or exceeds the page limit.")


class ExtractionStatus(StrEnum):
    EXTRACTED = "extracted"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"


@dataclass(frozen=True)
class ExtractionResult:
    status: ExtractionStatus
    text: str = ""
    reason: str | None = None


def _read_pdf(path: Path) -> str:
    with pymupdf.open(path) as document:
        validate_pdf_document(document)
        parts = []
        size = 0
        for page in document:
            # Geometric left-to-right sorting reverses words in Persian lines.
            # Keep MuPDF's native reading order on pages with Arabic-script text.
            part = page.get_text(sort=True)
            if re.search(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufefc]", part):
                part = page.get_text(sort=False)
                # Fold contextual glyphs without changing Latin symbols or numbers.
                part = re.sub(r"[\ufb50-\ufdff\ufe70-\ufefc]+",
                              lambda m: unicodedata.normalize("NFKC", m.group()), part)
            size += len(part) + 2
            if size > MAX_EXTRACTED_CHARACTERS:
                raise InvalidResume("Resume exceeds the extracted text limit.")
            parts.append(part)
        return "\n\n".join(parts)


def _docx_text(blocks: list[Paragraph | Table]) -> list[str]:
    parts = []
    for block in blocks:
        if isinstance(block, Paragraph):
            parts.append(block.text)
            continue
        seen_cells = set()
        for row in block.rows:
            for cell in row.cells:
                if cell._tc in seen_cells:
                    continue
                seen_cells.add(cell._tc)
                parts.extend(_docx_text(list(cell.iter_inner_content())))
    return parts


def _read_docx(path: Path) -> str:
    validate_docx_archive(path)
    return "\n".join(_docx_text(list(Document(path).iter_inner_content())))


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def extract_resume(path: str | Path, *, min_text_characters: int = 40) -> ExtractionResult:
    """Read a PDF or DOCX and flag documents with sparse extractable text."""
    if min_text_characters < 1:
        raise ValueError("min_text_characters must be at least 1.")

    path = Path(path)
    reader = {".pdf": _read_pdf, ".docx": _read_docx}.get(path.suffix.lower())
    if reader is None:
        return ExtractionResult(ExtractionStatus.FAILED, reason="Use a PDF or DOCX file.")

    try:
        size = path.stat().st_size
        if size == 0:
            return ExtractionResult(ExtractionStatus.FAILED, reason="The file is empty.")
        if size > MAX_RESUME_BYTES:
            raise InvalidResume("Resume exceeds the 20 MiB size limit.")
        raw_text = reader(path)
        if not isinstance(raw_text, str) or re.search(r"[\x00\ud800-\udfff]", raw_text):
            raise InvalidResume("The parser returned invalid text. Review the original document.")
        if len(raw_text) > MAX_EXTRACTED_CHARACTERS:
            raise InvalidResume("Resume exceeds the extracted text limit.")
        text = _normalize(raw_text)
    except TimeoutError:
        return ExtractionResult(ExtractionStatus.FAILED, reason="Document extraction timed out. Retry processing.")
    except FileNotFoundError:
        return ExtractionResult(ExtractionStatus.FAILED, reason="The file does not exist.")
    except InvalidResume as error:
        return ExtractionResult(ExtractionStatus.FAILED, reason=str(error))
    except (
        OSError, pymupdf.FileDataError, PackageNotFoundError, BadZipFile,
        XMLSyntaxError, KeyError, ValueError, RuntimeError, NotImplementedError, RecursionError,
    ):
        return ExtractionResult(ExtractionStatus.FAILED, reason="Could not read the document.")

    if sum(character.isalnum() for character in text) < min_text_characters:
        return ExtractionResult(
            ExtractionStatus.NEEDS_REVIEW,
            text=text,
            reason="Too little extractable text. Review the original document.",
        )
    return ExtractionResult(ExtractionStatus.EXTRACTED, text=text)


def archived_resume_digest(resume_path: str | None) -> str | None:
    """Legacy names may have no content digest."""
    if not isinstance(resume_path, str):
        return None
    _, separator, digest = PureWindowsPath(resume_path).stem.rpartition("-")
    return digest if separator and re.fullmatch(r"[a-f0-9]{64}", digest) else None


def resolve_archived_resume(root: Path, resume_path: str | None) -> Path | None:
    """Resolve a readable archive-relative regular file without following links."""
    if not isinstance(resume_path, str) or not resume_path or "\\" in resume_path or "\x00" in resume_path:
        return None
    relative = PureWindowsPath(resume_path)
    raw_parts = resume_path.split("/")
    if (
        relative.anchor or relative.drive or not relative.parts
        or any(part in {"", ".", ".."} for part in raw_parts)
        or any(":" in part for part in raw_parts)
    ):
        return None
    try:
        root_path = Path(root).absolute()
        # Reject redirected ancestors as well as a redirected archive root.
        cursor = Path(root_path.anchor)
        for part in root_path.parts[1:]:
            cursor = cursor / part
            if cursor.is_symlink() or cursor.is_junction():
                return None
        root = root_path.resolve(strict=True)
        if not root.is_dir():
            return None

        candidate = root
        for part in raw_parts:
            candidate = candidate / part
            if candidate.is_symlink() or candidate.is_junction():
                return None

        path = candidate.resolve(strict=True)
        metadata = path.stat(follow_symlinks=False)
        if (
            path.is_relative_to(root)
            and stat.S_ISREG(metadata.st_mode)
            and os.access(path, os.R_OK)
        ):
            digest = archived_resume_digest(resume_path)
            if digest is not None:
                if not 0 < metadata.st_size <= MAX_RESUME_BYTES:
                    return None
                with path.open("rb") as source:
                    if hashlib.file_digest(source, "sha256").hexdigest() != digest:
                        return None
            return path
    except (OSError, RuntimeError, ValueError):
        return None
    return None
