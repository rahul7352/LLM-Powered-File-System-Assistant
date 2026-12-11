"""File system tools for resume processing (Part A).

Every tool returns plain, JSON-serialisable data and never raises: failures are
reported as ``{"success": False, "error": "..."}`` so an LLM can read the error
and recover. All paths are confined to a base directory (default: the current
working directory) so a model cannot read or write arbitrary locations.
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

SUPPORTED_EXTENSIONS = {".txt", ".pdf", ".docx"}
_BASE_DIR: Path = Path(os.environ.get("FS_TOOLS_BASE_DIR", Path.cwd())).resolve()

PathLike = Union[str, os.PathLike]


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def set_base_dir(path: PathLike) -> None:
    """Set the directory that all tool paths are confined to."""
    global _BASE_DIR
    _BASE_DIR = Path(path).resolve()


def get_base_dir() -> Path:
    """Return the current base directory."""
    return _BASE_DIR


def _resolve_safe(path: PathLike) -> Path:
    """Resolve ``path`` against the base dir; raise ValueError if it escapes it."""
    if path is None or str(path).strip() == "":
        raise ValueError("Path must not be empty.")
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = _BASE_DIR / candidate
    resolved = candidate.resolve()
    if resolved != _BASE_DIR and _BASE_DIR not in resolved.parents:
        raise ValueError(f"Access denied: '{path}' is outside the allowed directory.")
    return resolved


def _error(message: str, **extra: Any) -> Dict[str, Any]:
    return {"success": False, "error": message, **extra}


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds")


def _read_txt(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="latin-1")


def _read_pdf(path: Path) -> tuple[str, int]:
    from pypdf import PdfReader  # imported lazily so TXT works without it

    reader = PdfReader(str(path))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("PDF is password protected.")
    pages = [(page.extract_text() or "") for page in reader.pages]
    return "\n".join(pages).strip(), len(reader.pages)


def _read_docx(path: Path) -> str:
    from docx import Document  # imported lazily

    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


# --------------------------------------------------------------------------- #
# Tool 1: read_file
# --------------------------------------------------------------------------- #
def read_file(filepath: str) -> Dict[str, Any]:
    """Read a PDF, TXT or DOCX file and return its text plus metadata.

    Returns:
        On success: {"success": True, "filepath", "filename", "content",
        "metadata": {file_type, size_bytes, modified, char_count, word_count,
        page_count (PDF only)}, "warnings": [...]}.
        On failure: {"success": False, "error": "..."}.
    """
    try:
        path = _resolve_safe(filepath)
    except ValueError as exc:
        return _error(str(exc), filepath=filepath)

    if not path.exists():
        return _error(f"File not found: {filepath}", filepath=filepath)
    if not path.is_file():
        return _error(f"Not a file: {filepath}", filepath=filepath)

    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return _error(
            f"Unsupported file type '{ext}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}",
            filepath=filepath,
        )

    metadata: Dict[str, Any] = {"file_type": ext.lstrip(".")}
    try:
        if ext == ".txt":
            content = _read_txt(path)
        elif ext == ".pdf":
            content, pages = _read_pdf(path)
            metadata["page_count"] = pages
        else:
            content = _read_docx(path)
    except ImportError as exc:
        return _error(f"Missing dependency: {exc}. Run pip install -r requirements.txt",
                      filepath=filepath)
    except Exception as exc:  # corrupt / encrypted / malformed files
        return _error(f"Could not parse {ext} file: {exc}", filepath=filepath)

    stat = path.stat()
    metadata.update(
        size_bytes=stat.st_size,
        modified=_iso(stat.st_mtime),
        char_count=len(content),
        word_count=len(content.split()),
    )
    warnings: List[str] = []
    if not content.strip():
        warnings.append("No text could be extracted (file is empty or a scanned image).")

    return {
        "success": True,
        "filepath": str(path.relative_to(_BASE_DIR)) if _BASE_DIR in path.parents else str(path),
        "filename": path.name,
        "content": content,
        "metadata": metadata,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------- #
# Tool 2: list_files
# --------------------------------------------------------------------------- #
def list_files(directory: str, extension: Optional[str] = None) -> List[Dict[str, Any]]:
    """List files in a directory, optionally filtered by extension.

    ``extension`` may be given as "pdf" or ".pdf" (case-insensitive).

    Returns:
        A list of {"name", "path", "size_bytes", "modified"} dicts sorted by name.
        On failure, a one-item list: [{"success": False, "error": "..."}].
    """
    try:
        path = _resolve_safe(directory)
    except ValueError as exc:
        return [_error(str(exc))]
    if not path.exists():
        return [_error(f"Directory not found: {directory}")]
    if not path.is_dir():
        return [_error(f"Not a directory: {directory}")]

    wanted = None
    if extension:
        wanted = "." + extension.strip().lower().lstrip(".")

    results: List[Dict[str, Any]] = []
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                if not entry.is_file():
                    continue
                if wanted and Path(entry.name).suffix.lower() != wanted:
                    continue
                stat = entry.stat()
                results.append({
                    "name": entry.name,
                    "path": str(Path(entry.path).resolve().relative_to(_BASE_DIR)),
                    "size_bytes": stat.st_size,
                    "modified": _iso(stat.st_mtime),
                })
    except OSError as exc:
        return [_error(f"Could not list directory: {exc}")]

    return sorted(results, key=lambda f: f["name"].lower())


# --------------------------------------------------------------------------- #
# Tool 3: write_file
# --------------------------------------------------------------------------- #
def write_file(filepath: str, content: str, overwrite: bool = True) -> Dict[str, Any]:
    """Write text to a file (UTF-8), creating parent directories if needed.

    Args:
        filepath: Destination path (inside the base directory).
        content: Text to write.
        overwrite: If False and the file already exists, nothing is written and an
            error is returned. Defaults to True (plain write, as in the brief).

    Returns:
        {"success": True, "filepath", "bytes_written", "overwritten"} or
        {"success": False, "error"}.
    """
    try:
        path = _resolve_safe(filepath)
    except ValueError as exc:
        return _error(str(exc), filepath=filepath)
    if not isinstance(content, str):
        return _error("Content must be a string.", filepath=filepath)
    if path.exists() and path.is_dir():
        return _error(f"'{filepath}' is a directory.", filepath=filepath)

    existed = path.exists()
    if existed and not overwrite:
        return _error(
            f"File already exists: {filepath}. Nothing was written. "
            "Choose a different filename, or call again with overwrite=true to replace it.",
            filepath=filepath,
            already_exists=True,
        )

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode("utf-8")
        path.write_bytes(data)
    except OSError as exc:
        return _error(f"Could not write file: {exc}", filepath=filepath)

    return {
        "success": True,
        "filepath": str(path.relative_to(_BASE_DIR)),
        "bytes_written": len(data),
        "overwritten": existed,
    }


# --------------------------------------------------------------------------- #
# Tool 4: search_in_file
# --------------------------------------------------------------------------- #
def search_in_file(
    filepath: str,
    keyword: str,
    context_chars: int = 100,
    max_matches: int = 50,
) -> Dict[str, Any]:
    """Case-insensitive keyword search that returns matches with surrounding text.

    Returns:
        {"success": True, "filepath", "keyword", "match_count", "returned",
        "matches": [{"line", "position", "context"}]} or an error dict.
        ``match_count`` is the total; ``matches`` is capped at ``max_matches``.
    """
    if not isinstance(keyword, str) or not keyword.strip():
        return _error("Keyword must be a non-empty string.", filepath=filepath)

    doc = read_file(filepath)
    if not doc["success"]:
        return doc

    text = doc["content"]
    matches: List[Dict[str, Any]] = []
    total = 0
    for m in re.finditer(re.escape(keyword), text, flags=re.IGNORECASE):
        total += 1
        if len(matches) < max_matches:
            start = max(0, m.start() - context_chars)
            end = min(len(text), m.end() + context_chars)
            matches.append({
                "line": text.count("\n", 0, m.start()) + 1,
                "position": m.start(),
                "context": text[start:end].replace("\n", " ").strip(),
            })

    return {
        "success": True,
        "filepath": doc["filepath"],
        "keyword": keyword,
        "match_count": total,
        "returned": len(matches),
        "matches": matches,
    }