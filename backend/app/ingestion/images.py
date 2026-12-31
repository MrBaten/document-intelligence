"""Opens JPG, PNG and TIFF files safely and turns their frames into grayscale arrays."""

import io
import struct
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from app.core.config import get_settings
from app.schemas.pipeline import DocumentError, FileType

_FORMATS = {FileType.JPG: ["JPEG"], FileType.PNG: ["PNG"], FileType.TIFF: ["TIFF"]}
JPEG_QUALITY = 85

# Pillow raises SyntaxError for broken PNG chunks and various errors for broken TIFF tags.
IMAGE_ERRORS = (OSError, SyntaxError, ValueError, TypeError, LookupError, EOFError, struct.error)


def count_frames(path: Path, file_type: FileType) -> int:
    """Frames in the file. JPG and PNG are decoded once so that a cut-off file is refused."""
    with open_image(path, file_type) as image:
        try:
            if file_type != FileType.TIFF:
                image.draft("L", (image.width // 8, image.height // 8))
                image.load()
                return 1
            limit = get_settings().max_pdf_pages
            frames = 1
            while _seek(image, frames):
                frames += 1
                if frames > limit:
                    raise DocumentError(
                        "too_many_pages", f"The file has more than {limit:,} pages. Split it."
                    )
            return frames
        except IMAGE_ERRORS as error:
            raise _corrupted_error() from error


def load_gray(path: Path, file_type: FileType, frame: int) -> np.ndarray:
    """One frame as an upright 8-bit grayscale array with dark text on a light background."""
    with open_image(path, file_type) as image:
        _select_frame(image, frame)
        gray = _to_gray(ImageOps.exif_transpose(image))
        return np.asarray(_square_pixels(gray, image.info.get("dpi")))


def render_jpeg(path: Path, file_type: FileType, frame: int, max_side: int) -> bytes:
    with open_image(path, file_type) as image:
        _select_frame(image, frame)
        dpi = image.info.get("dpi")
        image.draft("RGB", (max_side, max_side))
        upright = ImageOps.exif_transpose(image)
        flat = _to_gray(upright) if upright.mode.startswith(("I", "F")) else _flatten(upright)
        return encode_jpeg(_square_pixels(flat, dpi), max_side)


def encode_jpeg(image: Image.Image, max_side: int) -> bytes:
    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()


@contextmanager
def open_image(path: Path, file_type: FileType) -> Iterator[Image.Image]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            image = Image.open(path, formats=_FORMATS[file_type])
        except Image.DecompressionBombError as error:
            raise too_large_error() from error
        except IMAGE_ERRORS as error:
            raise _corrupted_error() from error
        with image:
            check_pixels(*image.size)
            yield image


def check_pixels(width: int, height: int) -> None:
    if width * height > get_settings().max_image_pixels:
        raise too_large_error()


def too_large_error() -> DocumentError:
    limit = get_settings().max_image_pixels // 1_000_000
    return DocumentError("image_too_large", f"The image is larger than {limit} megapixels.")


def _corrupted_error() -> DocumentError:
    return DocumentError("corrupted_file", "The image is damaged or incomplete.")


def _seek(image: Image.Image, frame: int) -> bool:
    try:
        image.seek(frame)
    except EOFError:
        return False
    return True


def _select_frame(image: Image.Image, frame: int) -> None:
    if frame and not _seek(image, frame):
        raise DocumentError("page_not_found", "The page does not exist.")
    check_pixels(*image.size)


def _to_gray(image: Image.Image) -> Image.Image:
    if image.mode.startswith(("I", "F")):
        values = np.asarray(image, dtype=np.float32)
        low, high = float(values.min()), float(values.max())
        scale = 255 / (high - low) if high > low else 0
        return Image.fromarray(((values - low) * scale).astype(np.uint8))
    return _flatten(image).convert("L")


def _flatten(image: Image.Image) -> Image.Image:
    """Drop transparency onto white, the way a viewer shows it."""
    if "A" in image.getbands() or "transparency" in image.info:
        layered = image.convert("RGBA")
        page = Image.new("RGB", layered.size, "white")
        page.paste(layered, mask=layered.getchannel("A"))
        return page
    if image.mode == "1":
        return image.convert("L")
    return image if image.mode in ("L", "RGB") else image.convert("RGB")


def _square_pixels(image: Image.Image, dpi: tuple[float, float] | None) -> Image.Image:
    """Fax TIFFs often have half the vertical resolution, which squashes the letters."""
    if not dpi or min(dpi) <= 1:
        return image
    ratio = float(dpi[0]) / float(dpi[1])
    if not 1.2 < max(ratio, 1 / ratio) <= 4:
        return image
    width, height = image.size
    size = (width, round(height * ratio)) if ratio > 1 else (round(width / ratio), height)
    check_pixels(*size)
    return image.resize(size, Image.Resampling.BICUBIC)
