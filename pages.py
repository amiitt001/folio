"""Map excerpt offsets in a provision body back to PDF pages (issue #28).

A page span is ``[start, end, page]``: the half-open character range
``body[start:end]`` was extracted from PDF page ``page`` (1-based).  Spans are
stored as JSON in ``sections.page_spans`` so an excerpt selected by offset —
not by searching for its text, which repeated wording would confuse — can be
labelled with its exact first and last pages.

Dependency-free so the mapping can be tested offline.

Index migration: ``db.setup`` adds ``sections.page_spans`` and
``chunks.start_offset``/``end_offset`` to existing databases in place.
Rows indexed before this change keep null values and are labelled with the
provision's starting page as a fallback; rebuilding with a fresh ``DATA``
directory populates exact page data.  Saved notes are never rewritten —
notes saved before this change have no quote page fields and the template
labels them as older notes.
"""

import json


def parse_spans(value):
    """Return validated spans from stored JSON (or a list), else ``[]``.

    ``[]`` means exact page data is unavailable, e.g. a database indexed
    before page spans existed; callers must label that fallback clearly.
    """
    if not value:
        return []
    try:
        spans = json.loads(value) if isinstance(value, str) else value
        spans = [[int(start), int(end), int(page)] for start, end, page in spans]
    except (TypeError, ValueError):
        return []
    if any(start < 0 or end <= start or page < 1 for start, end, page in spans):
        return []
    if spans != sorted(spans):
        return []
    return spans


def page_range(spans, start, end):
    """Return ``(first_page, last_page)`` for ``body[start:end]``, or None.

    The range covers every page the excerpt touches, so a quote spanning a
    page break reports both pages.  An empty excerpt at a boundary belongs
    to the page containing that offset.
    """
    spans = parse_spans(spans)
    if not spans or start is None or end is None or end < start:
        return None
    if end == start:
        end = start + 1
    pages = [page for span_start, span_end, page in spans
             if span_start < end and start < span_end]
    if not pages:
        return None
    return pages[0], pages[-1]


def page_label(first, last):
    """Reader-facing label: ``page 4`` or ``pages 4–5``."""
    if first is None:
        return ""
    if last is None or last == first:
        return f"page {first}"
    return f"pages {first}–{last}"
