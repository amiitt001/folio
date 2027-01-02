"""Resolve complete provision citations such as ``DPDP § 6`` in Library.

This module is deliberately dependency-free so citation parsing can be tested
offline without loading the embedding model in ``engine.py``.
"""

import re

# Documents whose provisions are sections, and documents whose provisions are
# rules.  The keys are the document IDs stored in SQLite.
SECTION_DOCS = ("DPDP", "IT")
RULE_DOCS = ("DPR", "ITR")
KNOWN_DOCS = SECTION_DOCS + RULE_DOCS

_CITATION = re.compile(
    r"^\s*"
    r"(?:(?P<doc>(?!section\b|sec\.?\b|rule\b)[A-Za-z]{2,5})\s*)?"
    r"(?:(?P<marker>§|section|sec\.?|rule)\s*)?"
    r"(?P<num>\d+[A-Za-z]{0,2})"
    r"\s*$",
    re.IGNORECASE,
)


def _normalise_num(num):
    match = re.fullmatch(r"0*(\d+)([A-Za-z]{0,2})", num)
    return match.group(1) + match.group(2).upper()


def parse_citation(query):
    """Return ``(doc, marker, num)`` for a complete citation, else ``None``.

    ``doc`` is ``None`` for a citation such as ``§ 6`` that names no document.
    A bare number or an ordinary phrase is not a citation: either a document
    ID or a section/rule marker must be present, and nothing else may follow
    the provision number.
    """
    match = _CITATION.match(query or "")
    if not match:
        return None
    doc = match.group("doc").upper() if match.group("doc") else None
    marker = match.group("marker").lower() if match.group("marker") else None
    if marker in ("sec", "sec."):
        marker = "section"
    if doc is None and marker is None:
        return None
    return doc, marker, _normalise_num(match.group("num"))


def _label(doc, num):
    return f"{doc} {'Rule' if doc in RULE_DOCS else '§'} {num}"


def _matches(db, num, doc=None):
    rows = db.execute(
        "select id,num,title,doc from sections "
        "where num=? and (? is null or doc=?) order by doc,id",
        (num, doc, doc),
    ).fetchall()
    return [dict(row) for row in rows]


def resolve_citation(db, query, doc_filter=""):
    """Resolve ``query`` against SQLite without overriding the doc filter.

    Returns a dict with ``status`` one of ``none`` (ordinary phrase search),
    ``found``, ``ambiguous``, ``missing`` or ``conflict``; ``matches`` holds
    provision choices as dicts with id/num/title/doc; ``message`` is a clear
    reader-facing explanation for every status except ``none``/``found``.
    """
    parsed = parse_citation(query)
    if parsed is None:
        return dict(status="none", matches=[], message="")
    doc, marker, num = parsed
    doc_filter = (doc_filter or "").upper()

    if doc is not None and doc not in KNOWN_DOCS:
        return dict(
            status="missing",
            matches=[],
            message=(
                f"No document “{doc}” is in the library. "
                f"Try one of: {', '.join(KNOWN_DOCS)}."
            ),
        )

    if doc is not None and marker is not None:
        expected = "rule" if doc in RULE_DOCS else "section"
        if marker not in (expected, "§" if expected == "section" else ""):
            return dict(
                status="missing",
                matches=[],
                message=(
                    f"{doc} provisions are {expected}s, not {marker}s. "
                    f"Try “{_label(doc, num)}”."
                ),
            )

    if doc is not None:
        matches = _matches(db, num, doc)
        if not matches:
            return dict(
                status="missing",
                matches=[],
                message=f"No provision {_label(doc, num)} was found.",
            )
        if doc_filter and doc_filter != doc:
            return dict(
                status="conflict",
                matches=matches,
                message=(
                    f"{_label(doc, num)} is outside the active {doc_filter} "
                    "filter, so it was not opened. Choose it below to open "
                    "it anyway, or clear the filter."
                ),
            )
        return dict(status="found", matches=matches, message="")

    # No document named: the active filter, when set, settles the citation.
    if doc_filter:
        matches = _matches(db, num, doc_filter)
        if matches:
            return dict(status="found", matches=matches, message="")
        elsewhere = _matches(db, num)
        if elsewhere:
            return dict(
                status="conflict",
                matches=elsewhere,
                message=(
                    f"No provision {num} exists in {doc_filter}. "
                    "It exists in the document(s) below; choose one to open "
                    "it, or clear the filter."
                ),
            )
        return dict(
            status="missing",
            matches=[],
            message=f"No provision {num} was found in {doc_filter} or elsewhere.",
        )

    matches = _matches(db, num)
    if not matches:
        return dict(
            status="missing",
            matches=[],
            message=f"No provision {num} was found in any document.",
        )
    if len(matches) == 1:
        return dict(status="found", matches=matches, message="")
    return dict(
        status="ambiguous",
        matches=matches,
        message=(
            f"Provision {num} exists in more than one document. "
            "Choose the one you meant:"
        ),
    )
