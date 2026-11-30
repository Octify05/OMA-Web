import streamlit as st

from app.components import ui
from services.expiry_service import ExpiryStatus
from services.text_safety import esc

rep = st.session_state.get("scan_report")
ui.html('<div style="height:1rem"></div><div class="oma-eyebrow">Medicine results</div>'
        '<h1 class="oma-h1" style="font-size:clamp(2rem,4vw,3rem)">What OMA read from the label</h1>')

if rep is None:
    ui.html('<div class="g-card strong"><h4>No scan yet</h4><p>Scan a medicine package to see results here.</p></div>')
    with st.container(key="cta1"):
        st.page_link("views/scan.py", label="Scan Your Medicine  →")
    st.stop()

p, f = rep.parsed, rep.parsed.fields
ui.notice("These details were read automatically from a photo and have NOT been verified. Check each one against the "
          "package itself. Do not rely on them for any health decision.")
st.write("")

left, right = st.columns([1.25, 1], gap="large")
with left:
    exp_status = {ExpiryStatus.VALID: "review", ExpiryStatus.EXPIRING_SOON: "review",
                  ExpiryStatus.EXPIRED: "review", ExpiryStatus.UNKNOWN: "none"}[rep.expiry.status]
    exp_value = rep.expiry.expiry_date.strftime("%d %b %Y") if rep.expiry.expiry_date else ""
    rows = [
        ui.field_row("Medicine name", "", "none", "Not extracted from the label automatically. See possible matches."),
        ui.field_row("Active ingredient", "", "none", "Not extracted from the label automatically."),
        ui.field_row("Strength", f.strength, "unverified" if f.strength else "none"),
        ui.field_row("Dosage form", f.dosage_form, "unverified" if f.dosage_form else "none"),
        ui.field_row("BPOM registration number", f.bpom_number, "pending" if f.bpom_number else "none",
                     "Read from the label only. Registry verification is not available yet." if f.bpom_number
                     else "Registry verification is not available yet."),
        ui.field_row("Expiry date", exp_value, exp_status,
                     rep.expiry.message + (" (compared with this server's date)" if rep.expiry.expiry_date else "")),
        ui.field_row("Batch", p.batch, "unverified" if p.batch else "none"),
    ]
    ui.html('<div class="g-card strong">' + "".join(rows) + "</div>")

with right:
    conf = f"{rep.avg_confidence * 100:.0f}%" if rep.avg_confidence is not None else "n/a"
    ui.html(f'<div class="g-card"><div class="oma-eyebrow">OCR confidence</div><div class="g-big">{esc(conf)}</div>'
            f'<p>Average over {len(rep.lines)} text lines &middot; {rep.elapsed_s:.1f}s'
            f'{f" &middot; rotated {rep.rotation}&deg;" if rep.rotation else ""}</p></div>')
    st.write("")
    for w in p.warnings + rep.notes:
        ui.notice(w, info=True)
        st.write("")

ui.html('<h2 class="oma-h2">Possible matches in the reference database</h2>')
if rep.candidates:
    ui.notice("A name on the package matches the name of these reference records. This is only a text match and "
              "does not confirm what the product is. The records are unverified third-party content.", info=True)
    st.write("")
    for c in rep.candidates:
        a, b = st.columns([4, 1])
        with a:
            ui.html(f'<div class="g-card"><h4>{esc(c.name)} {ui.pill("review")}</h4>'
                    f'<p>{esc(c.generic_name or "generic name not listed")} &middot; {esc(c.drug_class or "class not listed")}</p></div>')
        with b:
            if st.button("View record", key=f"view_{c.id}"):
                st.session_state["selected_drug"] = c.id
                st.switch_page("views/database.py")
else:
    ui.html('<div class="g-card"><h4>No match</h4><p>No reference record has a name equal to a word read from the '
            'label (or the database was unavailable). You can search manually in the Medicine Database.</p></div>')

with st.expander("Extracted raw text"):
    if p.raw_text:
        st.code(p.raw_text, language=None)  # rendered as literal text, not HTML
    else:
        st.write("No text could be read.")
