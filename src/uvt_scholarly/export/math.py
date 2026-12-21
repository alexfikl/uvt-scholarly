# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from uvt_scholarly.export.common import format_number_ro
from uvt_scholarly.logging import make_logger
from uvt_scholarly.metadata import (
    GRANT_ROLE_NAME,
    POSITION_NAME,
    Candidate,
    GrantRole,
    Position,
    Recommendation,
)
from uvt_scholarly.publication import (
    Author,
    DocumentType,
    Publication,
)
from uvt_scholarly.scores import JournalScore

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Sequence

    from uvt_scholarly.metadata import Grant

log = make_logger(__name__)


# {{{ utils


def _format_author(au: Author) -> str:
    if au.first_name is not None:
        return f"{au.first_name[0]}. {au.last_name}"
    else:
        return f"{au.last_name}"


def filter_latex_format_pub(pub: Publication, last_name: str) -> str:
    from uvt_scholarly.export.common import unicode_to_latex

    encode = unicode_to_latex

    parts: list[str] = []

    # authors
    authors = ", ".join(
        (
            rf"\textbf{{{_format_author(au)}}}"
            # FIXME: this isn't a great check. It already failed once
            if au.last_name == last_name
            else _format_author(au)
        )
        for au in pub.authors
    )
    parts.append(authors)

    # title
    parts.append(rf"\enquote{{{encode(pub.title)}}}")

    # journal
    parts.append(rf"\textit{{{encode(str(pub.journal))}}}")

    # volume + year
    if pub.volume:
        parts.append(rf"vol.\ {pub.volume} ({pub.year})")
    else:
        parts.append(f"{pub.year}")

    if pages := str(pub.pages):
        if pub.pages.end is not None:
            parts.append(rf"pp.\ {pages}")
        else:
            parts.append(rf"art. no.\ {pub.pages.start}")

    # doi
    if pub.doi:
        doi = encode(str(pub.doi))
        parts.append(
            rf"\href{{https://doi.org/{pub.doi}}}{{\bfseries\ttfamily doi:{doi}}}"
        )

    return ", ".join(parts)


def filter_latex_format_book(pub: Publication, last_name: str) -> str:
    from uvt_scholarly.export.common import unicode_to_latex

    encode = unicode_to_latex

    parts: list[str] = []

    # authors
    authors = ", ".join(
        (
            rf"\textbf{{{_format_author(au)}}}"
            # FIXME: this isn't a great check. It already failed once
            if au.last_name == last_name
            else _format_author(au)
        )
        for au in pub.authors
    )
    parts.append(authors)

    # title + year
    parts.append(rf"\enquote{{{encode(pub.title)}}} ({pub.year})")

    # publisher
    parts.append(rf"\textit{{{encode(str(pub.journal))}}}")

    if pub.isbn:
        parts.append(f"ISBN:{pub.isbn}")

    return ", ".join(parts)


def filter_latex_format_grant(grant: Grant) -> str:
    parts = []

    # title + identifier + funder + period
    parts.extend([
        rf"\textbf{{{grant.title}}}",
        f"Contract: {grant.identifier or 'N/A'}",
        rf"\textit{{{grant.funder.name}}}",
        (
            f"{grant.period[0]}--{grant.period[1]}"
            if grant.period[0] != grant.period[1]
            else f"{grant.period[0]}"
        ),
        rf"Poziție: \textbf{{{GRANT_ROLE_NAME[grant.role]}}}",
    ])

    if grant.amount:
        parts.append(
            f"Budget: approx. {format_number_ro(grant.amount.value)} "
            f"{grant.amount.currency}"
        )

    if grant.url:
        parts.append(rf"(\href{{{grant.url}}}{{LINK}})")

    return ", ".join(parts)


