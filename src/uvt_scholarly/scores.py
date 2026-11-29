# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import enum
from dataclasses import replace
from typing import TYPE_CHECKING

from uvt_scholarly.logging import make_logger

if TYPE_CHECKING:
    import pathlib

    from uvt_scholarly.publication import Publication

log = make_logger(__name__)


# {{{ Quartile


@enum.unique
class Quartile(enum.IntEnum):
    """The quartile a journal belongs to."""

    Q1 = 1
    Q2 = 2
    Q3 = 3
    Q4 = 4

    NA = 99
    """The quartile for this publication is not set or not applicable."""


# }}}


# {{{ add_scores


@enum.unique
class JournalScore(enum.Enum):
    """Supported types of Journal scores."""

    AIS = enum.auto()
    """Article Influence Score."""
    JIF = enum.auto()
    """Journal Impact Factor."""
    RIF = enum.auto()
    """Relative Impact Factor."""
    RIS = enum.auto()
    """Relative Influence Score."""

    @property
    def display_name(self) -> str:
        return SCORE_FULL_NAME[self]


SCORE_FULL_NAME: dict[JournalScore, str] = {
    JournalScore.AIS: "Article Influence Score",
    JournalScore.JIF: "Journal Impact Factor",
    JournalScore.RIF: "Relative Impact Factor",
    JournalScore.RIS: "Relative Influence Score",
}
"""A mapping from journal scores to their full names."""


def add_journal_scores(
    pubs: tuple[Publication, ...],
    dbfile: pathlib.Path,
    *,
    past: int = 5,
    scores: JournalScore | set[JournalScore] | None = None,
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
    # FIXME: this should probably add all the scores by default
    if scores is None:
        return pubs

    if not dbfile.exists():
        raise FileNotFoundError(dbfile)

    if isinstance(scores, JournalScore):
        scores = {scores}

    for score in scores:
        if score == JournalScore.RIS:
            from uvt_scholarly.uefiscdi.ris import (
                RelativeInfluenceScoreDatabase as Database,
            )
        elif score == JournalScore.RIF:
            from uvt_scholarly.uefiscdi.rif import (
                RelativeImpactFactorDatabase as Database,
            )
        elif score == JournalScore.AIS:
            from uvt_scholarly.uefiscdi.ais import (
                ArticleInfluenceScoreDatabase as Database,
            )
        elif score == JournalScore.JIF:
            raise NotImplementedError("JIF scores are not implemented")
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

            pubs = tuple(result)

    return pubs


# }}}


# {{{ add_journal_categories


@enum.unique
class JournalCategory(enum.IntEnum):
    """Category to which a journal belongs to in the CS scoring system.

    This system is roughly based on the quartiles offered by UEFISCDI (through
    Web of Science), with some additional rules to make it more difficult to
    automate.
    """

    AA = 4
    """Referred to as $A^*$ in the documentation."""
    A = 3
    B = 2
    C = 1
    D = 0

    @classmethod
    def from_string(cls, value: str) -> JournalCategory:
        """Parse a category from a human-readable string."""
        value = value.strip().upper()
        if value == "A*":
            return cls.AA

        try:
            return cls[value]
        except KeyError:
            raise ValueError(f"unknown category: {value!r}") from None


def add_journal_category(
    pubs: tuple[Publication, ...],
    dbfile: pathlib.Path,
    *,
    force: bool = False,
) -> tuple[Publication, ...]:
    """Fill in the category of each journal from the closest AIS database.

    The category is determined using the UEFISCDI AIS list corresponding to
    the publication year, following the methodology. If that list is not
    available, the closest available list is used.
    """
    if not dbfile.exists():
        raise FileNotFoundError(dbfile)

    from uvt_scholarly.uefiscdi.ais import (
        ArticleInfluenceScoreDatabase as Database,
    )
    from uvt_scholarly.uefiscdi.common import UEFISCDI_DATABASE_URL

    database_years = sorted(UEFISCDI_DATABASE_URL)

    score = JournalScore.AIS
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
                category = JournalCategory.D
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
                    category = JournalCategory.D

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
