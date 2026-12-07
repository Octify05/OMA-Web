"""Bridge between Streamlit and the existing backend services (cached, failure-tolerant)."""
from __future__ import annotations

import logging

import streamlit as st

from core.config import Settings
from services import drug_search
from services.medicine_data import MedicineData


@st.cache_resource(show_spinner=False)
def settings() -> Settings:
    return Settings.load()


@st.cache_resource(show_spinner=False)
def source_engine():
    """Read-only medicine data (OMA master database, keyed by BPOM NIE), or None if it cannot be opened.
    Never raises; the pages show their existing 'not reachable' message on None."""
    try:
        data = MedicineData.open_default()
        drug_search.count_drugs(data)  # probe
        return data
    except Exception:
        logging.getLogger("oma.data").exception("Medicine data could not be opened")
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
