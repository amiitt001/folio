import pytest

from parse import DOCS, parse

COUNTS = {"IT": 125, "DPDP": 43, "DPR": 23, "ITR": 23}


@pytest.fixture(scope="module")
def parsed():
    return {doc: len(parse(DOCS[doc]["path"], doc)) for doc in COUNTS}


@pytest.mark.parametrize("doc,count", COUNTS.items())
def test_document_count(parsed, doc, count):
    assert parsed[doc] == count


def test_total_count(parsed):
    assert sum(parsed.values()) == 214, parsed
