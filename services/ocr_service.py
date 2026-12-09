from __future__ import annotations

import re
from dataclasses import dataclass

from core.exceptions import InvalidUploadError, OMAError
from core.security import validate_image_bytes
from services.label_parser import ParsedLabel, parse_label_text


class OcrUnavailableError(OMAError):
    """OCR dependencies (opencv / easyocr) are not installed."""


@dataclass
class OcrLine:
    text: str
    confidence: float  # 0..1
    box: tuple[float, float, float, float] | None = None  # x1, y1, x2, y2 in the preprocessed image

    @property
    def height(self) -> float:
        return self.box[3] - self.box[1] if self.box else 0.0


MAX_PIXELS = 50_000_000  # ~7000x7000; guards against small files that decode to huge images


def _check_dimensions(image_bytes: bytes) -> None:
    """Read width/height from the header only (no pixel decode) and reject decompression bombs."""
    import io

    from PIL import Image
    try:
        with Image.open(io.BytesIO(image_bytes)) as im:
            w, h = im.size
    except Image.DecompressionBombError as e:
        raise InvalidUploadError("The image dimensions are too large.") from e
    except Exception as e:
        raise OMAError("The image could not be read.") from e
    if w * h > MAX_PIXELS:
        raise InvalidUploadError("The image dimensions are too large.")


def preprocess(image_bytes: bytes, max_side: int = 2000, max_upscale: float = 3.0):
    """Decode, resize so the long side is `max_side`, grayscale + CLAHE contrast. Requires opencv + numpy.
    Small photos are enlarged (at most `max_upscale` times): EasyOCR misses text only a few pixels tall."""
    try:
        import cv2
        import numpy as np
    except ImportError as e:  # pragma: no cover
        raise OcrUnavailableError("Install opencv-python-headless for OCR.") from e
    _check_dimensions(image_bytes)
    img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise OMAError("The image could not be read.")
    h, w = img.shape[:2]
    scale = max_side / max(h, w)
    if scale < 1:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    elif scale > 1.15:
        scale = min(scale, max_upscale)
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)


NL = chr(10)
_reader = None


def _get_reader(langs: tuple[str, ...] = ("id", "en")):
    global _reader
    if _reader is None:
        try:
            import easyocr
        except ImportError as e:  # pragma: no cover
            raise OcrUnavailableError("Install easyocr for OCR.") from e
        _reader = easyocr.Reader(list(langs), gpu=False, verbose=False)  # verbose=False: progress bar crashes cp1252 consoles
    return _reader


def _box(bbox) -> tuple[float, float, float, float] | None:
    """EasyOCR's 4 corner points -> axis-aligned x1, y1, x2, y2 (None if absent or malformed)."""
    try:
        xs, ys = [float(p[0]) for p in bbox], [float(p[1]) for p in bbox]
        return (min(xs), min(ys), max(xs), max(ys))
    except (TypeError, IndexError, ValueError):
        return None


_STRENGTH_ONLY = re.compile(r"^[.\s]*\d{1,4}(?:[.,]\d{1,3})?\s*(?:mg|mcg|µg|g|ml|iu|%)\.?$", re.I)
_HAS_STRENGTH = re.compile(r"\d\s*(?:mg|mcg|µg|g|ml|iu|%)\b", re.I)


_MARK_ONLY = re.compile(r"^[\s,.*]*(?:USP|BP|NF|Ph\.?\s*Eur)[\s,.*]*$", re.I)


def _left_neighbour(target: OcrLine, pool: list[OcrLine]) -> OcrLine | None:
    """Closest box to the left of `target` that shares its row (vertical overlap >= half the smaller height)."""
    best = None
    for l in pool:
        if l is target or not l.box or l.box[2] > target.box[0] + 0.5 * target.height:
            continue
        if min(l.box[3], target.box[3]) - max(l.box[1], target.box[1]) < 0.5 * min(l.height, target.height):
            continue
        if best is None or l.box[2] > best.box[2]:
            best = l
    return best


