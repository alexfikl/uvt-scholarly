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


# {{{ test_parse_sense_classification


@pytest.mark.xfail(raises=httpx2.ReadTimeout)
def test_parse_sense_classification() -> None:
    pytest.importorskip("openpyxl")

    from uvt_scholarly.sense import SENSE_URL, parse_sense_classification
    from uvt_scholarly.utils import download_file

    filename = TMPDIR / "uvt-scholarly-test-sense.xlsx"
    download_file(SENSE_URL, filename)
    result = parse_sense_classification(filename)

    assert len(result) == 1413
    for publisher in result:
        assert publisher.name is not None


# }}}


# {{{ test_store_sense_classification


def test_store_sense_classification(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from uvt_scholarly import sense, utils
    from uvt_scholarly.sense import (
        Publisher,
        PublisherCategory,
        load_sense_classification,
        store_sense_classification,
    )

    publishers = (
        Publisher(
            code="978-0",
            name="Publisher",
            location="Location",
            year=2020,
            category=PublisherCategory.A,
        ),
        Publisher(
            code="978-1",
            name="Publisher 2",
            location=None,
            year=2019,
            category=PublisherCategory.Unlisted,
        ),
    )

    monkeypatch.setattr(utils, "download_file", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        sense, "parse_sense_classification", lambda *args, **kwargs: publishers
    )

    filename = tmp_path / "sense.json"
    store_sense_classification(filename, force=True)

    assert load_sense_classification(filename) == publishers


def test_load_sense_classification_unsupported_schema(
    tmp_path: pathlib.Path,
) -> None:
    from uvt_scholarly.sense import load_sense_classification
    from uvt_scholarly.utils import json_dump

    filename = tmp_path / "sense.json"
    json_dump({"publishers": []}, filename)

    with pytest.raises(ValueError, match="unsupported SENSE publisher database"):
        load_sense_classification(filename)


# }}}

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        exec(sys.argv[1])
    else:
        pytest.main([__file__])
