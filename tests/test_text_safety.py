from services.text_safety import esc, html_to_text, safe_http_url


def test_html_to_text_strips_tags_scripts_and_keeps_paragraphs():
    t = html_to_text("<p>Satu &amp; dua</p><p>Tiga</p><script>alert(1)</script><img src=x onerror=alert(1)>")
    assert t == "Satu & dua\n\nTiga"
    assert "<" not in html_to_text("<b onclick='x'>aman</b>")


def test_json_array_fields_are_unwrapped():
    # Real corpus quirk (found in browser QA): text stored as a JSON list of strings.
    assert html_to_text('["What is X?", "<p>X is a drug.</p>"]') == "What is X?\n\nX is a drug."
    assert html_to_text("[not json]") == "[not json]"      # non-JSON brackets untouched
    assert html_to_text('["<script>alert(1)</script>ok"]') == "ok"


def test_escape_neutralises_markup_after_unescape():
    # &lt;script&gt; becomes literal "<script>" text after html_to_text, esc() must neutralise it.
    t = html_to_text("&lt;script&gt;alert(1)&lt;/script&gt;")
    assert "<script>" not in esc(t) and "&lt;script&gt;" in esc(t)
    assert esc(None) == "" and esc('"><x>') == "&quot;&gt;&lt;x&gt;"


def test_safe_url():
    assert safe_http_url("https://example.org/a") == "https://example.org/a"
    for bad in ("javascript:alert(1)", "data:text/html,x", "ftp://x", "", None, "https://x.org/'><script>"):
        assert safe_http_url(bad) == ""