def filter_latex_format_c3_uvt_standard(criteria: Criteria) -> str:
    if not criteria.min_c3_uvt_projects:
        if criteria.min_c3_uvt_director_projects:
            return f"$\\ge {criteria.min_c3_uvt_director_projects}$ (director)"
        return "--"

    if criteria.min_c3_uvt_director_projects == criteria.min_c3_uvt_projects:
        return f"$\\ge {criteria.min_c3_uvt_projects}$ (director)"

    if criteria.min_c3_uvt_director_projects:
        return (
            f"$\\ge {criteria.min_c3_uvt_projects}$ sau "
            f"$\\ge {criteria.min_c3_uvt_director_projects}$ (director)"
        )

    return f"$\\ge {criteria.min_c3_uvt_projects}$"


def filter_latex_format_c5_uvt_standard(criteria: Criteria) -> str:
    if not criteria.min_c5_uvt_recommendations:
        return "--"

    positions = set(criteria.c5_uvt_recommender_positions)
    if positions == {Position.Professor}:
        return (
            f"$\\ge {criteria.min_c5_uvt_recommendations}$ "
            "(doar de la profesor)"  # spell: disable
        )

    if positions == {Position.Professor, Position.AssociateProfessor}:
        return (
            f"$\\ge {criteria.min_c5_uvt_recommendations}$ "
            "(de la conferențiar sau profesor)"  # spell: disable
        )

    if not positions:
        return f"$\\ge {criteria.min_c5_uvt_recommendations}$"

    names = " sau ".join(
        POSITION_NAME[p].lower() for p in criteria.c5_uvt_recommender_positions
    )
    return f"$\\ge {criteria.min_c5_uvt_recommendations}$ (de la {names})"


def filter_csv_format_pub(pub: Publication) -> str:
    parts: list[str] = []

    # authors
    authors = ", ".join(_format_author(au) for au in pub.authors)
    parts.append(authors)

    # title
    parts.append(pub.title)

    # journal
    parts.append(f"{pub.journal}")

    # volume + year
    if pub.volume:
        parts.append(f"vol. {pub.volume} ({pub.year})")
    else:
        parts.append(f"{pub.year}")

    if pages := str(pub.pages):
        parts.append(f"pp. {pages}".replace("--", "-"))

    # doi
    if pub.doi:
        parts.append(f"DOI: {pub.doi}")

    return ", ".join(parts)


def filter_latex_is_recent(pub: Publication) -> str:
    from datetime import datetime

    seven_years_ago = datetime.now().year - RECENT_YEAR_CUTOFF
    return r"\textbf{X}" if pub.year >= seven_years_ago else ""


def filter_get_score(pub: Publication, name: str) -> float:
    try:
        score = JournalScore[name]
    except KeyError:
        return -1.0

    try:
        return pub.journal.scores[score]
    except KeyError:
        return 0


def filter_get_average_score(pub: Publication, name: str) -> float:
    return filter_get_score(pub, name) / len(pub.authors)


# }}}

# {{{ criteria


MIN_AIS_SCORE = 0
"""The minimum score allowed for publications by the Mathematics Department."""

PAST_YEAR_CUTOFF = 5
"""The span over which the AIS should be considered. The presented score is
a maximum over this period.
"""

RECENT_YEAR_CUTOFF = 7
"""The span over which the publication is considered as *RECENT*."""


@dataclass(frozen=True)
class Criteria:
    position: Position
    """Position this criterion applies to."""

    min_ais: float
    """Minimal total score `S` based on the AIS required for the position."""
    min_recent_ais: float
    """Minimal recent score `S_recent` based on the AIS required for the position
    (see [RECENT_YEAR_CUTOFF][]).
    """
    min_citations: int
    """Minimum number of citations `C` for all eligible papers."""

    min_c1_uvt_books: int
    """Minimum number of speciality books in the position's domain. Only
    publishers recognized by CNCSIS are allowed.
    """
    min_c2_uvt_courses: int
    """Minimum number of published lecture notes published in the position's
    domain. Only publishers recognized by CNCSIS are allowed."""
    min_c3_uvt_projects: int
    """Minimum number of participations in research grants."""
    min_c3_uvt_director_projects: int
    """Minimum number of participations in research grants as director."""
    min_c4_uvt_publications: int
    """Minimum number of publications."""
    min_c5_uvt_recommendations: int
    """Minimum number of recommendation letters for the position."""
    c5_uvt_recommender_positions: tuple[Position, ...]
    """Positions whose recommendation letters are accepted for C5_UVT."""

    @property
    def position_name(self) -> str:
        return POSITION_NAME[self.position]


