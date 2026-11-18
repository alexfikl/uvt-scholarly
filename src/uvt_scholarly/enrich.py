# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from uvt_scholarly.logging import make_logger
from uvt_scholarly.publication import Publication, ScoreType

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Sequence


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

    Publications in *pubs* that do not have a DOI are ignored and will not be
    returned.
    """
    doi_to_pub = {pub.doi: pub for pub in pubs if pub.doi is not None}

    # FIXME: the citations are no longer needed after this. remove them?
    for cite in citations:
        for doi in cite.citations:
            if (pub := doi_to_pub.get(doi)) is not None:
                doi_to_pub[doi] = replace(pub, cited_by=(*pub.cited_by, cite))

    return tuple(pub for pub in doi_to_pub.values())


# }}}


# {{{ add_scores


def add_scores(
    pubs: tuple[Publication, ...],
    dbfile: pathlib.Path,
    *,
    past: int = 5,
    scores: ScoreType | set[ScoreType] | None = None,
) -> tuple[Publication, ...]:
    """Fill in the scores for each publication.

    Publications that do not have known scores in the database are left as is.
    The score added to each publication will be the maximum over the past *past*
    years. This function cannot add just the score from a specific year.

    Parameters:
        past: The past number of years over which the score is taken.
        scores: A list of scores to add. If left empty, no scores are added and the
            publication list is returned as is.
    """
    if not dbfile.exists():
        raise FileNotFoundError(dbfile)

    if scores is None:
        return pubs

    if isinstance(scores, ScoreType):
        scores = {scores}

    for score in scores:
        if score == ScoreType.RIS:
            from uvt_scholarly.uefiscdi.ris import (
                RelativeInfluenceScoreDatabase as Database,
            )
        elif score == ScoreType.RIF:
            from uvt_scholarly.uefiscdi.rif import (
                RelativeImpactFactorDatabase as Database,
            )
        elif score == ScoreType.AIS:
            from uvt_scholarly.uefiscdi.ais import (
                ArticleInfluenceScoreDatabase as Database,
            )
        else:
            raise ValueError(f"unsupported score type: {score}")

        with Database(dbfile) as db:
            result = []
            for pub in pubs:
                if score in pub.journal.scores:
                    result.append(pub)
                    continue

                issn = pub.journal.issn or pub.journal.eissn
                if issn is None:
                    log.error(
                        "Publication has no ISSN: '%s'.",
                        pub.doi if pub.doi else pub.title,
                    )
                    result.append(pub)
                    continue

                value = db.max_score_by_issn(issn, past=past)
                if value is not None:
                    new_scores = {**pub.journal.scores, score: value}
                    new_pub = replace(
                        pub, journal=replace(pub.journal, scores=new_scores)
                    )
                else:
                    log.warning(
                        "Cannot find %s score for journal '%s' with ISSN '%s'.",
                        score.name,
                        pub.journal.name,
                        issn,
                    )

                    new_pub = replace(pub)

                result.append(new_pub)

    return tuple(result)


# }}}


# {{{ add_categories


def add_categories(
    pubs: tuple[Publication, ...],
    dbfile: pathlib.Path,
    *,
    scores: ScoreType | set[ScoreType] | None = None,
    force: bool = False,
) -> tuple[Publication, ...]:
    """Fill in the category of each journal from the closest AIS database.

    The category is determined using the UEFISCDI AIS list corresponding to
    the publication year, following the methodology. If that list is not
    available, the closest available list is used.
    """
    if not dbfile.exists():
        raise FileNotFoundError(dbfile)

    if scores is None:
        return pubs

    if isinstance(scores, ScoreType):
        scores = {scores}

    if scores != {ScoreType.AIS}:
        raise ValueError(f"unsupported score types: {scores}")

    from uvt_scholarly.publication import Category
    from uvt_scholarly.uefiscdi.ais import (
        ArticleInfluenceScoreDatabase as Database,
    )
    from uvt_scholarly.uefiscdi.common import UEFISCDI_DATABASE_URL

    score = ScoreType.AIS
    database_years = sorted(UEFISCDI_DATABASE_URL)

    with Database(dbfile) as db:
        result = []
        for pub in pubs:
            # NOTE: do not overwrite existing quartiles
            if not force and score in pub.journal.quartile:
                result.append(pub)
                continue

            issn = pub.journal.issn or pub.journal.eissn
            if issn is None:
                log.error(
                    "Publication has no ISSN: '%s'.",
                    pub.doi if pub.doi else pub.title,
                )
                category = Category.D
            else:
                # NOTE: older papers and things are published before these
                # databases -- use the closest available year.
                target = pub.year + 1
                year = min(database_years, key=lambda year: abs(year - target))

                category = db.find_category(issn, year=year)
                if category is None:
                    log.warning(
                        "Cannot find category for journal '%s' (ISSN '%s') "
                        "published in %d.",
                        pub.journal.name,
                        issn,
                        pub.year,
                    )
                    category = Category.D

            result.append(
                replace(
                    pub,
                    journal=replace(
                        pub.journal,
                        quartile={**pub.journal.quartile, score: category},
                    ),
                )
            )

    return tuple(result)


# }}}
