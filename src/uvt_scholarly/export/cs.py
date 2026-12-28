# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import enum
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from uvt_scholarly.core import ConferenceRank
from uvt_scholarly.export.common import format_number_ro
from uvt_scholarly.logging import make_logger
from uvt_scholarly.metadata import (
    GRANT_ROLE_NAME,
    POSITION_NAME,
    Candidate,
    DoctoralCommittee,
    DoctoralRole,
    EventRole,
    Grant,
    GrantRole,
    Position,
    Role,
    RoleKind,
    Scope,
    Software,
    SoftwareKind,
)
from uvt_scholarly.publication import (
    Author,
    DocumentType,
    Publication,
)
from uvt_scholarly.qs import UniversityRanking
from uvt_scholarly.scores import JournalCategory, JournalScore
from uvt_scholarly.sense import PublisherCategory
from uvt_scholarly.utils import OrderedEnum

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Mapping, Sequence

log = make_logger(__name__)

# {{{ categories


@enum.unique
class Category(OrderedEnum):
    """A common category used to compare all the CS scoring indicators.

    Journals and conferences use their own categories and ranks, while other
    indicators (e.g. grants) do not have one, so they are all mapped to this
    common category for the perspective thresholds.
    """

    S = 4
    """Referred to as $A^*$ in the documentation."""
    A = 3
    B = 2
    C = 1
    D = 0

    @classmethod
    def from_string(cls, value: str) -> Category:
        """Parse a category from a human-readable string."""
        value = value.strip().upper()
        if value == "A*":
            return cls.S

        try:
            return cls[value]
        except KeyError:
            raise ValueError(f"unknown category: {value!r}") from None


JOURNAL_CATEGORY_TO_CRITERION = {
    category: Category[category.name] for category in JournalCategory
}
"""Map a journal category to the common criterion category."""

CONFERENCE_RANK_TO_CRITERION = {
    ConferenceRank.S: Category.S,
    ConferenceRank.A: Category.A,
    ConferenceRank.B: Category.B,
    ConferenceRank.C: Category.C,
    ConferenceRank.D: Category.D,
    # NOTE: unranked conferences are treated as the lowest category
    ConferenceRank.Unranked: Category.D,
    ConferenceRank.National: Category.D,
    ConferenceRank.Published: Category.D,
    ConferenceRank.Multiconference: Category.D,
}
"""Map a CORE conference rank to the common criterion category."""

# }}}


# {{{ utils


def _format_author(au: Author) -> str:
    if au.first_name is not None:
        return f"{au.first_name[0]}. {au.last_name}"
    else:
        return f"{au.last_name}"


def filter_csv_format_authors(pub: Publication) -> str:
    return ", ".join(_format_author(au) for au in pub.authors)


def filter_csv_format_volume(pub: Publication) -> str:
    parts = []
    if pub.volume:
        parts.append(f"vol. {pub.volume}")

    if pub.issue:
        parts.append(f"nr. {pub.issue}")

    if pages := str(pub.pages):
        parts.append(f"pp. {pages}".replace("--", "-"))

    return ", ".join(parts)


def filter_latex_encode(text: str) -> str:
    from uvt_scholarly.export.common import unicode_to_latex

    return unicode_to_latex(text)


def filter_latex_format_authors(pub: Publication, last_name: str) -> str:
    return ", ".join(
        (
            rf"\textbf{{{filter_latex_encode(_format_author(au))}}}"
            if au.last_name == last_name
            else filter_latex_encode(_format_author(au))
        )
        for au in pub.authors
    )


def filter_latex_format_volume(pub: Publication) -> str:
    parts = []
    if pub.volume:
        parts.append(rf"vol.\ {pub.volume}")

    if pub.issue:
        parts.append(rf"nr.\ {pub.issue}")

    pages = pub.pages
    if pages.start:
        if pages.end:
            parts.append(rf"pp.\ {pages.start}--{pages.end}")
        else:
            parts.append(rf"art.\ no.\ {pages.start}")

    return ", ".join(parts)


def _publication_scoring(pub: Publication) -> tuple[Category, float]:
    """Return the common category and base points for a publication."""
    if pub.conference_rank is not None:
        rank = pub.conference_rank
        return CONFERENCE_RANK_TO_CRITERION[rank], PROCEEDINGS_CATEGORY_POINTS[rank]

    category_year = pub.journal.category.get(JournalScore.AIS)
    if category_year is not None:
        category, _ = category_year
    else:
        category = JournalCategory.D

    return JOURNAL_CATEGORY_TO_CRITERION[category], JOURNAL_CATEGORY_POINTS[category]


