"""Save a browser-uploaded data file so Connect / onto/build can use its path.

Supported types match ontology.connect (tabular, DB files, Access, RDF).
Files with a wrong/missing extension that start with the SQLite header are
accepted as .sqlite.

Large files are streamed to disk (never fully buffered) and capped so a
multi-GB drop fails fast — paste the local path instead of uploading.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from ontology.connect import DB_FILES, FILE_TYPES
from ontology.rdf import RDF_TYPES

ACCESS_TYPES = {".accdb", ".mdb"}
SQLITE_HEADER = b"SQLite format 3\x00"
# Cap a single browser upload. Bigger sources must be pasted as a local path
# so Strata opens them in place (no copy through the browser).
MAX_UPLOAD_BYTES = 512 * 1024 * 1024
# Read/write chunk size for streaming saves.
CHUNK_BYTES = 8 * 1024 * 1024

ALLOWED_SUFFIXES = set(FILE_TYPES) | set(DB_FILES) | ACCESS_TYPES | set(RDF_TYPES)


class UploadError(ValueError):
    """User-facing upload failure."""


def human_bytes(n: int) -> str:
    """Short size label for errors (e.g. 13.2 GB)."""
    size = float(max(0, int(n)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{int(n)} B"


def too_large_message(size: int, limit: int = MAX_UPLOAD_BYTES) -> str:
    return (
        f"File is too large to upload through the browser "
        f"({human_bytes(size)}; limit {human_bytes(limit)}).\n"
        f"  Paste the full path instead (e.g. D:\\data\\shop.db) so Strata "
        f"opens the file in place without copying it."
    )


def uploads_dir(root: Path) -> Path:
    """Writable folder for uploads. Under STRATA_DATA_ROOTS when that is set."""
    from api import paths as api_paths

    roots = api_paths.allowed_roots()
    if roots:
        base = roots[0] / "strata-uploads"
    else:
        base = root / "data" / "uploads"
    base.mkdir(parents=True, exist_ok=True)
    return base.resolve()


def _safe_stem(name: str) -> str:
    stem = Path(name or "upload").stem
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "upload"
    return cleaned[:80]


def is_sqlite_bytes(head: bytes) -> bool:
    return head.startswith(SQLITE_HEADER) or head.startswith(b"SQLite format 3")


def resolve_suffix(filename: str, head: bytes) -> str:
    """Return a lowercase suffix including the dot, or raise UploadError."""
    suffix = Path(filename or "").suffix.lower()
    if suffix in ALLOWED_SUFFIXES:
        return suffix
    if is_sqlite_bytes(head):
        return ".sqlite"
    allowed = ", ".join(sorted(ALLOWED_SUFFIXES))
    raise UploadError(
        f"unsupported file type {suffix or '(none)'!r}\n"
        f"  Supported: {allowed}\n"
        f"  SQLite files are also accepted when the file content starts with "
        f"'SQLite format 3' even without a .db / .sqlite extension."
    )


def _dest_path(root: Path, filename: str, suffix: str) -> Path:
    folder = uploads_dir(root)
    from api import paths as api_paths
    api_paths.check(str(folder))
    return folder / f"{_safe_stem(filename)}_{uuid.uuid4().hex[:10]}{suffix}"


def _result(dest: Path, filename: str, suffix: str, nbytes: int) -> dict:
    from api import paths as api_paths
    api_paths.check(str(dest))
    return {
        "path": str(dest.resolve()),
        "name": _safe_stem(filename),
        "suffix": suffix,
        "bytes": nbytes,
    }


def save_upload(root: Path, filename: str, data: bytes) -> dict:
    """Write `data` under the uploads dir and return {path, name, suffix, bytes}."""
    if not data:
        raise UploadError("empty file")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError(too_large_message(len(data)))
    return _save_sync_stream(root, filename, _SyncChunks(data))


async def save_upload_async(root: Path, filename: str, upload) -> dict:
    """Stream a Starlette/FastAPI UploadFile to disk with a size cap."""
    head = await upload.read(32)
    if not head:
        raise UploadError("empty file")
    # Prefer declared size when the client sent it (fast reject before the copy).
    declared = getattr(upload, "size", None)
    if isinstance(declared, int) and declared > MAX_UPLOAD_BYTES:
        raise UploadError(too_large_message(declared))

    suffix = resolve_suffix(filename, head)
    dest = _dest_path(root, filename, suffix)
    written = 0
    try:
        with dest.open("wb") as out:
            out.write(head)
            written = len(head)
            if written > MAX_UPLOAD_BYTES:
                raise UploadError(too_large_message(written))
            while True:
                chunk = await upload.read(CHUNK_BYTES)
                if not chunk:
                    break
                written += len(chunk)
                if written > MAX_UPLOAD_BYTES:
                    raise UploadError(too_large_message(written))
                out.write(chunk)
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    if written == 0:
        raise UploadError("empty file")
    return _result(dest, filename, suffix, written)


class _SyncChunks:
    """Yield one blob as a single chunk (used by save_upload / tests)."""

    def __init__(self, data: bytes):
        self._data = data
        self._done = False

    def __iter__(self):
        return self

    def __next__(self) -> bytes:
        if self._done:
            raise StopIteration
        self._done = True
        return self._data


def _save_sync_stream(root: Path, filename: str, chunks) -> dict:
    it = iter(chunks)
    try:
        head = next(it)
    except StopIteration:
        raise UploadError("empty file") from None
    if not head:
        # skip empty leading chunks
        for head in it:
            if head:
                break
        else:
            raise UploadError("empty file")

    suffix = resolve_suffix(filename, head[:32])
    dest = _dest_path(root, filename, suffix)
    written = 0
    try:
        with dest.open("wb") as out:
            out.write(head)
            written = len(head)
            if written > MAX_UPLOAD_BYTES:
                raise UploadError(too_large_message(written))
            for chunk in it:
                if not chunk:
                    continue
                written += len(chunk)
                if written > MAX_UPLOAD_BYTES:
                    raise UploadError(too_large_message(written))
                out.write(chunk)
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    return _result(dest, filename, suffix, written)
