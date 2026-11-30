from __future__ import annotations

import re

from core.exceptions import InvalidUploadError

_MAGIC = {
    b"\xff\xd8\xff": "jpeg",
    b"\x89PNG\r\n\x1a\n": "png",
}
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def validate_image_bytes(data: bytes, max_bytes: int) -> str:
    """Validate by size and magic bytes (not filename). Returns 'jpeg' or 'png'."""
    if not data:
        raise InvalidUploadError("File kosong.")
    if len(data) > max_bytes:
        raise InvalidUploadError("Ukuran file terlalu besar.")
    for magic, kind in _MAGIC.items():
        if data.startswith(magic):
            return kind
    raise InvalidUploadError("Hanya file JPG, JPEG, atau PNG yang diterima.")


def sanitize_text(text: str, max_len: int = 500) -> str:
    """Strip control characters, collapse whitespace, bound length."""
    text = _CTRL.sub("", text or "")
    return re.sub(r"\s+", " ", text).strip()[:max_len]