CATEGORY_LATEX = {
    Category.S: r"A\textsuperscript{*}",
    Category.A: "A",
    Category.B: "B",
    Category.C: "C",
    Category.D: "D",
}


def filter_category_name(category: Category) -> str:
    return CATEGORY_LATEX[category]


def filter_category(pub: Publication) -> str:
    return filter_category_name(_publication_scoring(pub)[0])


UNIVERSITY_RANKING_NAME = {
    UniversityRanking.Top20: "top 20",
    UniversityRanking.Top100: "top 100",
    UniversityRanking.Top200: "top 200",
    UniversityRanking.Top500: "top 500",
    UniversityRanking.Other: "> 500",
}

DOCTORAL_ROLE_NAME = {
    DoctoralRole.Supervisor: "Conducător",
    DoctoralRole.Member: "Membru",
    DoctoralRole.Evaluator: "Evaluator",
}

SOFTWARE_KIND_NAME = {
    SoftwareKind.Package: "Pachet",
    SoftwareKind.Tool: "Instrument",
    SoftwareKind.Resource: "Resursă",
    SoftwareKind.Dataset: "Set de date",
    SoftwareKind.Other: "Altele",
}


def filter_ranking_name(role: Role) -> str:
    if role.ranking is None:
        return ""

    return UNIVERSITY_RANKING_NAME[role.ranking]


def filter_doctoral_role_name(committee: DoctoralCommittee) -> str:
    return DOCTORAL_ROLE_NAME[committee.role]


def filter_software_kind_name(software: Software) -> str:
    return SOFTWARE_KIND_NAME[software.kind]


def filter_format_score(value: float) -> str:
    return f"{value:.2f}"


def filter_category_value(values: Mapping[Category, float], name: str) -> float:
    return values.get(Category[name], 0)


def filter_category_sum(values: Mapping[Category, float], *names: str) -> float:
    return sum(values.get(Category[name], 0) for name in names)


def filter_citation_points(pub: Publication) -> float:
    return _publication_scoring(pub)[1]


def filter_score_for(summary: ScoreSummary, pub: Publication) -> PublicationScore:
    if pub.identifier in summary.publication_scores:
        return summary.publication_scores[pub.identifier]

    return summary.conference_scores[pub.identifier]


def filter_perspective_score(
    summary: ScoreSummary, criteria: Criteria, perspective: str
) -> float:
    if perspective == "b":
        values = criteria.min_perspective_b
        scores = summary.score_b
    elif perspective == "c":
        values = criteria.min_perspective_c
        scores = summary.score_c
    else:
        raise ValueError(f"unknown perspective: {perspective!r}")

    # NOTE: the smallest category is the cumulative total, e.g. C = A*+A+B+C
    return scores.get(min(values), 0.0)


def filter_perspective_b_ok(summary: ScoreSummary, position: str) -> str:
    criteria = MIN_CRITERIA_FOR_POSITION[Position[position]]
    ok = all(
        summary.score_b.get(category, 0.0) >= threshold
        for category, threshold in criteria.min_perspective_b.items()
    )

    return r"\textbf{DA}" if ok else r"\textit{NU}"


def filter_perspective_c_ok(summary: ScoreSummary, position: str) -> str:
    criteria = MIN_CRITERIA_FOR_POSITION[Position[position]]
    ok = all(
        summary.score_c.get(category, 0.0) >= threshold
        for category, threshold in criteria.min_perspective_c.items()
    )

    return r"\textbf{DA}" if ok else r"\textit{NU}"


def filter_perspective_d_ok(summary: ScoreSummary, position: str) -> str:
    criteria = MIN_CRITERIA_FOR_POSITION[Position[position]]
    ok = summary.score_d >= criteria.min_perspective_d

    return r"\textbf{DA}" if ok else r"\textit{NU}"


def filter_perspective_total(summary: ScoreSummary) -> float:
    # NOTE: match the official sheet, which uses the A*+A+B+C total for B
    b = summary.score_b.get(Category.C, 0.0)
    c = summary.score_c.get(Category.D, 0.0)

    return b + c + summary.score_d


def filter_perspective_total_ok(summary: ScoreSummary, position: str) -> str:
    criteria = MIN_CRITERIA_FOR_POSITION[Position[position]]
    total = (
        summary.score_b.get(min(criteria.min_perspective_b), 0.0)
        + summary.score_c.get(min(criteria.min_perspective_c), 0.0)
        + summary.score_d
    )
    ok = total >= criteria.min_total

    return r"\textbf{DA}" if ok else r"\textit{NU}"


