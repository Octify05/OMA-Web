import streamlit as st

from app.components import backend, ui
from services import drug_search
from services.text_safety import esc, html_to_text, safe_http_url

LABELS = {"uses": "Uses", "warnings": "Warnings", "before_taking": "Before taking", "dosage": "Dosage (not provided)",
          "side_effects": "Side effects", "interactions": "Interactions"}

ui.html('<div style="height:1rem"></div><div class="oma-eyebrow">Medicine database</div>'
        '<h1 class="oma-h1" style="font-size:clamp(2rem,4vw,3rem)">Explore medicines</h1>')
ui.notice("Reference records come from a third-party copy of the BPOM product register, a snapshot "
          f"{backend.snapshot_dated()}. They are UNVERIFIED, may be out of date, and are not medical advice. "
          "Explanations are drafts awaiting pharmacist review. No dosage is shown.", info=True)
st.write("")

eng = backend.source_engine()
if eng is None:
    st.error("The medicine database is not reachable right now. Please try again later.")
    st.stop()

selected = st.session_state.get("selected_drug")
if selected:
    if st.button("← Back to search"):
        st.session_state.pop("selected_drug")
        st.rerun()
    try:
        d = drug_search.get_drug(eng, selected)
    except Exception:
        d = None
        st.error("Could not load this record.")
    if d is None:
        st.warning("Record not found.")
    else:
        url = safe_http_url(d["url"])
        src = f'{esc(d["source"])}' if d["source"] else "source not recorded"
        link = f' &middot; <a href="{esc(url)}" target="_blank" rel="noopener noreferrer">original page</a>' if url else ""
        ui.html(f'<div class="g-card strong"><h4 style="font-size:1.8rem">{esc(d["name"])} {ui.pill("unverified")}</h4>'
                f'<p>Generic name: {esc(d["generic_name"] or "not listed")} &middot; Class: {esc(d["drug_class"] or "not listed")}'
                f' &middot; Source: {src}{link}</p></div>')
        st.write("")
        for key, label in LABELS.items():
            body = html_to_text(d.get(key))
            with st.expander(label, expanded=(key == "uses")):
                if body:
                    ui.html(f'<div class="prose">{esc(body)}</div>')
                else:
                    st.caption("No information in the source record.")
    st.stop()

q = st.text_input("Search by medicine or generic name", key="db_query", placeholder="e.g. paracetamol",
                  max_chars=80)
qc = drug_search.clean_query(q)
if not qc:
    ui.html('<div class="g-card"><h4>Start typing</h4><p>Enter at least 2 characters to search the reference database.</p></div>')
    st.stop()
if len(qc) < 2:
    st.info("Enter at least 2 characters.")
    st.stop()
try:
    results = drug_search.search_drugs(eng, qc, limit=25)
except Exception:
    st.error("Search failed. Please try again.")
    st.stop()
if not results:
    ui.html(f'<div class="g-card"><h4>No results</h4><p>No reference record matches &ldquo;{esc(qc)}&rdquo;. '
            'Check the spelling or try the generic name.</p></div>')
    st.stop()

st.caption(f"{len(results)} result(s){' (showing the first 25)' if len(results) == 25 else ''}")
for r in results:
    a, b = st.columns([4, 1])
    with a:
        ui.html(f'<div class="g-card"><h4>{esc(r.name)}</h4><p>{ui.record_meta(r)}</p></div>')
    with b:
        if st.button("View", key=f"v_{r.id}"):
            st.session_state["selected_drug"] = r.id
            st.rerun()