MIN_CRITERIA_FOR_POSITION = {
    # academic
    Position.Professor: Criteria(
        position=Position.Professor,
        min_ais=5.0,
        min_recent_ais=2.5,
        min_citations=12,
        min_c1_uvt_books=2,
        min_c2_uvt_courses=1,
        min_c3_uvt_projects=2,
        min_c3_uvt_director_projects=2,
        min_c4_uvt_publications=0,
        min_c5_uvt_recommendations=2,
        c5_uvt_recommender_positions=(Position.Professor,),
    ),
    Position.AssociateProfessor: Criteria(
        position=Position.AssociateProfessor,
        min_ais=2.5,
        min_recent_ais=1.5,
        min_citations=6,
        min_c1_uvt_books=1,
        min_c2_uvt_courses=1,
        min_c3_uvt_projects=2,
        min_c3_uvt_director_projects=1,
        min_c4_uvt_publications=0,
        min_c5_uvt_recommendations=2,
        c5_uvt_recommender_positions=(Position.Professor, Position.AssociateProfessor),
    ),
    Position.AssistantProfessor: Criteria(
        position=Position.AssistantProfessor,
        min_ais=1.0,
        min_recent_ais=0.0,
        min_citations=0,
        min_c1_uvt_books=0,
        min_c2_uvt_courses=0,
        min_c3_uvt_projects=0,
        min_c3_uvt_director_projects=0,
        min_c4_uvt_publications=5,
        min_c5_uvt_recommendations=2,
        c5_uvt_recommender_positions=(Position.Professor, Position.AssociateProfessor),
    ),
    Position.Assistant: Criteria(
        position=Position.Assistant,
        min_ais=0.0,
        min_recent_ais=0.0,
        min_citations=0,
        min_c1_uvt_books=0,
        min_c2_uvt_courses=0,
        min_c3_uvt_projects=0,
        min_c3_uvt_director_projects=0,
        min_c4_uvt_publications=3,
        min_c5_uvt_recommendations=2,
        c5_uvt_recommender_positions=(Position.Professor, Position.AssociateProfessor),
    ),
    # research
    Position.SeniorResearcher: Criteria(
        position=Position.SeniorResearcher,
        min_ais=5.0,
        min_recent_ais=2.5,
        min_citations=12,
        min_c1_uvt_books=2,
        min_c2_uvt_courses=1,
        min_c3_uvt_projects=2,
        min_c3_uvt_director_projects=2,
        min_c4_uvt_publications=0,
        min_c5_uvt_recommendations=2,
        c5_uvt_recommender_positions=(Position.Professor,),
    ),
    Position.Researcher: Criteria(
        position=Position.Researcher,
        min_ais=2.5,
        min_recent_ais=1.5,
        min_citations=6,
        min_c1_uvt_books=1,
        min_c2_uvt_courses=1,
        min_c3_uvt_projects=2,
        min_c3_uvt_director_projects=1,
        min_c4_uvt_publications=0,
        min_c5_uvt_recommendations=2,
        c5_uvt_recommender_positions=(Position.Professor, Position.AssociateProfessor),
    ),
    Position.JuniorResearcher: Criteria(
        position=Position.JuniorResearcher,
        min_ais=1.0,
        min_recent_ais=0.0,
        min_citations=0,
        min_c1_uvt_books=0,
        min_c2_uvt_courses=0,
        min_c3_uvt_projects=0,
        min_c3_uvt_director_projects=0,
        min_c4_uvt_publications=5,
        min_c5_uvt_recommendations=2,
        c5_uvt_recommender_positions=(Position.Professor, Position.AssociateProfessor),
    ),
}
"""A mapping of positions to their minimum criteria."""

