"""Offline tests for excerpt-to-PDF-page mapping (issue #28)."""

import json

from pages import page_label, page_range, parse_spans
from parse import rows_from_pages

# Body built from two PDF pages: offsets 0-9 on page 4, 10-19 on page 5.
SPANS = [[0, 10, 4], [10, 20, 5]]


def test_quote_on_second_page_of_provision():
    assert page_range(SPANS, 12, 18) == (5, 5)
    assert page_label(5, 5) == "page 5"


def test_quote_spanning_pages_reports_range():
    assert page_range(SPANS, 8, 12) == (4, 5)
    assert page_label(4, 5) == "pages 4–5"


def test_repeated_wording_uses_offsets_not_text_search():
    body = "consent is required. consent is required."
    spans = [[0, 21, 4], [21, len(body), 5]]
    second = body.rindex("consent")
    assert page_range(spans, second, second + len("consent")) == (5, 5)


def test_legacy_or_invalid_spans_have_no_exact_page():
    assert parse_spans(None) == []
    assert parse_spans("") == []
    assert parse_spans("not json") == []
    assert page_range(None, 0, 5) is None
    assert page_range([], 0, 5) is None


def test_spans_round_trip_through_json():
    assert parse_spans(json.dumps(SPANS)) == SPANS
    assert page_range(json.dumps(SPANS), 0, 3) == (4, 4)


def test_parser_preserves_page_boundaries():
    rows = rows_from_pages(
        [
            "6. Consent heading\nfirst page text",
            "second page text\n7. Next heading\nnext body",
        ]
    )
    title, page, body, spans = rows["6"]
    assert page == 1
    assert body == "6. Consent heading first page text second page text"
    assert page_range(spans, body.index("second"), len(body)) == (2, 2)
    assert page_range(spans, 0, len(body)) == (1, 2)
    assert rows["7"][1] == 2
