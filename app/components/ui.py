"""Reusable Liquid Glass UI pieces. Presentation only; no business logic.
Every dynamic value is escaped with esc() before being placed in HTML."""
from __future__ import annotations

from pathlib import Path

import streamlit as st

from services.text_safety import esc

CSS_PATH = Path(__file__).resolve().parents[1] / "styles" / "oma.css"

# status -> (css class, label). "verified" exists in the vocabulary but nothing in OMA produces it yet.
STATUS = {
    "verified": ("verified", "Verified"),
    "unverified": ("unverified", "Unverified"),
    "none": ("none", "Not detected"),
    "review": ("review", "Needs review"),
    "pending": ("pending", "Pending"),
    "expired": ("alert", "Expired"),
    "soon": ("soon", "Expires soon"),
    "not_found": ("alert", "Not found"),
    "reg_expired": ("alert", "Registration expired"),
}


# expiry status (services.expiry_service.ExpiryStatus value) -> pill. A valid date read from a photo still needs review.
EXPIRY_STATUS = {"valid": "review", "expiring_soon": "soon", "expired": "expired", "unknown": "none"}


def _nb(d: str) -> str:
    """Date with non-breaking hyphens (U+2011) so it never wraps mid-date."""
    return d.replace("-", "‑")


def html(markup: str) -> None:
    """Render static markup. Blank lines/indentation are stripped so Markdown never treats it as code."""
    st.markdown("\n".join(l.strip() for l in markup.splitlines() if l.strip()), unsafe_allow_html=True)


