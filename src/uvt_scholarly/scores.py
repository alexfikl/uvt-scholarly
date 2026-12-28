# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import enum
from dataclasses import replace
from typing import TYPE_CHECKING

from uvt_scholarly.logging import make_logger
from uvt_scholarly.utils import OrderedEnum

if TYPE_CHECKING:
    from uvt_scholarly.publication import Publication
    from uvt_scholarly.uefiscdi import Database

log = make_logger(__name__)


# {{{ Quartile


@enum.unique
class Quartile(OrderedEnum):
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
    db: Database,
    *,
    window: tuple[int, int],
    force: bool = False,
) -> tuple[Publication, ...]:
    """Fill in the scores for each publication.

    Publications that do not have known scores in the database are left as is.
    The score added to each publication is the maximum over *window*.

    Parameters:
        window: Half-open ``(start, end)`` tuple of list publication years over
            which the score is taken, equivalent to ``range(start, end)``.
    """
    result = []
    for pub in pubs:
        if not force and db.score_type in pub.journal.scores:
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

        value = db.max_score_by_issn(issn, window=window)
        if value is not None:
            new_scores = {**pub.journal.scores, db.score_type: value}
            new_pub = replace(pub, journal=replace(pub.journal, scores=new_scores))
        else:
            log.warning(
                "Cannot find %s score for journal '%s' with ISSN '%s'.",
                db.score_type.name,
                pub.journal.name,
                issn,
            )

            new_pub = replace(pub)

        result.append(new_pub)

    return tuple(result)


# }}}


# {{{ add_journal_quartiles


def add_journal_quartiles(
    pubs: tuple[Publication, ...],
    db: Database,
    *,
    window: tuple[int, int],
    force: bool = False,
) -> tuple[Publication, ...]:
    """Fill in the AIS quartile of each journal.

    The quartile is the most favorable one found in *window*, a half-open
    ``(start, end)`` tuple of list publication years. Publications whose
    journal cannot be found are left unchanged.
    """
    if db.score_type != JournalScore.AIS:
        raise ValueError(f"unsupported database: {db!r} (expected an AIS database)")

    score = JournalScore.AIS
    result = []
    for pub in pubs:
        if not force and score in pub.journal.quartile:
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

        quartile = db.find_best_quartile_by_issn(issn, window=window)
        if quartile is None:
            log.warning(
                "Cannot find quartile for journal '%s' with ISSN '%s'.",
                pub.journal.name,
                issn,
            )
            result.append(pub)
            continue

        result.append(
            replace(
                pub,
                journal=replace(
                    pub.journal,
                    quartile={**pub.journal.quartile, score: quartile},
                ),
            )
        )

    return tuple(result)


# }}}


# {{{ add_journal_category


@enum.unique
class JournalCategory(OrderedEnum):
    """Category to which a journal belongs to in the CS scoring system.

    This system is roughly based on the quartiles offered by UEFISCDI (through
    Web of Science), with some additional rules to make it more difficult to
    automate.
    """

    S = 4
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
            return cls.S

        try:
            return cls[value]
        except KeyError:
            raise ValueError(f"unknown category: {value!r}") from None


def add_journal_category(
    pubs: tuple[Publication, ...],
    db: Database,
    *,
    force: bool = False,
) -> tuple[Publication, ...]:
    """Fill in the category of each journal from the closest previous database.

    The category is determined using the UEFISCDI AIS list corresponding to
    the publication year, following the methodology. If that list is not
    available, the closest previous available list is used.
    """
    if db.score_type != JournalScore.AIS:
        raise ValueError(f"unsupported database: {db!r} (expected an AIS database)")

    database_years = sorted(db.available_years())
    score = JournalScore.AIS
    result = []
    for pub in pubs:
        # NOTE: do not overwrite existing categories
        if not force and score in pub.journal.category:
            result.append(pub)
            continue

        # NOTE: `target` is the database year for `pub.year`.
        target = pub.year + 1
        candidates = [year for year in database_years if year <= target]
        year = max(candidates) if candidates else None

        if year is None:
            log.warning(
                "No UEFISCDI list available on or before %d for publication "
                "published in %d.",
                target,
                pub.year,
            )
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
                    category={**pub.journal.category, score: (category, year)},
                ),
            )
        )

    return tuple(result)


# }}}