def _format_period(period: tuple[int, int]) -> str:
    start, end = period
    if start == end:
        return str(start)

    return f"{start}--{end}"


def filter_grant_explanation(score: GrantScore) -> str:
    grant = score.grant
    parts = [filter_latex_encode(grant.title)]
    if grant.identifier:
        parts.append(f"Contract: {filter_latex_encode(grant.identifier)}")

    parts.append(f"finanțat de {filter_latex_encode(grant.funder.name)}")
    parts.append(_format_period(grant.period))
    parts.append(GRANT_ROLE_NAME[grant.role])

    if grant.amount is not None:
        amount = format_number_ro(grant.amount.value)
        parts.append(
            f"Buget: aproximativ {amount} {grant.amount.currency}"  # spell: disable
        )

    text = ", ".join(parts)
    if grant.url:
        text = rf"{text}. \url{{{grant.url}}}"

    return text


def filter_visiting_explanation(score: VisitingScore) -> str:
    role = score.role
    parts = [filter_latex_encode(role.name)]
    if role.country:
        parts.append(filter_latex_encode(role.country))

    parts.append(filter_latex_encode(role.role.capitalize()))
    if role.period:
        parts.append(_format_period(role.period))

    if (months := _visiting_months(role)) is not None:
        parts.append(f"{months:g} luni")

    text = ", ".join(parts)
    if role.url:
        text = rf"{text}. \url{{{role.url}}}"

    return text


def filter_doctoral_committee_explanation(score: DoctoralCommitteeScore) -> str:
    committee = score.committee
    parts = [
        filter_latex_encode(committee.student),
        filter_latex_encode(committee.university),
        str(committee.year),
    ]
    if committee.thesis:
        parts.append(f"Teză: {filter_latex_encode(committee.thesis)}")

    if committee.doctoral_school_decision:
        parts.append(filter_latex_encode(committee.doctoral_school_decision))

    return ", ".join(parts)


def filter_software_explanation(score: SoftwareScore) -> str:
    software = score.software
    text = filter_latex_encode(software.name)
    if software.doi:
        text = rf"{text}. \url{{https://doi.org/{software.doi}}}"
    elif software.url:
        text = rf"{text}. \url{{{software.url}}}"

    return text


# }}}


# {{{ criteria


RECENT_YEAR_CUTOFF = 5
"""The span over which the publication is considered."""


JOURNAL_CATEGORY_POINTS = {
    JournalCategory.S: 12,
    JournalCategory.A: 8,
    JournalCategory.B: 4,
    JournalCategory.C: 2,
    JournalCategory.D: 1,
}

# i)
PUBLISHER_CATEGORY_BOOKS_POINTS = {
    PublisherCategory.A: 12,
    PublisherCategory.B: 8,
    PublisherCategory.C: 4,
    PublisherCategory.D: 2,
    PublisherCategory.E: 2,
    PublisherCategory.Z: 2,
    PublisherCategory.Unlisted: 2,
}

PUBLISHER_CATEGORY_CHAPTER_POINTS = {
    PublisherCategory.A: 8,
    PublisherCategory.B: 4,
    PublisherCategory.C: 2,
    PublisherCategory.D: 1,
    PublisherCategory.E: 1,
    PublisherCategory.Z: 1,
    PublisherCategory.Unlisted: 1,
}

# ii)
PROCEEDINGS_CATEGORY_POINTS = {
    ConferenceRank.S: 12,
    ConferenceRank.A: 8,
    ConferenceRank.B: 4,
    ConferenceRank.C: 2,
    ConferenceRank.D: 1,
    ConferenceRank.Unranked: 1,
    ConferenceRank.National: 1,
    ConferenceRank.Published: 1,
    ConferenceRank.Multiconference: 1,
}

# iii)
COURSE_POINTS = 2

# iv)
JOURNAL_EDITOR_POINTS = {
    JournalCategory.S: 36,
    JournalCategory.A: 24,
    JournalCategory.B: 12,
    JournalCategory.C: 6,
    JournalCategory.D: 3,
}

JOURNAL_GUEST_EDITOR_POINTS = {
    JournalCategory.S: 9,
    JournalCategory.A: 6,
    JournalCategory.B: 3,
    JournalCategory.C: 2,
    JournalCategory.D: 1,
}

# v)
GRANT_DIRECTOR_POINTS = {
    Category.S: 10,
    Category.A: 8,
    Category.B: 6,
    Category.C: 4,
    Category.D: 2,
}

