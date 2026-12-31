"""Decides what a file is from its content. The name is only used to spot a mismatch."""

import mmap
import struct
import zipfile
import zlib
from pathlib import Path

from app.core.config import get_settings
from app.ingestion.delimited import looks_like_csv
from app.ingestion.spreadsheets import open_xls
from app.schemas.pipeline import DocumentError, FileType

EXTENSIONS = {
    ".pdf": FileType.PDF,
    ".jpg": FileType.JPG,
    ".jpeg": FileType.JPG,
    ".png": FileType.PNG,
    ".tif": FileType.TIFF,
    ".tiff": FileType.TIFF,
    ".xlsx": FileType.XLSX,
    ".xls": FileType.XLS,
    ".csv": FileType.CSV,
}
MACRO_EXTENSIONS = {".xlsm", ".xltm", ".xlam", ".docm", ".pptm"}

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_MAGIC = b"PK\x03\x04"
TIFF_MAGICS = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
XLSX_WORKBOOK_TYPE = b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"

MAX_ZIP_ENTRIES = 10_000
MAX_CONTENT_TYPES_BYTES = 5 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024
ZIP_ERRORS = (
    zipfile.BadZipFile,
    zlib.error,
    struct.error,
    EOFError,
    NotImplementedError,
    OSError,
    ValueError,
)
LOCAL_HEADER = struct.Struct("<4s5H3I2H")


def detect_file_type(path: Path, filename: str) -> FileType:
    """Return the real type of the file, or raise DocumentError if it cannot be accepted."""
    if path.stat().st_size == 0:
        raise DocumentError("empty_file", "The file is empty.")

    extension = Path(filename).suffix.lower()
    if extension in MACRO_EXTENSIONS:
        raise _macro_error()
    expected = EXTENSIONS.get(extension)
    if expected is None:
        raise DocumentError(
            "unsupported_file_type",
            "This file type is not supported. Upload PDF, JPG, PNG, TIFF, XLSX, XLS or CSV.",
        )

    actual = _type_from_content(path)
    if actual is None:
        raise DocumentError(
            "file_type_mismatch",
            f"The file is named {extension} but its content is not a valid "
            f"{expected.value.upper()} file.",
        )
    if actual != expected:
        raise DocumentError(
            "file_type_mismatch",
            f"The file is named {extension} but its content is {actual.value.upper()}.",
        )
    return actual


def _type_from_content(path: Path) -> FileType | None:
    with path.open("rb") as file:
        head = file.read(1024)
    # The PDF header may be preceded by a few stray bytes.
    if b"%PDF-" in head:
        return FileType.PDF
    if head.startswith(b"\xff\xd8\xff"):
        return FileType.JPG
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return FileType.PNG
    if head.startswith(TIFF_MAGICS):
        return FileType.TIFF
    if head.startswith(ZIP_MAGIC):
        _check_xlsx(path)
        return FileType.XLSX
    if head.startswith(OLE_MAGIC):
        _check_xls(path)
        return FileType.XLS
    return FileType.CSV if looks_like_csv(path) else None


def _macro_error() -> DocumentError:
    return DocumentError(
        "macro_file", "Files with macros are not accepted. Save a copy without macros."
    )


def _check_xlsx(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            _check_unpacked_size(path, archive)
            names = set(archive.namelist())
            if "[Content_Types].xml" not in names:
                raise DocumentError(
                    "unsupported_file_type", "ZIP archives are not supported. Upload the documents."
                )
            if archive.getinfo("[Content_Types].xml").file_size > MAX_CONTENT_TYPES_BYTES:
                raise DocumentError("corrupted_file", "The workbook is damaged.")
            content_types = archive.read("[Content_Types].xml")
    except ZIP_ERRORS as error:
        raise DocumentError("corrupted_file", "The workbook is damaged or incomplete.") from error

    has_macros = any(name.lower().endswith("vbaproject.bin") for name in names)
    if has_macros or b"macroenabled" in content_types.lower():
        raise _macro_error()
    if XLSX_WORKBOOK_TYPE not in content_types:
        raise DocumentError(
            "unsupported_file_type", "This Office file is not an Excel workbook (XLSX)."
        )


def _check_unpacked_size(path: Path, archive: zipfile.ZipFile) -> None:
    """Unpack every entry in small pieces and count the bytes, because headers can lie."""
    limit = get_settings().max_unpacked_bytes
    too_large = DocumentError(
        "unpacked_too_large", "The workbook is too large once unpacked and was not opened."
    )
    entries = archive.infolist()
    if len(entries) > MAX_ZIP_ENTRIES or sum(entry.file_size for entry in entries) > limit:
        raise too_large
    total = 0
    with path.open("rb") as file:
        for entry in entries:
            if entry.flag_bits & 0x1:
                raise DocumentError(
                    "encrypted_file", "The workbook is password protected. Remove the password."
                )
            size = _unpacked_size(file, entry, limit - total)
            if size is None:
                raise too_large
            if size != entry.file_size:
                raise DocumentError("corrupted_file", "The workbook is damaged.")
            total += size


def _unpacked_size(file, entry: zipfile.ZipInfo, budget: int) -> int | None:
    """Real unpacked size of one entry, or None once it exceeds the budget."""
    file.seek(entry.header_offset)
    header = LOCAL_HEADER.unpack(file.read(LOCAL_HEADER.size))
    if header[0] != ZIP_MAGIC:
        raise zipfile.BadZipFile("missing local header")
    file.seek(header[9] + header[10], 1)

    if entry.compress_type == zipfile.ZIP_STORED:
        return entry.compress_size if entry.compress_size <= budget else None
    if entry.compress_type != zipfile.ZIP_DEFLATED:
        raise zipfile.BadZipFile("unexpected compression method")

    inflater = zlib.decompressobj(-zlib.MAX_WBITS)
    remaining = entry.compress_size
    size = 0
    while remaining > 0 and not inflater.eof:
        chunk = file.read(min(CHUNK_BYTES, remaining))
        if not chunk:
            raise EOFError("archive ends early")
        remaining -= len(chunk)
        while chunk and not inflater.eof:
            size += len(inflater.decompress(chunk, CHUNK_BYTES))
            if size > budget:
                return None
            chunk = inflater.unconsumed_tail
    while not inflater.eof:
        piece = inflater.decompress(b"", CHUNK_BYTES)
        if not piece:
            raise EOFError("compressed data ends early")
        size += len(piece)
        if size > budget:
            return None
    return size


def _check_xls(path: Path) -> None:
    with path.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if data.find("EncryptedPackage".encode("utf-16-le")) != -1:
            raise DocumentError(
                "encrypted_file", "The workbook is password protected. Remove the password."
            )
        if data.find("_VBA_PROJECT".encode("utf-16-le")) != -1:
            raise _macro_error()
    open_xls(path).release_resources()
