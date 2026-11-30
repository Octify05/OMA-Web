"""Bridge between Streamlit and the existing backend services (cached, failure-tolerant)."""
from __future__ import annotations

import streamlit as st

from core.config import Settings
from services import drug_search


@st.cache_resource(show_spinner=False)
def settings() -> Settings:
    return Settings.load()


@st.cache_resource(show_spinner=False)
def source_engine():
    """Read-only engine for the drug corpus, or None if it cannot be reached (never raises, never shows the URL)."""
    try:
        eng = drug_search.make_readonly_engine(settings().source_database_url)
        drug_search.count_drugs(eng)  # connectivity probe
        return eng
    except Exception:
        return None


@st.cache_data(ttl=600, show_spinner=False)
def corpus_size() -> int | None:
    eng = source_engine()
    try:
        return drug_search.count_drugs(eng) if eng is not None else None
    except Exception:
        return None


@st.cache_resource(show_spinner=False)
def warm_ocr() -> bool:
    """Load the EasyOCR reader once per server process (first load is slow)."""
    from services import ocr_service
    ocr_service._get_reader()
    return True
