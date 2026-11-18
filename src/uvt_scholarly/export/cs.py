# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from uvt_scholarly.logging import make_logger
from uvt_scholarly.metadata import (
    POSITION_NAME,
    Candidate,
    DoctoralRole,
    EventRole,
    Position,
    Scope,
)
from uvt_scholarly.publication import (
    Author,
    Category,
    DocumentType,
    Publication,
    ScoreType,
)
from uvt_scholarly.qs import UniversityRanking
from uvt_scholarly.sense import PublisherCategory

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Sequence

log = make_logger(__name__)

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
    from pylatexenc.latexencode import UnicodeToLatexEncoder

    return UnicodeToLatexEncoder(
        unknown_char_policy="ignore",
        unknown_char_warning=False,
    ).unicode_to_latex(text)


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


# }}}


# {{{ criteria


RECENT_YEAR_CUTOFF = 5
"""The span over which the publication is considered."""


CATEGORY_POINTS = {
    Category.AA: 12,
    Category.A: 8,
    Category.B: 4,
    Category.C: 2,
    Category.D: 1,
}

CONFERENCE_CATEGORY_POINTS = CATEGORY_POINTS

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
    Category.AA: 12,
    Category.A: 8,
    Category.B: 4,
    Category.C: 2,
    Category.D: 1,
}

# iii)
COURSE_POINTS = 2

# iv)
JOURNAL_EDITOR_POINTS = {
    Category.AA: 36,
    Category.A: 24,
    Category.B: 12,
    Category.C: 6,
    Category.D: 3,
}

JOURNAL_GUEST_EDITOR_POINTS = {
    Category.AA: 9,
    Category.A: 6,
    Category.B: 3,
    Category.C: 2,
    Category.D: 1,
}

# v)
GRANT_DIRECTOR_POINTS = {
    Category.AA: 10,
    Category.A: 8,
    Category.B: 6,
    Category.C: 4,
    Category.D: 2,
}

GRANT_MEMBER_POINTS = {
    Category.AA: 5,
    Category.A: 4,
    Category.B: 3,
    Category.C: 2,
    Category.D: 1,
}

# vi)
CONFERENCE_COMMITTEE_POINTS = {
    Category.AA: 6,
    Category.A: 4,
    Category.B: 2,
    Category.C: 1,
    Category.D: 0.5,
}

# vii)
EVENT_POINTS = {EventRole.Director: 2, EventRole.OrganizingCommittee: 1}

# viii)
KEYNOTE_POINTS = {
    Category.AA: 12,
    UniversityRanking.Top20: 12,
    Category.A: 8,
    UniversityRanking.Top100: 8,
    Category.B: 4,
    UniversityRanking.Top200: 4,
    Category.C: 2,
    UniversityRanking.Top500: 2,
    Category.D: 1,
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
        {Category.A: 24, Category.B: 40, Category.D: 56},
        {Category.B: 40, Category.D: 120},
        60,
        236,
    ),
    Position.AssociateProfessor: Criteria(
        Position.AssociateProfessor,
        {Category.B: 16, Category.D: 32},
        {Category.B: 12, Category.D: 48},
        36,
        116,
    ),
    Position.AssistantProfessor: Criteria(
        Position.AssistantProfessor,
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
    Position.SeniorResearcher: Criteria(
        Position.SeniorResearcher,
        {Category.A: 24, Category.B: 40, Category.D: 56},
        {Category.B: 40, Category.D: 120},
        60,
        236,
    ),
    Position.Researcher: Criteria(
        Position.Researcher,
        {Category.B: 16, Category.D: 32},
        {Category.B: 12, Category.D: 48},
        36,
        116,
    ),
    Position.JuniorResearcher: Criteria(
        Position.JuniorResearcher,
        {Category.D: 12},
        {Category.D: 10},
        4,
        26,
    ),
}

# }}}


# {{{ ScoreSummary


@dataclass(frozen=True)
class ScoreSummary:
    publications: Sequence[Publication]
    conferences: Sequence[Publication]
    books: Sequence[Publication]
    score_b: dict[Category, float]
    score_c: dict[Category, float]
    score_d: dict[Category, float]


def sortedpubs(pubs: Sequence[Publication]) -> tuple[Publication, ...]:
    return tuple(sorted(pubs, key=lambda p: p.year, reverse=True))


def make_score_summary(candidate: Candidate) -> ScoreSummary:
    from datetime import datetime

    most_recent_year = datetime.now().year - RECENT_YEAR_CUTOFF

    publications = []
    conferences = []
    books = []

    def update_citations(pub: Publication) -> Publication:
        cited_by = []
        for cite in pub.cited_by:
            if cite.year < most_recent_year:
                continue

            cited_by.append(cite)

        return replace(
            pub,
            cited_by=sortedpubs(cited_by),
            cited_by_count=len(cited_by),
        )

    for pub in candidate.publications:
        pub = update_citations(pub)  # ruff:ignore[redefined-loop-name]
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

    return ScoreSummary(
        publications=sortedpubs(publications),
        conferences=sortedpubs(conferences),
        books=sortedpubs(books),
        score_b={},
        score_c={},
        score_d={},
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
            category = Category[pub.journal.quartile[ScoreType.AIS].name]
            pub_score = CATEGORY_POINTS[category] / max(1, nauthors - 2)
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
                category = Category[cited_by.journal.quartile[ScoreType.AIS].name]
                pub_score = CATEGORY_POINTS[category] / max(1, nauthors - 2)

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

    env = get_jinja2_environment({
        "latex_encode": filter_latex_encode,
        "format_authors": lambda pub: filter_latex_format_authors(
            pub, candidate.last_name
        ),
        "format_volume": filter_latex_format_volume,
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
