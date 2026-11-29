# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from uvt_scholarly.logging import make_logger

if TYPE_CHECKING:
    from collections.abc import Sequence

    from uvt_scholarly.publication import Publication


log = make_logger(__name__)


# {{{ add_cited_by


def add_cited_by(
    pubs: Sequence[Publication],
    citations: Sequence[Publication],
) -> tuple[Publication, ...]:
    """Fill out the *cited_by* entry of a
    [Publication][uvt_scholarly.publication.Publication].

    This function matches the given *citations* to their respective *pubs*
    based on the DOI. The *citations* must have the
    [Publication.citations][uvt_scholarly.publication.Publication.citations]
    field filled in (e.g. by passing in *include_citations* to
    [read_from_csv][uvt_scholarly.wos.read_from_csv]).
    """
    doi_to_pub = {pub.doi: pub for pub in pubs if pub.doi is not None}

    # FIXME: the citations are no longer needed after this. remove them?
    for cite in citations:
        for doi in cite.citations:
            if (pub := doi_to_pub.get(doi)) is not None:
                doi_to_pub[doi] = replace(pub, cited_by=(*pub.cited_by, cite))

    return tuple(doi_to_pub.get(pub.doi, pub) for pub in pubs)


# }}}
