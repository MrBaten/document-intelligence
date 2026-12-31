import hashlib
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

from app.core.config import get_settings
from app.schemas.pipeline import DocumentError

CHUNK_BYTES = 1024 * 1024


def stored_path(stored_name: str) -> Path:
    return get_settings().storage_dir / stored_name[:2] / stored_name


def save_upload(source: BinaryIO) -> tuple[str, int, str]:
    """Copies the upload under a generated name. Returns the name, size and SHA-256."""
    stored_name = uuid4().hex
    path = stored_path(stored_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    limit = get_settings().max_upload_bytes
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("xb") as target:
            while chunk := source.read(CHUNK_BYTES):
                size += len(chunk)
                if size > limit:
                    raise DocumentError(
                        "file_too_large", f"The file is larger than {limit // 1024**2} MB."
                    )
                digest.update(chunk)
                target.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return stored_name, size, digest.hexdigest()


def delete_stored(stored_name: str) -> None:
    stored_path(stored_name).unlink(missing_ok=True)