def merge_strength_boxes(lines: list[OcrLine]) -> list[OcrLine]:
    """Join a box holding only a strength ("7.5 mg") to the nearest box on its left in the same row.
    Labels print "Ingredient ........ 7.5 mg" with a gap that OCR splits into separate boxes. A lone
    pharmacopoeia box in between ("Dihydrocodeine Bitartrate" | "USP" | "7.5 mg") is joined too."""
    out = list(lines)
    for s in [l for l in lines if l.box and _STRENGTH_ONLY.match(l.text.strip())]:
        parts = [s]
        left = _left_neighbour(s, out)
        while left is not None and _MARK_ONLY.match(left.text):
            parts.insert(0, left)
            left = _left_neighbour(left, out)
        if left is None or _HAS_STRENGTH.search(left.text):
            continue
        parts.insert(0, left)
        merged = OcrLine(" ".join(p.text.strip() for p in parts[:-1]) + " " + s.text.strip(" ."),
                         min(p.confidence for p in parts),
                         (left.box[0], min(p.box[1] for p in parts), s.box[2], max(p.box[3] for p in parts)))
        out[next(i for i, l in enumerate(out) if l is left)] = merged
        out = [l for l in out if not any(l is p for p in parts[1:])]
    return out


def _read_gray(gray, min_conf: float = 0.3) -> list[OcrLine]:
    results = _get_reader().readtext(gray)  # [(bbox, text, conf), ...]
    lines = [OcrLine(t, float(c), _box(b)) for b, t, c in results if c >= min_conf and t.strip()]
    return merge_strength_boxes(lines)


def read_lines(image_bytes: bytes, max_bytes: int, min_conf: float = 0.3) -> list[OcrLine]:
    validate_image_bytes(image_bytes, max_bytes)
    return _read_gray(preprocess(image_bytes), min_conf)


def _quality(lines: list[OcrLine]) -> float:
    return sum(l.confidence * len(l.text) for l in lines)


def _useful(parsed: ParsedLabel) -> bool:
    f = parsed.fields
    return bool(f.strength or f.bpom_number or parsed.expiry_text or parsed.batch)


def scan_with_details(image_bytes: bytes, max_bytes: int, auto_rotate: bool = True):
    """Returns (ParsedLabel, lines, rotation_degrees). If the upright read yields nothing useful and
    confidence is low, 90/180/270 rotations are tried and the best-scoring read is kept (BUG-003)."""
    validate_image_bytes(image_bytes, max_bytes)
    gray = preprocess(image_bytes)
    lines = _read_gray(gray)
    parsed = parse_label_text(NL.join(l.text for l in lines))
    rotation = 0

    def avg(ls):
        return sum(l.confidence for l in ls) / len(ls) if ls else 0.0

    # Try rotations when nothing useful was read and the read is weak: low confidence, or very little text
    # (a sideways label can yield a few confident symbols such as "|" or "%").
    if auto_rotate and not _useful(parsed) and (avg(lines) < 0.6 or sum(len(l.text) for l in lines) < 20):
        import cv2
        codes = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}
        # Most photos are upright: a rotation must read 1.5x better (or find real fields) to replace the
        # upright read, so a noisy rotated read cannot displace a short but correct upright one.
        best = (_quality(lines) * 1.5, lines, parsed, 0)
        for deg, code in codes.items():
            cand = _read_gray(cv2.rotate(gray, code))
            cp = parse_label_text(NL.join(l.text for l in cand))
            q = _quality(cand) + (1000 if _useful(cp) else 0)
            if q > best[0]:
                best = (q, cand, cp, deg)
        _, lines, parsed, rotation = best
    if lines and avg(lines) < 0.5:
        parsed.warnings.append("The text was hard to read. Check every value below against the package.")
    if rotation:
        parsed.warnings.append(f"The image was rotated {rotation}° automatically to read the text.")
    if not _useful(parsed) and parsed.raw_text:
        parsed.warnings.append("No strength, date or registration number could be confirmed. Try a sharper, upright photo.")
    return parsed, lines, rotation


def scan_label(image_bytes: bytes, max_bytes: int) -> ParsedLabel:
    return scan_with_details(image_bytes, max_bytes)[0]
