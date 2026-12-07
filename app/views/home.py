import streamlit as st

from app.components import backend, ui
from services.text_safety import esc

# ---------------- hero (sky) ----------------
ui.html('<div class="oma-hero-wrap">'
        '<span class="oma-badge">OCR label reader &middot; information only</span>'
        '<div style="height:1.3rem"></div>'
        '<h1 class="oma-hero"><em>Understand</em> your medicine.<span class="sub">Make safer decisions.</span></h1>'
        '<p class="oma-hero-sub1">OMA is your medicine label reader.</p>'
        '<p class="oma-hero-sub2">Photograph a package, read its label and compare it with reference information. '
        'Everything is labelled by how reliable it is.</p></div>')

with st.container(key="hero_cta"):
    with st.container(key="cta1"):
        st.page_link("views/scan.py", label="Scan your medicine  →")
st.write("")

# Working search: sends the query to the Medicine Database page.
with st.container(key="hero_search"):
    with st.form("hero_search_form", border=False):
        q = st.text_input("Search a medicine", placeholder="Search a medicine, e.g. paracetamol",
                          label_visibility="collapsed", max_chars=80)
        sent = st.form_submit_button("↑")
if sent and q.strip():
    st.session_state["db_query"] = q.strip()
    st.session_state.pop("selected_drug", None)
    st.switch_page("views/database.py")

ui.html('<p class="oma-tag">Scan a label. Search a reference.</p>')
ui.html('<div class="laurels">'
        + ui.laurel("Open reader", "OpenCV + EasyOCR", "runs locally")
        + ui.laurel("Honest labels", "Unverified by default", "no invented claims")
        + "</div>")

# ---------------- below the fold (dark) ----------------
n = backend.corpus_size()
st.write("")
a, b, c = st.columns(3, gap="medium")
with a:
    ui.html(f'<div class="g-card strong"><div class="oma-eyebrow">Reference records</div>'
            f'<div class="g-big">{f"{n:,}" if n else "&mdash;"}</div>'
            f'<p>{f"BPOM register products (snapshot {esc(backend.snapshot_dated())}, third-party copy) searchable in the Medicine Database." if n else "Medicine database is not reachable right now."}</p></div>')
with b:
    ui.html(ui.card("Honest by design", "Label text read by OCR is a candidate, never a confirmed fact. "
                    "Unverified stays unverified.", "✓"))
with c:
    ui.html(ui.card("Registry check pending", "Official BPOM registration verification is not available yet and "
                    "is clearly marked as pending.", "⌛"))

ui.html('<h2 class="oma-h2">What OMA does</h2>')
f1, f2, f3 = st.columns(3, gap="medium")
with f1:
    ui.html(ui.card("Reads the package", "Recognises 14 common Indonesian packages with a trained AI model, and reads "
                    "strength, expiry date, batch and registration number with OpenCV and EasyOCR.", "▣"))
with f2:
    ui.html(ui.card("Checks expiry", "Turns a printed date into a clear status. An unreadable date is shown as unknown, "
                    "never as valid.", "◷"))
with f3:
    ui.html(ui.card("Searches reference data", "Look up a medicine by name or generic name in a third-party copy of a "
                    f"BPOM register snapshot {backend.snapshot_dated()}.", "⌕"))

ui.html('<h2 class="oma-h2">How OMA works</h2>')
s = st.columns(4, gap="medium")
for col, (i, t, d) in zip(s, [
        (1, "Capture", "Upload a clear photo or use your camera."),
        (2, "Read", "OMA preprocesses the image and reads the text on it."),
        (3, "Compare", "Detected details are compared with reference records."),
        (4, "Review", "You check every field. Nothing is confirmed automatically.")]):
    with col:
        ui.html(ui.step_card(i, t, d))

ui.html('<h2 class="oma-h2">Information transparency</h2>')
t1, t2 = st.columns(2, gap="medium")
with t1:
    ui.html(ui.card("Where the reference data comes from",
                    "The medicine database is a third-party copy of a BPOM product register snapshot "
                    f"{backend.snapshot_dated()}. It may be out of date and is shown as unverified.", "i"))
with t2:
    ui.html(ui.card("What OMA cannot do",
                    "It does not diagnose, recommend doses for you, or confirm that a product is genuine. "
                    "Ask a pharmacist or doctor.", "!"))
