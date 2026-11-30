"""Make untrusted text (DB corpus, OCR output) safe to place inside our own HTML templates."""
from __future__ import annotations

import html
import json
import re

_BLOCK = re.compile(r"</?(?:p|div|br|li|ul|ol|h[1-6]|tr)\b[^>]*>", re.I)
_TAG = re.compile(r"<[^>]*>")
_SCRIPTISH = re.compile(r"<\s*(script|style)\b.*?<\s*/\s*\1\s*>", re.I | re.S)


def _unwrap_json_list(raw: str) -> str:
    """Some corpus fields are stored as a JSON array of strings (e.g. '["<p>a</p>","<p>b</p>"]'). Join them."""
    s = raw.strip()
    if s.startswith("[") and s.endswith("]"):
        try:
            data = json.loads(s)
        except ValueError:
            return raw
        if isinstance(data, list) and all(isinstance(x, str) for x in data):
            return "\n\n".join(x for x in data if x.strip())
    return raw


def html_to_text(raw: str | None) -> str:
    """Strip HTML from corpus text (it is stored as <p>...</p>), keeping paragraph breaks. Plain text out."""
    t = _unwrap_json_list(raw or "")
    t = _SCRIPTISH.sub("", t)
    t = _BLOCK.sub("\n", t)
    t = _TAG.sub("", t)
    t = html.unescape(t)
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


def esc(value: object) -> str:
    """HTML-escape any value for interpolation into an HTML template."""
    return html.escape("" if value is None else str(value), quote=True)


def safe_http_url(url: str | None) -> str:
    """Return the URL only if it is plain http(s); otherwise ''."""
    u = (url or "").strip()
    return u if re.match(r"^https?://[^\s<>\"']+$", u, re.I) else ""
