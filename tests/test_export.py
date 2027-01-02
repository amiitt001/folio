from export import to_markdown

SOURCES = {7: {"name": "DPDP Act", "url": "https://example.gov/dpdp.pdf", "page": 4}}
HIT = {"sid": 7, "doc": "DPDP", "num": "6", "title": "Consent", "text": "(1) Consent *shall*\n    be free."}


def test_answer_and_citation():
    md = to_markdown("What is consent?", {"quote": HIT["text"], "hits": [HIT], "status": "Source extract"}, "2027-01-02", SOURCES)
    assert md.startswith("# What is consent?\n")
    assert "## Cited provisions" in md
    assert "### [1] DPDP § 6: Consent" in md
    assert "page 4" in md and "https://example.gov/dpdp.pdf" in md
    assert "> (1) Consent \\*shall\\*\n> be free." in md


def test_without_model():
    md = to_markdown("q?", {"quote": "", "hits": [HIT], "status": "Model unavailable."}, "2027-01-02", SOURCES)
    assert "Model unavailable." in md
    assert "## Matching provisions" in md


def test_no_matches():
    md = to_markdown("q?", {"quote": "", "hits": [], "status": "No matches found."}, "2027-01-02", {})
    assert "No matches found." in md
    assert "provisions" not in md
