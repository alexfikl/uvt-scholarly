# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import pathlib

import pytest

from uvt_scholarly.logging import make_logger

log = make_logger(__name__)
DATADIR = pathlib.Path(__file__).parent / "data"


# {{{ test_read_from_csv


@pytest.mark.parametrize("filename", ["savedrecs.txt", "savedrecs_cited_by.txt"])
def test_read_from_csv(filename: str) -> None:
    from uvt_scholarly.wos import read_from_csv

    publications = read_from_csv(DATADIR / filename, include_citations=True)
    assert publications

    for pub in publications:
        log.info("%s", pub)
        assert not pub.cited_by
        assert pub.citations


# }}}


# {{{ test_read_from_bib


@pytest.mark.parametrize("filename", ["savedrecs.bib", "savedrecs_cited_by.bib"])
def test_read_from_bib(filename: str) -> None:
    pytest.importorskip("bibtexparser")

    from uvt_scholarly.wos import read_from_bib

    publications = read_from_bib(DATADIR / filename, include_citations=True)
    assert publications

    for pub in publications:
        log.info("%s", pub)
        assert not pub.cited_by
        assert pub.citations


# }}}


# {{{ test_parse_bib_category


def test_parse_bib_category() -> None:
    from uvt_scholarly.scores import JournalCategory
    from uvt_scholarly.wos import parse_bib_category

    assert parse_bib_category("A*:2025") == (JournalCategory.S, 2025)
    assert parse_bib_category("B:2026") == (JournalCategory.B, 2026)
    assert parse_bib_category("C") is None

    with pytest.raises(ValueError, match="'year' is not an integer"):
        parse_bib_category("A*:20xx")

    with pytest.raises(ValueError, match="unknown category"):
        parse_bib_category("X:2025")


# }}}


# {{{ test_parse_isbn


def test_parse_isbn() -> None:
    from uvt_scholarly.identifiers import ISBN13
    from uvt_scholarly.wos import parse_isbn

    assert parse_isbn("") is None
    assert parse_isbn("   ") is None

    # NOTE: valid ISBN-10 identifiers are converted to ISBN-13
    for value in ("0306406152", "0-306-40615-2", "0 306 40615 2"):
        isbn = parse_isbn(value)
        assert isbn is not None
        assert isinstance(isbn, ISBN13)
        assert isbn.is_valid
        assert str(isbn) == "9780306406157"

    for value in ("0306406153", "not-an-isbn", "9781000000008"):
        with pytest.raises(ValueError, match="ISBN is not valid"):
            parse_isbn(value)


# }}}


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        exec(sys.argv[1])
    else:
        pytest.main([__file__])