def inject_css() -> None:
    st.markdown(f"<style>{CSS_PATH.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def inner_page_tone() -> None:
    """Darker sky behind working pages (scan/results/database/about) so body text never sits on bright clouds."""
    st.markdown("<style>.stApp::after{content:'';position:fixed;inset:0;z-index:0;pointer-events:none;"
                "background:linear-gradient(180deg,rgba(8,16,30,.38) 0%,rgba(8,16,30,.7) 38%,rgba(8,16,30,.9) 100%);}</style>",
                unsafe_allow_html=True)


def pill(status: str) -> str:
    cls, label = STATUS[status]
    return f'<span class="pill {cls}">{label}</span>'


def card(title: str, body: str, icon: str = "", strong: bool = False) -> str:
    """Return card markup (title/body are escaped here)."""
    ic = f'<div class="g-icon">{esc(icon)}</div>' if icon else ""
    return (f'<div class="g-card{" strong" if strong else ""}">{ic}<h4>{esc(title)}</h4><p>{esc(body)}</p></div>')


def step_card(n: int, title: str, body: str) -> str:
    return (f'<div class="g-card"><div class="g-step">0{n}</div><h4>{esc(title)}</h4><p>{esc(body)}</p></div>')


def field_row(label: str, value: str, status: str, note: str = "") -> str:
    shown = esc(value) if value else '<span class="oma-muted">Not read</span>'
    extra = f'<div class="oma-muted">{esc(note)}</div>' if note else ""
    return (f'<div class="field-row"><div><div class="field-label">{esc(label)}</div>'
            f'<div class="field-value">{shown}</div>{extra}</div><div>{pill(status)}</div></div>')


def record_meta(r) -> str:
    """Escaped secondary text of a reference-record row: composition · class · NIE · manufacturer."""
    parts = [r.generic_name or "generic name not listed", r.drug_class or "class not listed"]
    parts += [f"NIE {r.nie}"] if r.nie else []
    parts += [r.maker] if r.maker else []
    return " &middot; ".join(esc(p) for p in parts)


def registration_text(r) -> str:
    """Registration status of a reference record, from its snapshot date (plain text; '' for legacy rows)."""
    status, until = getattr(r, "reg_status", ""), getattr(r, "reg_until", "")
    if status == "valid" and until:
        return f"registration valid until {_nb(until)}"
    if status == "expired" and until:
        return f"registration expired on {_nb(until)}"
    return "registration date not in the data" if status else ""


def registration_meta(r) -> str:
    """Escaped row text for a possible match: record_meta plus its registration status."""
    reg = registration_text(r)
    return record_meta(r) + (f" &middot; {esc(reg)}" if reg else "")


def nie_check(lookup: str, match, dated: str) -> tuple[str, str]:
    """(status, note) for the registration-number row. `dated` is backend.snapshot_dated(), e.g. 'dated 2026-09-07'.
    A number found in the snapshot is still unverified: it never proves the pack is genuine."""
    snap = f"the BPOM register snapshot {dated} (third-party copy)"
    if lookup == "found" and match is not None:
        reg = registration_text(match)
        status = "reg_expired" if getattr(match, "reg_status", "") == "expired" else "unverified"
        return status, (f"Found in {snap}: {match.name}" + (f", {reg}" if reg else "") + ". "
                        "This does not prove the pack is genuine. Check cekbpom.pom.go.id.")
    if lookup == "not_found":
        return "not_found", (f"Not found in {snap}. The number may be misread, or the product may not be "
                             "registered. Check cekbpom.pom.go.id.")
    if lookup:  # read, but the data could not be searched
        return "pending", "Read from the label only. It could not be checked: the medicine database is unavailable."
    return "none", "No registration number was found in the label text."


def scan_summary(expiry_status: str, expiry_date, nie_lookup: str, nie_match, n_matches: int):
    """(level, line, actions) for the top of the results page. level: 'alert' | 'warn' | 'plain'.
    The line states facts only (expiry, registration number, matches); actions say what to do next.
    Plain text: callers escape it."""
    level, parts, actions = "plain", [], []
    d = expiry_date.strftime("%d %b %Y") if expiry_date else ""
    if expiry_status == "expired":
        level = "alert"
        parts.append(f"Expired on {d}")
        actions.append("The expiry date on the label has passed. Do not use this medicine; "
                       "ask a pharmacist how to dispose of it.")
    elif expiry_status == "expiring_soon":
        level = "warn"
        parts.append(f"Expires soon, on {d}")
        actions.append("It expires soon. Check the date on the package before using it.")
    elif expiry_status == "valid":
        parts.append(f"Expires on {d}")
    else:
        parts.append("Expiry date not read")
    if nie_lookup == "found":
        reg_expired = getattr(nie_match, "reg_status", "") == "expired"
        parts.append("registration number found in BPOM snapshot" + (", registration expired" if reg_expired else ""))
        if reg_expired:
            level = "alert"
            actions.append("Its BPOM registration had expired according to the snapshot. "
                           "Check cekbpom.pom.go.id before buying or using it.")
    elif nie_lookup == "not_found":
        level = "alert"
        parts.append("registration number not in BPOM snapshot")
        actions.append("The registration number may be misread, or the product may not be registered. "
                       "Check it at cekbpom.pom.go.id before buying or using it.")
    elif nie_lookup:
        parts.append("registration number not checked")
    else:
        parts.append("no registration number read")
    parts.append(f"{n_matches} possible match{'' if n_matches == 1 else 'es'}" if n_matches else "no possible matches")
    if not actions:
        actions.append("Check each detail below against the package.")
    return level, " · ".join(parts), actions


def summary_card(level: str, line: str, actions: list[str]) -> str:
    """The results page's focal point: one line of facts and what to do next (escaped here)."""
    items = "".join(f"<li>{esc(a)}</li>" for a in actions)
    return (f'<section class="r-summary {esc(level)}" aria-label="Summary of the scan">'
            f'<div class="oma-eyebrow">At a glance</div><p class="r-line">{esc(line)}</p>'
            f'<ul class="r-actions">{items}</ul></section>')


def stat_row(label: str, value: str, note: str = "") -> str:
    """A small label / value line for the 'How OMA read this photo' card (escaped here)."""
    extra = f'<p class="oma-muted r-stat-note">{esc(note)}</p>' if note else ""
    return f'<div class="r-stat"><span>{esc(label)}</span><b>{esc(value)}</b></div>{extra}'


def notice(text: str, info: bool = False) -> None:
    html(f'<div class="notice{" info" if info else ""}">{esc(text)}</div>')


def nav(pages: dict[str, "st.Page"], active: str) -> None:
    """Glass top bar: brand, text links, and a white 'Scan medicine' call-to-action on the right.
    `pages` maps label -> st.Page; the 'scan' page is shown as the CTA instead of a plain link."""
    links = {k: v for k, v in pages.items() if k != "scan"}
    with st.container(key="nav"):
        cols = st.columns([1.1] + [1] * len(links) + [1.3])
        with cols[0]:
            html(BRAND)
        for col, (label, page) in zip(cols[1:-1], links.items()):
            with col:
                st.page_link(page, label=label)
        with cols[-1], st.container(key="nav_cta"):
            st.page_link(pages["scan"], label="Scan medicine →")


BRAND = ('<div class="brand"><svg viewBox="0 0 28 28" fill="none" aria-hidden="true">'
         '<rect x="2" y="2" width="24" height="24" rx="8" stroke="#fff" stroke-width="2.4"/>'
         '<circle cx="14" cy="14" r="5" stroke="#fff" stroke-width="2.4"/></svg>OMA</div>')

def _leaves() -> str:
    """Laurel branch: a curved stem with leaf pairs placed along a cubic Bezier, angled outward/inward."""
    import math
    p0, p1, p2, p3 = (20, 74), (2, 58), (2, 24), (22, 2)
    out = ['<path d="M20 74 C 2 58, 2 24, 22 2" stroke="#fff" stroke-width="1.6" fill="none"/>']
    for k in range(1, 9):
        t = k / 9
        x = (1 - t) ** 3 * p0[0] + 3 * (1 - t) ** 2 * t * p1[0] + 3 * (1 - t) * t ** 2 * p2[0] + t ** 3 * p3[0]
        y = (1 - t) ** 3 * p0[1] + 3 * (1 - t) ** 2 * t * p1[1] + 3 * (1 - t) * t ** 2 * p2[1] + t ** 3 * p3[1]
        dx = 3 * (1 - t) ** 2 * (p1[0] - p0[0]) + 6 * (1 - t) * t * (p2[0] - p1[0]) + 3 * t ** 2 * (p3[0] - p2[0])
        dy = 3 * (1 - t) ** 2 * (p1[1] - p0[1]) + 6 * (1 - t) * t * (p2[1] - p1[1]) + 3 * t ** 2 * (p3[1] - p2[1])
        ang = math.degrees(math.atan2(dy, dx)) + 90
        size = 6.2 - 3.0 * t
        for side in (-1, 1):
            out.append(f'<ellipse cx="{x + side * 5:.1f}" cy="{y:.1f}" rx="{size * .42:.1f}" ry="{size:.1f}" '
                       f'transform="rotate({ang + side * 38:.0f} {x + side * 5:.1f} {y:.1f})" fill="#fff"/>')
    return "".join(out)


_LEAF = _leaves()


def laurel(title: str, line1: str, line2: str) -> str:
    """Mono-caps badge flanked by laurel branches (same visual device as an award badge, but with OMA's own claims)."""
    branch = f'<svg viewBox="0 0 36 76" aria-hidden="true">{_LEAF}</svg>'
    flip = f'<svg class="flip" viewBox="0 0 36 76" aria-hidden="true">{_LEAF}</svg>'
    return (f'<div class="laurel">{branch}<div class="txt"><b>{esc(title)}</b>{esc(line1)}<br>{esc(line2)}</div>{flip}</div>')
