# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import pathlib
import tempfile

import pytest

from uvt_scholarly.logging import make_logger

log = make_logger(__name__)
DATADIR = pathlib.Path(__file__).parent / "data"
TMPDIR = pathlib.Path(tempfile.gettempdir())


# {{{ test_add_cited_by


@pytest.mark.parametrize("ext", ["txt", "bib"])
def test_add_cited_by(ext: str) -> None:
    from uvt_scholarly.wos import read_from_bib, read_from_csv

    pubfile = DATADIR / f"savedrecs.{ext}"
    citefile = DATADIR / f"savedrecs_cited_by.{ext}"
    if ext == "txt":
        publications = read_from_csv(pubfile)
        citations = read_from_csv(citefile, include_citations=True)
    elif ext == "bib":
        publications = read_from_bib(pubfile)
        citations = read_from_bib(citefile, include_citations=True)
    else:
        raise ValueError(f"unsupported extension: '{ext}'")

    from uvt_scholarly.citations import add_cited_by

    pubs = add_cited_by(publications, citations)
    assert len(pubs) == len(publications)

    for pub in pubs:
        assert pub.cited_by_count == len(pub.cited_by)


# }}}


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        exec(sys.argv[1])
    else:
        pytest.main([__file__])
