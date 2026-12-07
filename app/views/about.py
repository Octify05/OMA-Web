import streamlit as st

from app.components import backend, ui

ui.html('<div style="height:1rem"></div><div class="oma-eyebrow">About OMA</div>'
        '<h1 class="oma-h1" style="font-size:clamp(2rem,4vw,3rem)">Medicine information, <b>with its limits shown</b></h1>')

a, b = st.columns(2, gap="medium")
with a:
    ui.html(ui.card("What is OMA?", "OMA (Obat Aman) reads text from a photo of a medicine package and lets you "
                    "compare it with reference drug information in plain language.", "?"))
with b:
    ui.html(ui.card("Why it exists", "Medicine packaging is dense and easy to misread. OMA helps you notice the "
                    "strength, expiry date and registration number, and prompts you to check them.", "♡"))

ui.html('<h2 class="oma-h2">How the technology works</h2>')
c, d = st.columns(2, gap="medium")
with c:
    ui.html(ui.card("OCR (reading text)", "Your photo is checked, resized and contrast-enhanced with OpenCV, then "
                    "text is read with EasyOCR. If nothing useful is found, OMA also tries rotated versions of the image. "
                    "OCR can make mistakes with glare, blur or curved packaging.", "▣"))
with d:
    ui.html(ui.card("Parsing", "Simple, transparent rules look for a strength such as 500 mg, an expiry date, a batch "
                    "number and a BPOM-style registration number. Anything not found is left empty, never guessed.", "⚙"))
st.write("")
ui.html(ui.card("Package recognition (AI model)", "A YOLO26 object detector, trained by the OMA project on a public "
                "photo dataset (\"Medicine Detection\" v10 by innovisionaries-team on Roboflow Universe, CC BY 4.0), "
                "recognises 14 Indonesian over-the-counter "
                "packages from their design: Bodrex, Bodrexin, Decolgen, Intunal F, Inza, Neo Rheumacyl, Oskadon, "
                "Oskadon SP, Panadol Extra, Panadol Paracetamol, Panadol Cold & Flu, Paramex, Procold and Ultraflu. "
                "Only matches with at least 50% confidence are shown. Any other medicine is not recognised, or may be "
                "given a look-alike name, so the name is always marked Unverified.", "◎"))

ui.html('<h2 class="oma-h2">Information verification</h2>')
e, f = st.columns(2, gap="medium")
with e:
    ui.html(ui.card("Statuses you will see", "Unverified: read automatically or from third-party content. "
                    "Needs review: check against the package. Not detected: nothing reliable was found. "
                    "Pending: the feature is not available yet. Verified: reserved for confirmation from an official source.", "✓"))
with f:
    ui.html(ui.card("BPOM registration", "OMA can read a registration number from a label but cannot yet check it "
                    "against the official BPOM registry. It is shown as Pending, never as verified.", "⌛"))

ui.html('<h2 class="oma-h2">Limitations and transparency</h2>')
g, h = st.columns(2, gap="medium")
with g:
    ui.html(ui.card("Reference data", "The medicine database holds a third-party copy of a BPOM product register "
                    f"snapshot {backend.snapshot_dated()}. It may be out of date. "
                    "Explanations are drafts awaiting pharmacist review.", "i"))
with h:
    ui.html(ui.card("Not medical advice", "OMA does not diagnose, personalise doses or confirm that a product is "
                    "genuine. Not yet available: AI explanations, text-to-speech and official registry lookup. "
                    "Always ask a pharmacist or doctor.", "!"))
