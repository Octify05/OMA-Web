import logging

import streamlit as st

from app.components import backend, ui
from core.exceptions import InvalidUploadError, OMAError
from core.security import validate_image_bytes
from services.ocr_service import OcrUnavailableError
from services.ocr_service import _check_dimensions as check_image_decodable
from services.scan_pipeline import run_scan

cfg = backend.settings()
ui.html('<div style="height:1rem"></div><div class="oma-eyebrow">Scan medicine</div>'
        '<h1 class="oma-h1" style="font-size:clamp(2rem,4vw,3rem)">Scan a medicine package</h1>'
        '<p class="oma-lead">Use a sharp, well-lit photo of the label. Text should be readable by eye.</p>')

left, right = st.columns([1.2, 1], gap="large")
data: bytes | None = None
with left:
    tab_up, tab_cam = st.tabs(["Upload image", "Use camera"])
    with tab_up:
        up = st.file_uploader("Drag and drop a photo here, or browse", type=["jpg", "jpeg", "png"],
                              accept_multiple_files=False, key="scan_upload",
                              help=f"JPG, JPEG or PNG, up to {cfg.max_upload_bytes // (1024 * 1024)} MB.")
        if up is not None:
            data = up.getvalue()
    with tab_cam:
        cam = st.camera_input("Take a photo of the label", key="scan_camera")
        if cam is not None and data is None:
            data = cam.getvalue()
    ui.html(f'<p class="oma-muted">Accepted: JPG, JPEG, PNG &middot; max {cfg.max_upload_bytes // (1024 * 1024)} MB '
            f'&middot; max 50 megapixels. Use the &times; next to the file name to remove or replace it.</p>')

valid_kind = None
with right:
    if data is None:
        ui.html('<div class="g-card"><h4>No image yet</h4><p>Your photo will appear here for a quick check '
                'before scanning.</p></div>')
    else:
        try:
            valid_kind = validate_image_bytes(data, cfg.max_upload_bytes)
            check_image_decodable(data)  # header-only: also rejects huge-dimension "bombs" before any preview/decode
        except (InvalidUploadError, OMAError) as e:
            valid_kind = None
            st.error(str(e))
        else:
            try:
                st.image(data, caption=f"Preview ({valid_kind.upper()}, {len(data) / 1024:.0f} KB)", width="stretch")
            except Exception:
                valid_kind = None
                st.error("This image could not be displayed. It may be corrupted.")

go = st.button("Scan Medicine", type="primary", disabled=valid_kind is None)
if valid_kind is None and data is None:
    st.caption("Add an image to enable scanning.")

if go and data is not None:
    ok = False
    try:
        with st.spinner("Reading the label... the first scan can take around 15 seconds while the OCR model loads."):
            report = run_scan(data, cfg.max_upload_bytes, engine=backend.source_engine())
        st.session_state["scan_report"] = report
        ok = True
    except InvalidUploadError as e:
        st.error(f"Image rejected: {e}")
    except OcrUnavailableError:
        st.error("The OCR engine is not installed on this server (opencv-python-headless / easyocr).")
    except OMAError as e:
        st.error(f"The image could not be processed: {e}")
    except Exception:
        logging.getLogger("oma.scan").exception("Unexpected scan failure")  # details stay in the server log
        st.error("Something went wrong while scanning. Please try another photo.")
    if ok:
        st.switch_page("views/results.py")  # outside try: it works by raising a control-flow exception
