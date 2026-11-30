"""OMA web app entry point:  streamlit run app/main.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="OMA - Obat Aman", page_icon="\U0001F48A", layout="wide",
                   initial_sidebar_state="collapsed")

from app.components import ui  # noqa: E402

PAGES = {
    "home": st.Page("views/home.py", title="home", url_path="home", default=True),
    "scan": st.Page("views/scan.py", title="scan", url_path="scan"),
    "results": st.Page("views/results.py", title="results", url_path="results"),
    "database": st.Page("views/database.py", title="database", url_path="database"),
    "about": st.Page("views/about.py", title="about", url_path="about"),
}

ui.inject_css()
pg = st.navigation(list(PAGES.values()), position="hidden")
if (pg.url_path or "home") != "home":
    ui.inner_page_tone()
ui.nav(PAGES, active=pg.url_path or "home")
pg.run()
ui.html('<p class="oma-muted" style="text-align:center;margin-top:2.5rem">OMA provides general information only and is '
        'not medical advice. Always confirm with a pharmacist or doctor.</p>')