# }}}


# {{{ ScoreSummary

AVERAGED_AIS_POSITIONS = {
    Position.Professor,
    Position.AssociateProfessor,
    Position.Assistant,
    Position.SeniorResearcher,
    Position.Researcher,
}
"""A set of positions whose total and recent scores are averaged per number of
authors of each publication.
"""


@dataclass(frozen=True)
class ScoreSummary:
    target: Position
    ais: float
    recent_ais: float
    total_citations: int

    books: Sequence[Publication]
    courses: Sequence[Publication]
    grants: Sequence[Grant]
    publications: Sequence[Publication]
    recommendations: Sequence[Recommendation]

    @property
    def c1_uvt_books(self) -> int:
        return len(self.books)

    @property
    def c2_uvt_courses(self) -> int:
        return len(self.courses)

    @property
    def c3_uvt_grants(self) -> int:
        return len(self.grants)

    @property
    def c3_uvt_director_grants(self) -> int:
        return sum(1 for grant in self.grants if grant.role == GrantRole.Director)

    @property
    def c4_uvt_publications(self) -> int:
        return len(self.publications)

    @property
    def c5_uvt_recommendations(self) -> int:
        criteria = MIN_CRITERIA_FOR_POSITION[self.target]
        return sum(
            1
            for rec in self.recommendations
            if rec.position in criteria.c5_uvt_recommender_positions
        )


def sortedpubs(pubs: Sequence[Publication]) -> tuple[Publication, ...]:
    return tuple(
        sorted(
            pubs,
            key=lambda p: (p.year, p.journal.scores.get(JournalScore.AIS, 0)),
            reverse=True,
        )
    )


def make_score_summary(candidate: Candidate) -> ScoreSummary:
    from datetime import datetime

    # TODO: will need to implement this

    assert not candidate.books
    assert not candidate.courses

    recent_year_cutoff = datetime.now().year - RECENT_YEAR_CUTOFF

    total_ais = 0.0
    recent_total_ais = 0.0
    total_citations = 0

    books = []
    courses = []
    publications = []
    for pub in candidate.publications:
        if pub.dtype == DocumentType.Book:
            books.append(pub)
        elif pub.dtype == DocumentType.Report:
            courses.append(pub)
        else:
            ais = pub.journal.scores.get(JournalScore.AIS)
            if ais is None:
                log.warning("Journal does not have a AIS score: '%s'.", pub.journal)
                ais = 0

            if ais < MIN_AIS_SCORE:
                log.warning(
                    "Journal AIS '%.3f' < %.3f: '%s'.", ais, MIN_AIS_SCORE, pub.journal
                )
                ais = 0

            if candidate.target in AVERAGED_AIS_POSITIONS:
                ais /= len(pub.authors)

            total_ais += ais
            if pub.year >= recent_year_cutoff:
                recent_total_ais += ais

            cited_by = []
            if ais != 0:
                for cite in pub.cited_by:
                    ais = cite.journal.scores.get(JournalScore.AIS)
                    if ais is None or ais < MIN_AIS_SCORE:
                        continue

                    if any(au.last_name == candidate.last_name for au in cite.authors):
                        log.warning(
                            "Self-citation for publication '%s': '%s'.",
                            pub.doi,
                            cite.title,
                        )
                        continue

                    total_citations += 1
                    cited_by.append(cite)

            publications.append(
                replace(
                    pub,
                    cited_by=sortedpubs(cited_by),
                    cited_by_count=len(cited_by),
                )
            )

    return ScoreSummary(
        target=candidate.target,
        ais=total_ais,
        recent_ais=recent_total_ais,
        total_citations=total_citations,
        books=tuple(books),
        courses=tuple(courses),
        publications=sortedpubs(publications),
        grants=tuple(sorted(candidate.grants, key=lambda g: g.period[1], reverse=True)),
        recommendations=candidate.recommendations,
    )


