from app.components.ui import record_meta
from services.drug_search import DrugSummary


def _row(**kw):
    base = dict(id="X", name="PARACETAMOL", generic_name="PARACETAMOL", drug_class="Obat bebas", source="", url="")
    return DrugSummary(**{**base, **kw})


def test_row_text_has_nie_and_manufacturer_in_one_line():
    r = _row(nie="GBL0106500237A1", maker="ERRITA PHARMA")
    assert record_meta(r) == "PARACETAMOL &middot; Obat bebas &middot; NIE GBL0106500237A1 &middot; ERRITA PHARMA"


def test_maker_and_nie_are_escaped():
    r = _row(nie="<b>N</b>", maker='<img src=x onerror=alert(1)>"&')
    out = record_meta(r)
    assert "<img" not in out and "<b>" not in out
    assert "&lt;img src=x onerror=alert(1)&gt;" in out and "&lt;b&gt;N&lt;/b&gt;" in out


def test_legacy_rows_without_nie_or_maker_keep_the_old_text():
    assert record_meta(_row(generic_name="", drug_class="")) == "generic name not listed &middot; class not listed"