GRANT_MEMBER_POINTS = {
    Category.S: 5,
    Category.A: 4,
    Category.B: 3,
    Category.C: 2,
    Category.D: 1,
}

# vi)
CONFERENCE_COMMITTEE_POINTS = {
    ConferenceRank.S: 6,
    ConferenceRank.A: 4,
    ConferenceRank.B: 2,
    ConferenceRank.C: 1,
    ConferenceRank.D: 0.5,
    ConferenceRank.Unranked: 0.5,
    ConferenceRank.National: 0.5,
    ConferenceRank.Published: 0.5,
    ConferenceRank.Multiconference: 0.5,
}

# vii)
EVENT_POINTS = {EventRole.Director: 2, EventRole.OrganizingCommittee: 1}

# viii)
KEYNOTE_POINTS = {
    ConferenceRank.S: 12,
    UniversityRanking.Top20: 12,
    ConferenceRank.A: 8,
    UniversityRanking.Top100: 8,
    ConferenceRank.B: 4,
    UniversityRanking.Top200: 4,
    ConferenceRank.C: 2,
    UniversityRanking.Top500: 2,
    ConferenceRank.D: 1,
    ConferenceRank.Unranked: 1,
    ConferenceRank.National: 1,
    ConferenceRank.Published: 1,
    ConferenceRank.Multiconference: 1,
    UniversityRanking.Other: 1,
}

# ix)
VISITING_POINTS = {
    UniversityRanking.Top20: 12,
    UniversityRanking.Top100: 8,
    UniversityRanking.Top200: 4,
    UniversityRanking.Top500: 2,
    UniversityRanking.Other: 1,
}

# x)
TEAMS_POINTS = {Scope.International: 4, Scope.National: 2, Scope.Local: 1}

# xi)
PHD_EVALUATION_POINTS = {
    UniversityRanking.Top20: 6,
    UniversityRanking.Top100: 4,
    UniversityRanking.Top200: 2,
    UniversityRanking.Top500: 1,
    UniversityRanking.Other: 0.5,
}

# xii)
PHD_COMMITTEE_POINTS = {DoctoralRole.Supervisor: 3, DoctoralRole.Member: 1}

# xiii)
PATENT_POINTS = 12

# xiv)
SOFTWARE_POINTS = 2

# xv)
LEADERSHIP_POINTS = {
    Scope.International: 4,
    Scope.National: 2,
    Scope.Local: 2,
}

# xvi)
AWARDS_POINTS = 1

PERSPECTIVE_D_SOFTWARE_CAP = 0.10
"""Maximum share of the other perspective D indicators that software can add."""

VISITING_MAX_POINTS = 24
"""Maximum points for a single university visit."""

GRANT_AMOUNT_CATEGORIES = (
    (500_000, Category.S),
    (200_000, Category.A),
    (100_000, Category.B),
    (50_000, Category.C),
)


def _grant_points(grant: Grant) -> float:
    if grant.competition not in {Scope.International, Scope.National}:
        log.warning(
            "Grant '%s' was not obtained through a national or international "
            "competition. Skipping.",
            grant.title,
        )
        return 0.0

    if grant.amount is None:
        log.warning("Grant '%s' has no amount. Skipping.", grant.title)
        return 0.0

    if grant.amount.currency != "EUR":
        log.warning(
            "Grant '%s' is in '%s', assuming the value is in EUR.",
            grant.title,
            grant.amount.currency,
        )

    if grant.role is GrantRole.Director:
        points = GRANT_DIRECTOR_POINTS
    else:
        points = GRANT_MEMBER_POINTS

    for threshold, category in GRANT_AMOUNT_CATEGORIES:
        if grant.amount.value >= threshold:
            return points[category]

    return points[Category.D]


def _visiting_months(role: Role) -> float | None:
    if role.duration_months is not None:
        return role.duration_months

    if role.teaching_hours is not None:
        return role.teaching_hours / 16

    return None


def _visiting_points(role: Role) -> float:
    if role.kind is not RoleKind.Visit:
        log.warning("Role '%s' is not a university visit. Skipping.", role.name)
        return 0.0

    if role.ranking is None:
        log.warning("Visit to '%s' has no university ranking. Skipping.", role.name)
        return 0.0

    months = _visiting_months(role)
    if months is None:
        log.warning("Visit to '%s' has no duration. Skipping.", role.name)
        return 0.0

    return min(VISITING_POINTS[role.ranking] * months, VISITING_MAX_POINTS)


