# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import pathlib
import tempfile

import httpx2
import pytest

from uvt_scholarly.logging import make_logger

log = make_logger(__name__)
TMPDIR = pathlib.Path(tempfile.gettempdir())

# {{{ test_parse_beall_publishers


def test_parse_beall_publishers() -> None:
    from uvt_scholarly.excludes import parse_beall_publishers

    result = parse_beall_publishers()

    # FIXME: didn't count that this is the number on the website, but this is
    # just meant to check if anything changes.. which is not great as a unit test
    assert len(result) == 1356


# }}}


# {{{ test_parse_beall_journals


def test_parse_beall_journals() -> None:
    from uvt_scholarly.excludes import parse_beall_journals

    result = parse_beall_journals()

    # FIXME: also didn't check if this is correct on the website
    assert len(result) == 1525


# }}}


# {{{ test_parse_mdpi_journals


@pytest.mark.xfail(raises=httpx2.ConnectTimeout)
def test_parse_mdpi_journals() -> None:
    from uvt_scholarly.excludes import MDPI_JOURNAL_LIST_URL, parse_mdpi_journals
    from uvt_scholarly.utils import download_file

    filename = TMPDIR / "uvt-scholarly-test-excludes-mdpi.xlsx"
    download_file(MDPI_JOURNAL_LIST_URL, filename, follow_redirects=True)

    result = parse_mdpi_journals(filename)
    assert len(result) == 506, len(result)


# }}}


# {{{ test_store_excludes


def test_store_excludes(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from uvt_scholarly import excludes, utils
    from uvt_scholarly.excludes import (
        Journal,
        load_excludes,
        store_excludes,
    )
    from uvt_scholarly.identifiers import ISSN

    journals = (
        Journal(
            "Journal of Things",
            "https://example.com/things",
            ISSN.from_string("1234-567X"),
        ),
        Journal("Journal without ISSN", "https://example.com/other", None),
    )

    monkeypatch.setattr(utils, "download_file", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        excludes, "parse_mdpi_journals", lambda *args, **kwargs: journals
    )
    monkeypatch.setattr(excludes, "parse_beall_journals", lambda *args, **kwargs: ())
    monkeypatch.setattr(excludes, "parse_beall_publishers", lambda *args, **kwargs: ())

    filename = tmp_path / "excludes.json"
    store_excludes(filename, force=True)

    assert load_excludes(filename, user_filename=None) == (journals, ())


def test_load_excludes_unsupported_schema(tmp_path: pathlib.Path) -> None:
    from uvt_scholarly.excludes import load_excludes
    from uvt_scholarly.utils import json_dump

    filename = tmp_path / "excludes.json"
    json_dump({"journals": []}, filename)

    with pytest.raises(ValueError, match="unsupported excludes database"):
        load_excludes(filename, user_filename=None)


# }}}


# {{{ test_load_excludes_user_file


def test_load_excludes_user_file(tmp_path: pathlib.Path) -> None:
    from uvt_scholarly.excludes import Journal, Publisher, load_excludes
    from uvt_scholarly.utils import json_dump

    filename = tmp_path / "excludes.json"
    json_dump({"schema": 1, "journals": [], "publishers": []}, filename)

    user_filename = tmp_path / "user-excludes.json"
    json_dump(
        {
            "journals": [{"name": "User Journal"}],
            "publishers": [{"name": "User Publisher"}],
        },
        user_filename,
    )

    journals, publishers = load_excludes(filename, user_filename=user_filename)

    assert journals == (Journal("User Journal", None, None),)
    assert publishers == (Publisher("User Publisher", None),)


def test_load_excludes_missing_user_file(tmp_path: pathlib.Path) -> None:
    from uvt_scholarly.excludes import load_excludes
    from uvt_scholarly.utils import json_dump

    filename = tmp_path / "excludes.json"
    json_dump({"schema": 1, "journals": [], "publishers": []}, filename)

    journals, publishers = load_excludes(
        filename, user_filename=tmp_path / "missing.json"
    )

    assert journals == ()
    assert publishers == ()


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"journals": [{"name": "User Journal"}]},
        {"publishers": [{"name": 1}]},
    ],
)
def test_load_excludes_invalid_user_file(
    tmp_path: pathlib.Path, payload: object
) -> None:
    from uvt_scholarly.excludes import load_excludes
    from uvt_scholarly.utils import json_dump

    filename = tmp_path / "excludes.json"
    json_dump({"schema": 1, "journals": [], "publishers": []}, filename)

    user_filename = tmp_path / "user-excludes.json"
    json_dump(payload, user_filename)

    if not payload:
        with pytest.raises(ValueError, match="invalid excludes"):
            load_excludes(filename, user_filename=user_filename)


def test_exclude_publications_publisher_case(tmp_path: pathlib.Path) -> None:
    from uvt_scholarly.excludes import Publisher, exclude_publications
    from uvt_scholarly.publication import (
        DocumentType,
        Pages,
        Publication,
    )
    from uvt_scholarly.publication import (
        Journal as PublicationJournal,
    )

    pub = Publication(
        authors=(),
        title="Example",
        journal=PublicationJournal(
            name="Some Journal",
            issn=None,
            eissn=None,
            publisher="Example Publisher",
        ),
        year=2026,
        volume="1",
        issue="1",
        pages=Pages("1", None, None),
        doi=None,
        isbn=None,
        dtype=DocumentType.Article,
        identifier="example",
        cited_by_count=0,
        cited_by=(),
        citations={},
    )

    publishers = (Publisher("example publisher", ""),)
    assert exclude_publications((pub,), (), publishers) == ()


# }}}


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        exec(sys.argv[1])
    else:
        pytest.main([__file__])
