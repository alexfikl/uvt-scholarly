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
    from uvt_scholarly.predatory import parse_beall_publishers

    result = parse_beall_publishers()

    # FIXME: didn't count that this is the number on the website, but this is
    # just meant to check if anything changes.. which is not great as a unit test
    assert len(result) == 1356


# }}}


# {{{ test_parse_beall_journals


def test_parse_beall_journals() -> None:
    from uvt_scholarly.predatory import parse_beall_journals

    result = parse_beall_journals()

    # FIXME: also didn't check if this is correct on the website
    assert len(result) == 1525


# }}}


# {{{ test_parse_mdpi_journals


@pytest.mark.xfail(raises=httpx2.ConnectTimeout)
def test_parse_mdpi_journals() -> None:
    from uvt_scholarly.predatory import MDPI_JOURNAL_LIST_URL, parse_mdpi_journals
    from uvt_scholarly.utils import download_file

    filename = TMPDIR / "uvt-scholarly-test-predatory-mdpi.xlsx"
    download_file(MDPI_JOURNAL_LIST_URL, filename, follow_redirects=True)

    result = parse_mdpi_journals(filename)
    assert len(result) == 506, len(result)


# }}}

# {{{ test_store_predatory_journals


def test_store_predatory_journals(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from uvt_scholarly import predatory, utils
    from uvt_scholarly.identifiers import ISSN
    from uvt_scholarly.predatory import (
        Journal,
        load_predatory_journals,
        store_predatory_journals,
    )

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
        predatory, "parse_mdpi_journals", lambda *args, **kwargs: journals
    )
    monkeypatch.setattr(predatory, "parse_beall_journals", lambda *args, **kwargs: ())
    monkeypatch.setattr(predatory, "parse_beall_publishers", lambda *args, **kwargs: ())

    filename = tmp_path / "predatory.json"
    store_predatory_journals(filename, force=True)

    assert load_predatory_journals(filename) == (journals, ())


def test_load_predatory_journals_unsupported_schema(tmp_path: pathlib.Path) -> None:
    from uvt_scholarly.predatory import load_predatory_journals
    from uvt_scholarly.utils import json_dump

    filename = tmp_path / "predatory.json"
    json_dump({"journals": []}, filename)

    with pytest.raises(ValueError, match="unsupported predatory database"):
        load_predatory_journals(filename)


# }}}

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        exec(sys.argv[1])
    else:
        pytest.main([__file__])