def _doctoral_committee_points(committee: DoctoralCommittee) -> float:
    if committee.doctoral_school_decision is None:
        log.warning(
            "Doctoral committee for '%s' has no doctoral school decision.",
            committee.student,
        )

    return PHD_COMMITTEE_POINTS.get(committee.role, 0.0)


def _software_points(software: Software) -> float:
    return SOFTWARE_POINTS / max(1, len(software.authors) - 2)


@dataclass(frozen=True)
class Criteria:
    position: Position
    min_perspective_b: dict[Category, float]
    min_perspective_c: dict[Category, float]
    min_perspective_d: float
    min_total: float

    @property
    def position_name(self) -> str:
        return POSITION_NAME[self.position]


MIN_CRITERIA_FOR_POSITION = {
    # academic
    Position.Professor: Criteria(
        Position.Professor,
        {Category.A: 24, Category.B: 40, Category.C: 56},
        {Category.B: 40, Category.D: 120},
        60,
        236,
    ),
    Position.AssociateProfessor: Criteria(
        Position.AssociateProfessor,
        {Category.B: 16, Category.C: 32},
        {Category.B: 12, Category.D: 48},
        36,
        116,
    ),
    Position.Lecturer: Criteria(
        Position.Lecturer,
        {Category.D: 12},
        {Category.D: 10},
        4,
        26,
    ),
    Position.Assistant: Criteria(
        Position.Assistant,
        {Category.D: 2},
        {Category.D: 0},
        0,
        2,
    ),
    # research
    Position.ResearcherI: Criteria(
        Position.ResearcherI,
        {Category.A: 24, Category.B: 40, Category.C: 56},
        {Category.B: 40, Category.D: 120},
        60,
        236,
    ),
    Position.ResearcherII: Criteria(
        Position.ResearcherII,
        {Category.B: 16, Category.C: 32},
        {Category.B: 12, Category.D: 48},
        36,
        116,
    ),
    Position.ResearcherIII: Criteria(
        Position.ResearcherIII,
        {Category.D: 12},
        {Category.D: 10},
        4,
        26,
    ),
}

# }}}


# {{{ ScoreSummary


@dataclass(frozen=True)
class PublicationScore:
    """Computed CS scoring values for a single publication."""

    category: Category
    points: float
    citation_count: int
    citation_points: float
    citation_counts: Mapping[Category, int]
    citation_points_by_category: Mapping[Category, float]


@dataclass(frozen=True)
class GrantScore:
    """Computed points for a single grant."""

    grant: Grant
    points: float


@dataclass(frozen=True)
class VisitingScore:
    """Computed points for a single university visit."""

    role: Role
    points: float


@dataclass(frozen=True)
class DoctoralCommitteeScore:
    """Computed points for a single doctoral committee."""

    committee: DoctoralCommittee
    points: float


@dataclass(frozen=True)
class SoftwareScore:
    """Computed points for a single software package."""

    software: Software
    points: float


@dataclass(frozen=True)
class PerspectiveDScore:
    """Computed values for the perspective D indicators."""

    grant_scores: Sequence[GrantScore]
    visiting_scores: Sequence[VisitingScore]
    doctoral_committee_scores: Sequence[DoctoralCommitteeScore]
    software_scores: Sequence[SoftwareScore]

    grant_points: float
    visiting_points: float
    doctoral_committee_points: float
    software_points: float

    @property
    def total(self) -> float:
        return (
            self.grant_points
            + self.visiting_points
            + self.doctoral_committee_points
            + self.software_points
        )


@dataclass(frozen=True)
class ScoreSummary:
    publications: Sequence[Publication]
    conferences: Sequence[Publication]
    books: Sequence[Publication]

    publication_scores: Mapping[str, PublicationScore]
    conference_scores: Mapping[str, PublicationScore]

    publication_points: Mapping[Category, float]
    conference_points: Mapping[Category, float]

    citation_counts: Mapping[Category, int]
    citation_points: Mapping[Category, float]

    publication_citation_counts: Mapping[Category, int]
    publication_citation_points: Mapping[Category, float]
    conference_citation_counts: Mapping[Category, int]
    conference_citation_points: Mapping[Category, float]

    publication_citation_total: int
    publication_citation_points_total: float
    conference_citation_total: int
    conference_citation_points_total: float

    score_b: Mapping[Category, float]
    score_c: Mapping[Category, float]
    perspective_d: PerspectiveDScore

    @property
    def score_d(self) -> float:
        return self.perspective_d.total


def sortedpubs(pubs: Sequence[Publication]) -> tuple[Publication, ...]:
    return tuple(sorted(pubs, key=lambda p: p.year, reverse=True))