# }}}


# {{{ export_publications_csv

PUBLICATION_FIELD_NAMES = (
    "Nr. Crt.",
    "Articol - referință bibliografică",
    "Publicat în ultimii 7 ani",
    "AIS revistă",
    "Nr. autori",
    "Scor",
)

CITATION_FIELD_NAMES = (
    "Nr. Crt.",
    "Articol citat",
    "Revista și articolul în care a fost citat",
    "AIS revistă",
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

    seven_years_ago = datetime.now().year - RECENT_YEAR_CUTOFF
    summary = make_score_summary(candidate)

    with open(filename, "w", encoding=encoding) as f:
        writer = csv.DictWriter(
            f,
            PUBLICATION_FIELD_NAMES,
            dialect=dialect,
            quoting=csv.QUOTE_ALL,
        )
        writer.writeheader()

        for i, pub in enumerate(summary.publications):
            ais = pub.journal.scores[JournalScore.AIS]
            if candidate.target in AVERAGED_AIS_POSITIONS:
                ais_per_author = ais / len(pub.authors)
            else:
                ais_per_author = ais

            writer.writerow(
                dict(
                    zip(
                        PUBLICATION_FIELD_NAMES,
                        [
                            str(i + 1),
                            filter_csv_format_pub(pub),
                            "X" if pub.year >= seven_years_ago else "",
                            f"{ais:.3f}",
                            str(len(pub.authors)),
                            f"{ais_per_author:.3f}",
                        ],
                        strict=True,
                    )
                )
            )

        writer.writerow({
            PUBLICATION_FIELD_NAMES[1]: "Total",
            PUBLICATION_FIELD_NAMES[3]: f"S = {summary.ais:.3f}",
            PUBLICATION_FIELD_NAMES[5]: f"S_recent = {summary.recent_ais:.3f}",
        })

    filename = filename.with_stem(f"{filename.stem}.cites")
    with open(filename, "w", encoding=encoding) as f:
        writer = csv.DictWriter(
            f,
            CITATION_FIELD_NAMES,
            dialect=dialect,
            quoting=csv.QUOTE_ALL,
        )
        writer.writeheader()

        i = 0
        for pub in summary.publications:
            for j, cited_by in enumerate(pub.cited_by):
                ais = cited_by.journal.scores[JournalScore.AIS]

                i += 1
                writer.writerow(
                    dict(
                        zip(
                            CITATION_FIELD_NAMES,
                            [
                                str(i),
                                filter_csv_format_pub(pub) if j == 0 else "",
                                filter_csv_format_pub(cited_by),
                                f"{ais:.3f}",
                            ],
                            strict=True,
                        )
                    )
                )

        writer.writerow({
            CITATION_FIELD_NAMES[1]: "Total",
            CITATION_FIELD_NAMES[3]: f"C = {summary.total_citations}",
        })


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
        "format_pub": lambda pub: filter_latex_format_pub(pub, candidate.last_name),
        "format_book": lambda pub: filter_latex_format_book(pub, candidate.last_name),
        "format_grant": filter_latex_format_grant,
        "format_c3_uvt_standard": filter_latex_format_c3_uvt_standard,
        "format_c5_uvt_standard": filter_latex_format_c5_uvt_standard,
        "is_recent": filter_latex_is_recent,
        "get_score": filter_get_score,
        "get_average_score": filter_get_average_score
        if candidate.target in AVERAGED_AIS_POSITIONS
        else filter_get_score,
    })

    # }}}

    # {{{ render the template

    from importlib.resources import files

    criteria = MIN_CRITERIA_FOR_POSITION[candidate.target]
    summary = make_score_summary(candidate)

    template_file = files("uvt_scholarly.resources").joinpath("math.tpl.tex")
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
