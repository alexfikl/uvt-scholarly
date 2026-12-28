# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from uvt_scholarly.logging import make_logger

if TYPE_CHECKING:
    from collections.abc import Mapping

    from uvt_scholarly.core import ConferenceRank
    from uvt_scholarly.identifiers import (
        DOI,
        ISBN13,
        ISSN,
        ORCID,
        ResearcherID,
        ScopusID,
    )
    from uvt_scholarly.scores import JournalCategory, JournalScore, Quartile

log = make_logger(__name__)

# NOTE: This stuff will mostly match the Web of Science and Scopus data models,
# since we are just importing data from there. For now, it pretends it's slightly
# independent..

# {{{ Author


@dataclass(frozen=True, slots=True)
class Author:
    first_name: str | None
    """First name of the author.

    This can contain multiple first names and initials, as necessary. It can
    also be *None*, if the author does not have a first name, e.g. an article
    written by an organization.
    """
    last_name: str
    """Last name of the author.

    This can contain additional parts as well, e.g. `von Neumann`.
    """

    researcherid: ResearcherID | None = None
    """The [ResearcherID](https://en.wikipedia.org/wiki/ResearcherID) for the author."""
    orcid: ORCID | None = None
    """The [ORCID](https://orcid.org/) for the author."""
    scopus_id: ScopusID | None = None
    """The [Scopus Identifier](https://www.elsevier.support/scopus/answer/what-is-the-scopus-author-identifier)
    for the author.
    """


# }}}


# {{{ SubjectArea


@dataclass(frozen=True, slots=True)
class SubjectArea:
    """A subject area or category.

    This is mainly used for Web of Science categories, but can be any sort of
    subject area for a journal or publisher.
    """

    name: str
    """The main name of the category, e.g. `Mathematics`."""
    field: str | None
    """A sub-category or sub-field in the main subject area, e.g. `Applied`."""

    def __str__(self) -> str:
        return f"{self.name}, {self.field}" if self.field else self.name

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"


# }}}


# {{{ Journal


@dataclass(frozen=True, slots=True)
class Journal:
    """A basic description of a journal."""

    name: str
    """The name of the journal."""

    issn: ISSN | None
    """An International Standard Serial Number (ISSN) for the journal or publishing
    house, if available.
    """
    eissn: ISSN | None
    """An electronic ISSN, if available."""
    publisher: str | None
    """The name of the publisher this journal belongs to."""

    scores: Mapping[JournalScore, tuple[float, int]] = field(default_factory=dict)
    """A mapping of known scores for this journal to a ``(value, year)`` tuple."""
    category: Mapping[JournalScore, tuple[JournalCategory, int]] = field(
        default_factory=dict
    )
    """A mapping of known scores for this journal to a ``(category, year)`` tuple."""
    quartile: Mapping[JournalScore, tuple[Quartile, int]] = field(default_factory=dict)
    """A mapping of known scores for this journal to a ``(quartile, year)`` tuple."""

    def __str__(self) -> str:
        issn = self.issn or self.eissn
        return self.name if issn is None else f"{self.name} (ISSN: {issn})"


# }}}


# {{{ Pages


@dataclass(frozen=True, slots=True)
class Pages:
    """Page range for a publication."""

    start: str
    """The starting page identifier. This is generally a numerical value, but
    more modern online-only journals can use different identifiers."""
    end: str | None
    """The ending page identifier. This can be missing for some journals."""
    count: int | None
    """A total page count. If all values are numeric, this should correspond to
    just `end - start + 1`. This is a separate attribute because some journals
    do not provide numeric page ranges.
    """

    def __str__(self) -> str:
        return f"{self.start}-{self.end}" if self.end else self.start


# }}}


# {{{ DocumentType


@enum.unique
class DocumentType(enum.Enum):
    """A enumeration of supported document types."""

    Article = enum.auto()
    """A standard journal article."""
    Book = enum.auto()
    """A standard book."""
    BookChapter = enum.auto()
    """A chapter from a book."""
    Dataset = enum.auto()
    """A published dataset."""
    Other = enum.auto()
    """An unknown or unsupported type of document."""
    ProceedingsPaper = enum.auto()
    """A published paper in conference proceedings."""
    Review = enum.auto()
    """A review paper."""
    Report = enum.auto()
    """A technical report."""


# }}}


# {{{ CitationReference


@dataclass(frozen=True, slots=True)
class CitationReference:
    """Stripped down publication metadata for cited references."""

    authors: tuple[Author, ...]
    """A list of authors for the current publication."""
    journal_name: str
    """The name of the journal the publication is in."""
    year: int
    """The year of the publication."""
    doi: DOI
    """The Digital Object Identifier (DOI) for this publication."""


# }}}


@dataclass(frozen=True, slots=True)
class Publication:
    authors: tuple[Author, ...]
    """A list of authors for the current publication."""
    title: str
    """The main title of the current publication."""
    journal: Journal
    """The journal in which it was published."""
    year: int
    """The year in which it was published."""
    volume: str
    """The volume in which it was published. This is usually a numerical value,
    but can also be written as Roman numerals or other identifiers.
    """
    issue: str
    """The issue in which it was published. This is usually a numerical value,
    but it can be some other identifier or even something like ``"Summer"`` for
    various periodicals.
    """
    pages: Pages
    """Page range in the issue."""
    doi: DOI | None
    """A Digital Object Identifier (DOI) for the publication."""
    isbn: ISBN13 | None
    """An International Standard Book Number (ISBN) for the publication."""
    dtype: DocumentType
    """A generic document type for the publication."""
    identifier: str
    """A unique identifier for the publication the repository from which it
    was obtained (e.g. a Web of Science Accession Number).
    """

    cited_by_count: int
    """A total number of citations for this publication. This value is generally
    exported from a repository and does not necessarily match [citations][].
    """
    cited_by: tuple[Publication, ...]
    """A list of publications that have cited this publication."""

    citations: dict[DOI, CitationReference]
    """A list of publications cited by this publication."""

    conference_rank: ConferenceRank | None = None
    """The CORE rank of the conference, for proceedings papers, if known."""


# }}}