def _cumulative_points(
    points: Mapping[Category, float],
) -> dict[Category, float]:
    result = {}
    total = 0.0
    for category in sorted(Category, reverse=True):
        total += points.get(category, 0.0)
        result[category] = total

    return result


def _sum_points(
    scores: Mapping[str, PublicationScore],
) -> dict[Category, float]:
    result: dict[Category, float] = {}
    for score in scores.values():
        result[score.category] = result.get(score.category, 0.0) + score.points

    return result


def _sum_citations(
    scores: Mapping[str, PublicationScore],
) -> tuple[dict[Category, int], dict[Category, float]]:
    counts: dict[Category, int] = {}
    points: dict[Category, float] = {}

    for score in scores.values():
        for category, count in score.citation_counts.items():
            counts[category] = counts.get(category, 0) + count

        for category, value in score.citation_points_by_category.items():
            points[category] = points.get(category, 0.0) + value

    return counts, points


def _make_publication_score(pub: Publication) -> PublicationScore:
    category, score = _publication_scoring(pub)
    nauthors = max(1, len(pub.authors) - 2)
    points = score / nauthors

    citation_counts: dict[Category, int] = {}
    citation_points: dict[Category, float] = {}
    for cite in pub.cited_by:
        cite_category, cite_score = _publication_scoring(cite)
        citation_counts[cite_category] = citation_counts.get(cite_category, 0) + 1
        citation_points[cite_category] = (
            citation_points.get(cite_category, 0.0) + cite_score
        )

    citation_points = {
        category: value / nauthors for category, value in citation_points.items()
    }

    return PublicationScore(
        category=category,
        points=points,
        citation_count=sum(citation_counts.values()),
        citation_points=sum(citation_points.values()),
        citation_counts=citation_counts,
        citation_points_by_category=citation_points,
    )


def _make_perspective_d_score(candidate: Candidate) -> PerspectiveDScore:
    grant_scores = tuple(
        GrantScore(grant, _grant_points(grant)) for grant in candidate.grants
    )
    visiting_scores = tuple(
        VisitingScore(role, _visiting_points(role)) for role in candidate.visiting
    )
    doctoral_committee_scores = tuple(
        DoctoralCommitteeScore(committee, _doctoral_committee_points(committee))
        for committee in candidate.phd_committee
    )
    software_scores = tuple(
        SoftwareScore(software, _software_points(software))
        for software in candidate.software
    )

    grant_points = sum(score.points for score in grant_scores)
    visiting_points = sum(score.points for score in visiting_scores)
    doctoral_committee_points = sum(score.points for score in doctoral_committee_scores)

    software_points = sum(score.points for score in software_scores)
    software_cap = PERSPECTIVE_D_SOFTWARE_CAP * (
        grant_points + visiting_points + doctoral_committee_points
    )
    if software_points > software_cap and software_points > 0.0:
        scale = software_cap / software_points
        software_scores = tuple(
            replace(score, points=score.points * scale) for score in software_scores
        )
        software_points = software_cap
        log.info(
            "Software points are capped at %.2f (%.0f%% of the other "
            "perspective D indicators).",
            software_cap,
            100 * PERSPECTIVE_D_SOFTWARE_CAP,
        )

    return PerspectiveDScore(
        grant_scores=grant_scores,
        visiting_scores=visiting_scores,
        doctoral_committee_scores=doctoral_committee_scores,
        software_scores=software_scores,
        grant_points=grant_points,
        visiting_points=visiting_points,
        doctoral_committee_points=doctoral_committee_points,
        software_points=software_points,
    )


