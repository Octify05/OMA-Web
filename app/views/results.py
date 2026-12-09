import streamlit as st

from app.components import backend, ui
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
expiry = ExpiryStatus(rep.expiry.status).value
# Reports made before the lookup existed have no nie_lookup: a number they read counts as not checked.
nie_lookup = getattr(rep, "nie_lookup", "unchecked" if f.bpom_number else "")
nie_match = getattr(rep, "nie_match", None)

# 1. At a glance: the facts that decide what to do, first.
ui.html(ui.summary_card(*ui.scan_summary(expiry, rep.expiry.expiry_date, nie_lookup, nie_match, len(rep.candidates))))
ui.notice("These details were read automatically from a photo and have NOT been verified. Check each one against the "
          "package itself. Do not rely on them for any health decision.")
st.write("")

# 2. Details: safety checks (expiry, registration) above what the label says the product is.
nie_status, nie_note = ui.nie_check(nie_lookup, nie_match, backend.snapshot_dated())
exp_value = rep.expiry.expiry_date.strftime("%d %b %Y") if rep.expiry.expiry_date else ""
dets = getattr(rep, "detections", [])  # reports made before the detector existed have no such field
source = getattr(rep, "name_source", "detector" if dets else "")
if source == "detector":
    name_row = ui.field_row(
        "Medicine name", f.brand_name, "unverified",
        f"Recognised from the package design ({dets[0].confidence * 100:.0f}% confidence)."
        + (" The name also appears in the label text." if rep.name_in_text else "")
        + " The model knows 14 Indonesian packages only.")
elif source == "label_text":
    name_row = ui.field_row("Medicine name", f.brand_name, "unverified",
                            "Read from the label text: it matches a brand OMA knows. The exact product "
                            "variant was not identified. Check the package.")
elif source == "largest_text":
    name_row = ui.field_row("Medicine name", f.brand_name, "review",
                            "Largest text on the label, which is usually the product name. OMA could not "
                            "confirm it. Check the package.")
elif getattr(rep, "detector_ran", False):
    name_row = ui.field_row("Medicine name", "", "none", "Package not recognised, and no product name was found "
                            "in the label text. See possible matches below.")
else:
    name_row = ui.field_row("Medicine name", "", "none", "Package recognition is unavailable. See possible matches.")
ings = getattr(p, "ingredients", [])
if ings:
    ing_row = ui.field_row("Active ingredient", "; ".join(f"{n} {s}" for n, s in ings), "unverified",
                           "Read from the composition lines of the label, as printed.")
else:
    ing_row = ui.field_row("Active ingredient", "", "none", "No composition line (ingredient with its strength) "
                           "was found in the label text.")

left, right = st.columns([1.6, 1], gap="large")
with left:
    ui.html('<section class="r-card" aria-label="Safety checks"><div class="oma-eyebrow">Safety checks</div>'
            + ui.field_row("Expiry date", exp_value, ui.EXPIRY_STATUS[expiry],
                           rep.expiry.message + (" (compared with this server's date)" if rep.expiry.expiry_date else ""))
            + ui.field_row("BPOM registration number", f.bpom_number, nie_status, nie_note)
            + "</section>")
    ui.html('<section class="r-card" aria-label="Product details"><div class="oma-eyebrow">From the label</div>'
            + name_row + ing_row
            + ui.field_row("Strength", f.strength, "unverified" if f.strength else "none",
                           "One per active ingredient, in the same order." if len(ings) > 1 else "")
            + ui.field_row("Dosage form", f.dosage_form, "unverified" if f.dosage_form else "none")
            + ui.field_row("Batch", p.batch, "unverified" if p.batch else "none")
            + "</section>")

with right:
    # 3. How the photo was read: small, secondary. Text readability is about the photo, not the medicine.
    read = f"{rep.avg_confidence * 100:.0f}%" if rep.avg_confidence is not None else "n/a"
    stats = ui.stat_row("Text readability", read,
                        f"Average OCR confidence over {len(rep.lines)} text lines. It shows how clearly the text "
                        "could be read, not whether the medicine is right.")
    if dets:
        stats += ui.stat_row("Package look-alike", f"{dets[0].name} {dets[0].confidence * 100:.0f}%",
                             ("Also: " + ", ".join(f"{d.name} {d.confidence * 100:.0f}%" for d in dets[1:]) + ". "
                              if len(dets) > 1 else "")
                             + "Recognised from the package design. A look-alike match, not proof of identity.")
    stats += ui.stat_row("Time taken", f"{rep.elapsed_s:.1f} s")
    if rep.rotation:
        stats += ui.stat_row("Photo rotated", f"{rep.rotation}°")
    notes = p.warnings + rep.notes
    notes_html = ('<ul class="r-notes">' + "".join(f"<li>{esc(w)}</li>" for w in notes) + "</ul>") if notes else ""
    ui.html(f'<section class="r-card" aria-label="How OMA read this photo">'
            f'<div class="oma-eyebrow">How OMA read this photo</div>{stats}{notes_html}</section>')

# 4. Possible matches.
ui.html('<h2 class="oma-h2">Possible matches in the reference database</h2>')
if rep.candidates:
    ui.notice("These records match the registration number, the recognised package or a name read from the label. "
              "This does not confirm what the product is. The records come from a third-party copy of a BPOM register "
              f"snapshot {backend.snapshot_dated()} and are unverified.", info=True)
    st.write("")
    for c in rep.candidates:
        a, b = st.columns([4, 1])
        with a:
            tag = "reg_expired" if getattr(c, "reg_status", "") == "expired" else "review"
            ui.html(f'<div class="g-card"><h4>{esc(c.name)} {ui.pill(tag)}</h4>'
                    f'<p>{ui.registration_meta(c)}</p></div>')
        with b:
            if st.button("View record", key=f"view_{c.id}"):
                st.session_state["selected_drug"] = c.id
                st.switch_page("views/database.py")
else:
    ui.html('<div class="g-card"><h4>No match</h4><p>No record in the BPOM register snapshot '
            f'({esc(backend.snapshot_label() or "date unknown")}, third-party copy) matches the registration number, '
            'the package or a word read from the label, or the database was unavailable. '
            'You can search manually in the Medicine Database.</p></div>')

with st.expander("Extracted raw text"):
    if p.raw_text:
        st.code(p.raw_text, language=None)  # rendered as literal text, not HTML
    else:
        st.write("No text could be read.")
