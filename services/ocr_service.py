from __future__ import annotations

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


MAX_PIXELS = 50_000_000  # ~7000x7000; guards against small files that decode to huge images


def _check_dimensions(image_bytes: bytes) -> None:
    """Read width/height from the header only (no pixel decode) and reject decompression bombs."""
    import io

    from PIL import Image
    try:
        with Image.open(io.BytesIO(image_bytes)) as im:
            w, h = im.size
    except Image.DecompressionBombError as e:
        raise InvalidUploadError("Dimensi gambar terlalu besar.") from e
    except Exception as e:
        raise OMAError("Gambar tidak dapat dibaca.") from e
    if w * h > MAX_PIXELS:
        raise InvalidUploadError("Dimensi gambar terlalu besar.")


def preprocess(image_bytes: bytes, max_side: int = 1600):
    """Decode, downscale, grayscale + CLAHE contrast. Requires opencv + numpy (lazy import)."""
    try:
        import cv2
        import numpy as np
    except ImportError as e:  # pragma: no cover
        raise OcrUnavailableError("Install opencv-python-headless untuk OCR.") from e
    _check_dimensions(image_bytes)
    img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise OMAError("Gambar tidak dapat dibaca.")
    h, w = img.shape[:2]
    scale = max_side / max(h, w)
    if scale < 1:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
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
            raise OcrUnavailableError("Install easyocr untuk OCR.") from e
        _reader = easyocr.Reader(list(langs), gpu=False, verbose=False)  # verbose=False: progress bar crashes cp1252 consoles
    return _reader


def _read_gray(gray, min_conf: float = 0.3) -> list[OcrLine]:
    results = _get_reader().readtext(gray)  # [(bbox, text, conf), ...]
    return [OcrLine(t, float(c)) for _, t, c in results if c >= min_conf and t.strip()]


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

    if auto_rotate and not _useful(parsed) and avg(lines) < 0.6:
        import cv2
        codes = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}
        best = (_quality(lines), lines, parsed, 0)
        for deg, code in codes.items():
            cand = _read_gray(cv2.rotate(gray, code))
            cp = parse_label_text(NL.join(l.text for l in cand))
            q = _quality(cand) + (1000 if _useful(cp) else 0)
            if q > best[0]:
                best = (q, cand, cp, deg)
        _, lines, parsed, rotation = best
    if lines and avg(lines) < 0.5:
        parsed.warnings.append("Keyakinan OCR rendah. Periksa dan koreksi hasil secara manual.")
    if rotation:
        parsed.warnings.append(f"Gambar diputar {rotation}° secara otomatis untuk membaca teks.")
    if not _useful(parsed) and parsed.raw_text:
        parsed.warnings.append("Tidak ada kekuatan, tanggal, atau nomor registrasi yang dapat dipastikan. Coba foto lebih jelas/tegak.")
    return parsed, lines, rotation


def scan_label(image_bytes: bytes, max_bytes: int) -> ParsedLabel:
    return scan_with_details(image_bytes, max_bytes)[0]