def make_score_summary(candidate: Candidate) -> ScoreSummary:
    publications = []
    conferences = []
    books = []

    def update_citations(pub: Publication) -> Publication:
        cited_by = [
            cite
            for cite in pub.cited_by
            if not any(
                author.last_name.casefold() == candidate.last_name.casefold()
                for author in cite.authors
            )
        ]

        return replace(
            pub,
            cited_by=sortedpubs(cited_by),
            cited_by_count=len(cited_by),
        )

    for pub in candidate.publications:
        pub = update_citations(pub)  # ruff:ignore[redefined-for-or-with-target]
        if pub.dtype in {DocumentType.Book, DocumentType.BookChapter}:
            books.append(pub)
        elif pub.dtype == DocumentType.ProceedingsPaper:
            conferences.append(pub)
        elif pub.dtype in {DocumentType.Article, DocumentType.Review}:
            publications.append(pub)
        else:
            log.warning(
                "Publication has unknown type '%s': '%s'", pub.dtype.name, pub.title
            )

    publications = sortedpubs(publications)
    conferences = sortedpubs(conferences)
    books = sortedpubs(books)

    publication_scores = {
        pub.identifier: _make_publication_score(pub) for pub in publications
    }
    conference_scores = {
        pub.identifier: _make_publication_score(pub) for pub in conferences
    }

    publication_points = _sum_points(publication_scores)
    conference_points = _sum_points(conference_scores)

    score_points = dict(publication_points)
    for category, value in conference_points.items():
        score_points[category] = score_points.get(category, 0.0) + value

    publication_citation_counts, publication_citation_points = _sum_citations(
        publication_scores
    )
    conference_citation_counts, conference_citation_points = _sum_citations(
        conference_scores
    )

    citation_counts = dict(publication_citation_counts)
    for category, count in conference_citation_counts.items():
        citation_counts[category] = citation_counts.get(category, 0) + count

    citation_points = dict(publication_citation_points)
    for category, value in conference_citation_points.items():
        citation_points[category] = citation_points.get(category, 0.0) + value

    return ScoreSummary(
        publications=publications,
        conferences=conferences,
        books=books,
        publication_scores=publication_scores,
        conference_scores=conference_scores,
        publication_points=publication_points,
        conference_points=conference_points,
        citation_counts=citation_counts,
        citation_points=citation_points,
        publication_citation_counts=publication_citation_counts,
        publication_citation_points=publication_citation_points,
        conference_citation_counts=conference_citation_counts,
        conference_citation_points=conference_citation_points,
        publication_citation_total=sum(
            score.citation_count for score in publication_scores.values()
        ),
        publication_citation_points_total=sum(
            score.citation_points for score in publication_scores.values()
        ),
        conference_citation_total=sum(
            score.citation_count for score in conference_scores.values()
        ),
        conference_citation_points_total=sum(
            score.citation_points for score in conference_scores.values()
        ),
        score_b=_cumulative_points(score_points),
        score_c=_cumulative_points(citation_points),
        perspective_d=_make_perspective_d_score(candidate),
    )


# }}}


# {{{ export_publications_csv

PUBLICATION_FIELD_NAMES = (
    "Nr. crt.",
    "Titlu",
    "Autori",
    "Revista",
    "Vol., nr., pg.",
    "An",
    "Categorie forum",  # spell: disable
    "Nr. autori",
    "Punctaj P",
    "Număr citări",
    "Punctaj citări",
    "Punctaj citări",
)

CONFERENCE_FIELD_NAMES = (
    "Nr. crt.",
    "Titlu",
    "Autori",
    "Conferință",
    "Vol., nr., pg.",
    "An",
    "Categorie forum",  # spell: disable
    "Nr. autori",
    "Volum Workshop",
    "Punctaj P",
    "Număr citări",
    "Punctaj citări",
    "Punctaj citări",
)

CITATION_FIELD_NAMES = (
    "Nr. Crt.",
    "Titlu",
    "Autori",
    "Forum (Revistă, Conferință)",
    "Vol., nr., pg.",
    "An",
    "Categorie forum",  # spell: disable
    "Punctaj P",
)


