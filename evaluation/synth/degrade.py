"""Turns clean page images into scans and photos of recorded severity."""

import io
import random
from dataclasses import asdict, dataclass
from typing import Any

import cv2
import numpy as np
from PIL import Image


@dataclass(frozen=True)
class Degradation:
    kind: str
    severity: int
    dpi: int
    rotation: int
    skew: float
    blur: float
    noise: float
    shadow: float
    perspective: float
    jpeg_quality: int

    def as_label(self) -> dict[str, Any]:
        return asdict(self)


# dpi, skew in degrees, blur sigma in points of a 150 dpi page, noise sigma, shadow, JPEG quality
SCAN_LEVELS = {
    1: (170, 0.4, 0.3, 2.0, 0.05, 62),
    2: (150, 1.6, 0.6, 5.0, 0.18, 45),
    3: (110, 3.5, 0.8, 9.0, 0.32, 30),
}
PHOTO_LEVELS = {
    1: (150, 1.0, 0.4, 2.0, 0.15, 72),
    2: (135, 3.0, 0.7, 4.0, 0.35, 55),
    3: (115, 6.0, 0.95, 7.0, 0.50, 38),
}
PERSPECTIVE = {1: 0.01, 2: 0.03, 3: 0.055}


def pick(kind: str, severity: int, rng: random.Random, *, rotation: int = 0) -> Degradation:
    levels = SCAN_LEVELS if kind == "scan" else PHOTO_LEVELS
    dpi, skew, blur, noise, shadow, quality = levels[severity]
    return Degradation(
        kind=kind,
        severity=severity,
        dpi=dpi,
        rotation=rotation,
        skew=round(rng.choice([-1, 1]) * skew * rng.uniform(0.6, 1.0), 2),
        blur=blur,
        noise=noise,
        shadow=shadow,
        perspective=PERSPECTIVE[severity] if kind == "photo" else 0.0,
        jpeg_quality=quality,
    )


def apply(image: Image.Image, settings: Degradation, rng: random.Random) -> Image.Image:
    noise_source = np.random.default_rng(rng.getrandbits(32))
    pixels = np.asarray(image.convert("RGB"), dtype=np.uint8)
    if settings.kind == "photo":
        pixels = _place_on_desk(pixels, settings, rng, noise_source)
    else:
        pixels = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
        pixels = _skew(pixels, settings.skew)
    pixels = cv2.GaussianBlur(pixels, (0, 0), settings.blur * settings.dpi / 150)
    shaded = pixels.astype(np.float32)
    shade = _shadow(pixels.shape[:2], settings.shadow, rng)
    grain = noise_source.normal(0, settings.noise, pixels.shape[:2]).astype(np.float32)
    if shaded.ndim == 3:
        shade, grain = shade[..., None], grain[..., None]
    result = Image.fromarray(np.clip(shaded * shade + grain, 0, 255).astype(np.uint8))
    return result.rotate(-settings.rotation, expand=True) if settings.rotation else result


def to_jpeg(image: Image.Image, quality: int) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def _skew(pixels: np.ndarray, degrees: float) -> np.ndarray:
    height, width = pixels.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), degrees, 1.0)
    return cv2.warpAffine(pixels, matrix, (width, height), flags=cv2.INTER_CUBIC, borderValue=235)


def _place_on_desk(
    paper: np.ndarray, settings: Degradation, rng: random.Random, noise: np.random.Generator
) -> np.ndarray:
    height, width = paper.shape[:2]
    margin = int(max(height, width) * 0.06)
    size = (width + 2 * margin, height + 2 * margin)
    desk = _desk(size, rng, noise)
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), settings.skew, 1.0)
    corners = np.array([[0, 0], [width, 0], [width, height], [0, height]], dtype=np.float32)
    turned = cv2.transform(corners[None], matrix)[0]
    shift = settings.perspective * min(height, width)
    target = turned + np.array(
        [[rng.uniform(0, shift) * sx, rng.uniform(0, shift) * sy] for sx, sy in
         [(1, 1), (-1, 1), (-1, -1), (1, -1)]]
    )  # fmt: skip
    # Keep the whole sheet in the picture whatever the turn was.
    low, high = target.min(axis=0), target.max(axis=0)
    room = np.array(size) - margin
    scale = min(1.0, *(room / (high - low)))
    target = (target - (low + high) / 2) * scale + np.array(size) / 2
    warp = cv2.getPerspectiveTransform(corners, target.astype(np.float32))
    sheet = cv2.warpPerspective(paper, warp, size, flags=cv2.INTER_AREA)
    mask = cv2.warpPerspective(np.full((height, width), 255, np.uint8), warp, size)
    soft = cv2.GaussianBlur(mask, (0, 0), margin / 5).astype(np.float32)[..., None] / 255
    edge = mask.astype(np.float32)[..., None] / 255
    dark = desk * (1 - 0.45 * soft)
    return (sheet * edge + dark * (1 - edge)).astype(np.uint8)


def _desk(size: tuple[int, int], rng: random.Random, noise: np.random.Generator) -> np.ndarray:
    width, height = size
    base = np.array(
        rng.choice([(122, 88, 60), (88, 92, 98), (168, 150, 128), (58, 52, 50)]), dtype=np.float32
    )
    grain = noise.normal(0, 1, (height, 1)).astype(np.float32)
    grain = cv2.GaussianBlur(np.repeat(grain, 8, axis=1), (0, 0), 3)
    grain = cv2.resize(grain, (width, height))
    return np.clip(base + grain[..., None] * 40, 0, 255)


def _shadow(shape: tuple[int, int], strength: float, rng: random.Random) -> np.ndarray:
    height, width = shape
    angle = rng.uniform(0, 2 * np.pi)
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    position = (xs / width - 0.5) * np.cos(angle) + (ys / height - 0.5) * np.sin(angle)
    ramp = 1 / (1 + np.exp(-(position - rng.uniform(-0.1, 0.2)) * 9))
    return (1 - strength * ramp).astype(np.float32)
