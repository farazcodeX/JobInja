"""Extract and assess text from local resume files."""

from dataclasses import dataclass
from enum import StrEnum
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import unicodedata
from zipfile import BadZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError
import pymupdf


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
        if not document.is_pdf:
            raise ValueError("The file is not a PDF.")
        if document.needs_pass:
            raise ValueError("The PDF requires a password.")
        return "\n\n".join(page.get_text(sort=True) for page in document)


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
        if path.stat().st_size == 0:
            return ExtractionResult(ExtractionStatus.FAILED, reason="The file is empty.")
        text = _normalize(reader(path))
    except FileNotFoundError:
        return ExtractionResult(ExtractionStatus.FAILED, reason="The file does not exist.")
    except ValueError as error:
        return ExtractionResult(ExtractionStatus.FAILED, reason=str(error))
    except (
        OSError, pymupdf.FileDataError, PackageNotFoundError, BadZipFile,
        XMLSyntaxError, KeyError,
    ):
        return ExtractionResult(ExtractionStatus.FAILED, reason="Could not read the document.")

    if sum(character.isalnum() for character in text) < min_text_characters:
        return ExtractionResult(
            ExtractionStatus.NEEDS_REVIEW,
            text=text,
            reason="Too little extractable text. Review the original document.",
        )
    return ExtractionResult(ExtractionStatus.EXTRACTED, text=text)


def resolve_archived_resume(root: Path, resume_path: str | None) -> Path | None:
    """Resolve a readable archive-relative regular file without following links."""
    if not isinstance(resume_path, str) or not resume_path or "\\\\" in resume_path or "\\x00" in resume_path:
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
        if (
            path.is_relative_to(root)
            and stat.S_ISREG(path.stat(follow_symlinks=False).st_mode)
            and os.access(path, os.R_OK)
        ):
            return path
    except (OSError, RuntimeError, ValueError):
        return None
    return None