def export_publications_csv(
    filename: pathlib.Path,
    candidate: Candidate,
    *,
    encoding: str = "utf-8",
    dialect: str = "excel",
    overwrite: bool = False,
) -> None:
    if not overwrite and filename.exists():
        raise FileExistsError(filename)

    import csv
    from datetime import datetime

    most_recent_year = datetime.now().year - RECENT_YEAR_CUTOFF
    scores = make_score_summary(candidate)

    with open(filename, "w", encoding=encoding) as f:
        writer = csv.DictWriter(
            f,
            PUBLICATION_FIELD_NAMES,
            dialect=dialect,
            quoting=csv.QUOTE_ALL,
        )
        writer.writeheader()

        for i, pub in enumerate(scores.publications):
            if pub.year < most_recent_year:
                continue

            nauthors = len(pub.authors)
            category, pub_points = _publication_scoring(pub)
            pub_score = pub_points / max(1, nauthors - 2)
            writer.writerow(
                dict(
                    zip(
                        PUBLICATION_FIELD_NAMES,
                        [
                            str(i + 1),
                            pub.title,
                            filter_csv_format_authors(pub),
                            pub.journal.name,
                            filter_csv_format_volume(pub),
                            str(pub.year),
                            category.name,
                            str(nauthors),
                            f"{pub_score:.3f}",
                            str(len(pub.cited_by)),
                            "N/A",
                            "N/A",
                        ],
                        strict=True,
                    )
                )
            )

    citesfile = filename.with_stem(f"{filename.stem}.confs")
    with open(citesfile, "w", encoding=encoding) as f:
        writer = csv.DictWriter(
            f,
            CONFERENCE_FIELD_NAMES,
            dialect=dialect,
            quoting=csv.QUOTE_ALL,
        )
        writer.writeheader()

        for i, pub in enumerate(scores.conferences):
            if pub.year < most_recent_year:
                continue

            writer.writerow(
                dict(
                    zip(
                        CONFERENCE_FIELD_NAMES,
                        [
                            str(i),
                            pub.title,
                            filter_csv_format_authors(pub),
                            pub.journal.name,
                            filter_csv_format_volume(pub),
                            str(pub.year),
                            "N/A",
                            str(len(pub.authors)),
                            "N/A",
                            "N/A",
                            str(len(pub.cited_by)),
                            "N/A",
                            "N/A",
                        ],
                        strict=True,
                    )
                )
            )

    confsfile = filename.with_stem(f"{filename.stem}.cites")
    with open(confsfile, "w", encoding=encoding) as f:
        writer = csv.DictWriter(
            f,
            CITATION_FIELD_NAMES,
            dialect=dialect,
            quoting=csv.QUOTE_ALL,
        )
        writer.writeheader()

        for i, pub in enumerate(scores.publications):
            if not pub.cited_by:
                continue

            writer.writerow(
                dict(
                    zip(
                        CITATION_FIELD_NAMES,
                        [
                            str(i + 1),
                            pub.title,
                            filter_csv_format_authors(pub),
                            "",
                            "",
                            str(pub.year),
                            "",
                            "",
                        ],
                        strict=True,
                    )
                )
            )

            for j, cited_by in enumerate(pub.cited_by):
                nauthors = len(cited_by.authors)
                category, cite_points = _publication_scoring(cited_by)
                pub_score = cite_points / max(1, nauthors - 2)

                writer.writerow(
                    dict(
                        zip(
                            CITATION_FIELD_NAMES,
                            [
                                f"{i + 1}.{j + 1}",
                                cited_by.title,
                                filter_csv_format_authors(cited_by),
                                cited_by.journal.name,
                                filter_csv_format_volume(cited_by),
                                str(cited_by.year),
                                category.name,
                                f"{pub_score:.3f}",
                            ],
                            strict=True,
                        )
                    )
                )


# }}}


# {{{ export_publications_latex


def export_publications_latex(
    outfile: pathlib.Path,
    candidate: Candidate,
    *,
    overwrite: bool = False,
) -> None:
    if not overwrite and outfile.exists():
        raise FileExistsError(outfile)

    # {{{ set up jinja environment

    from uvt_scholarly.export.common import get_jinja2_environment

    env = get_jinja2_environment({  # ty: ignore[invalid-argument-type]
        "latex_encode": filter_latex_encode,
        "format_authors": lambda pub: filter_latex_format_authors(
            pub, candidate.last_name
        ),
        "format_volume": filter_latex_format_volume,
        "category": filter_category,
        "category_name": filter_category_name,
        "category_value": filter_category_value,
        "category_sum": filter_category_sum,
        "format_score": filter_format_score,
        "citation_points": filter_citation_points,
        "score_for": filter_score_for,
        "perspective_score": filter_perspective_score,
        "perspective_b_ok": filter_perspective_b_ok,
        "perspective_c_ok": filter_perspective_c_ok,
        "perspective_d_ok": filter_perspective_d_ok,
        "perspective_total": filter_perspective_total,
        "perspective_total_ok": filter_perspective_total_ok,
        "grant_explanation": filter_grant_explanation,
        "visiting_explanation": filter_visiting_explanation,
        "doctoral_committee_explanation": filter_doctoral_committee_explanation,
        "software_explanation": filter_software_explanation,
        "ranking_name": filter_ranking_name,
        "doctoral_role_name": filter_doctoral_role_name,
        "software_kind_name": filter_software_kind_name,
    })

    # }}}

    # {{{ render the template

    from importlib.resources import files

    criteria = MIN_CRITERIA_FOR_POSITION[candidate.target]
    summary = make_score_summary(candidate)

    template_file = files("uvt_scholarly.resources").joinpath("cs.tpl.tex")
    with template_file.open(encoding="utf-8") as f:
        tex = (
            env
            .from_string(f.read())
            .render(summary=summary, candidate=candidate, criteria=criteria)
            .strip()
        )

    with open(outfile, "w", encoding="utf-8") as f:
        f.write(tex)

    # }}}


# }}}
