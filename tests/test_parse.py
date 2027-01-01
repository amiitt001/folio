from pathlib import Path

import pytest

from parse import TITLES, parse

CORPUS = Path(__file__).resolve().parent.parent / "corpus"
COUNTS = {"IT": 125, "DPDP": 43, "DPR": 23, "ITR": 23}


@pytest.fixture(scope="module")
def parsed():
    return {doc: len(parse(CORPUS / f"{doc}.pdf", doc)) for doc in TITLES}


@pytest.mark.parametrize("doc,count", COUNTS.items())
def test_document_count(parsed, doc, count):
    assert parsed[doc] == count


def test_total_count(parsed):
    assert sum(parsed.values()) == 214, parsed
