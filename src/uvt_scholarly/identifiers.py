# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import unicodedata
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx2

from uvt_scholarly.logging import make_logger

log = make_logger(__name__)


def isdigit(text: str) -> bool:
    return text.isascii() and text.isdecimal()


# {{{ arXiv

ARXIV_SHORT_MONTH = {
    1: "Jan",
    2: "Feb",
    3: "Mar",
    4: "Apr",
    5: "May",
    6: "Jun",
    7: "Jul",
    8: "Aug",
    9: "Sep",
    10: "Oct",
    11: "Nov",
    12: "Dec",
}

ARXIV_BASE_URL = "https://arxiv.org/abs"
"""Base URL for arXiv documents."""

ARXIV_PDF_URL = "https://arxiv.org/pdf"
"""Base URL for arXiv PDF files."""

ARXIV_PREFIX = "arXiv"


@dataclass(frozen=True)
class arXiv(ABC):  # ruff:ignore[non-camel-case-class-name]
    """An [arXiv](https://arxiv.org) identifier."""

    year: int
    """Year of the arXiv submission."""
    month: int
    """Month of the arXiv submission."""
    number: str
    """The identifier of the submission in the month. This is usually a padded
    digit string, depending on the variant of the arXiv identifier.
    """

    version: int | None
    """A version for the submission. If *None*, the latest version is assumed."""
    archive: str | None
    """The archive the submission belongs to."""
    subjectclass: str | None
    """The subject class the submission belongs to."""

    @abstractmethod
    def latest(self) -> str:
        """A string representing the latest version of the arXiv identifier."""

    @abstractmethod
    def stamp(self) -> str:
        """A string matching the stamp added to the left-hand side of arXiv papers."""

    @property
    @abstractmethod
    def is_valid(self) -> bool:
        """*True* if the arXiv is valid."""

    def display(self) -> str:
        """A (versioned) display string for an arXiv identifier."""
        # https://info.arxiv.org/help/arxiv_identifier_for_services.html
        return f"{ARXIV_PREFIX}:{self}"

    def __str__(self) -> str:
        version = f"v{self.version}" if self.version is not None else ""
        return f"{self.latest()}{version}"

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    @property
    def url(self) -> str:
        """A URL for the abstract page corresponding to this arXiv identifier."""
        return f"{ARXIV_BASE_URL}/{self}"

    @property
    def pdf_url(self) -> str:
        """A URL for the PDF page corresponding to this arXiv identifier."""
        return f"{ARXIV_PDF_URL}/{self}"

    @staticmethod
    def from_string(arxivid: str) -> arXiv:
        """Convert some text into an [arXiv][] instance.

        This function supports both old-style and new style arXiv identifiers.
        For more information see the [official decumentation](https://info.arxiv.org/help/arxiv_identifier.html).
        """
        arxivid = arxivid.strip()
        if arxivid.lower().startswith(f"{ARXIV_PREFIX}:".lower()):
            arxivid = arxivid[len(ARXIV_PREFIX) + 1 :]

        if "/" in arxivid:
            # NOTE: this is the pre-2007 legacy format:
            #   ARCHIVE[.SUBJECTCLASS]/YYMMNN[vN]
            archive, suffix = arxivid.split("/")
            if "." in archive:
                archive, subjectclass = archive.split(".", maxsplit=1)
            else:
                subjectclass = None
            archive = archive.lower()

            if "v" in suffix:
                suffix, version = suffix.split("v", maxsplit=1)
                if not isdigit(version):
                    raise ValueError(
                        f"arXiv identifier has a dangling version: {arxivid!r}"
                    )
            else:
                version = None

            if not (
                len(suffix) == 7
                and isdigit(suffix)
                and (version is None or isdigit(version))
            ):
                raise ValueError(f"arXiv has a form archive.SC/NNNNNNNvN: {arxivid!r}")

            # NOTE: the years span 1991-2007
            year = int(suffix[:2])
            year = (2000 + year) if year <= 7 else (1900 + year)

            return LegacyArXiv(
                year=year,
                month=int(suffix[2:4]),
                number=suffix[4:],
                version=int(version) if version else None,
                archive=archive,
                subjectclass=subjectclass,
            )
        else:
            # NOTE: this is the post-2007 modern format:
            #   YYMM.NNNN[N][vN]
            if "." not in arxivid:
                raise ValueError(f"arXiv has a form of 'NNNN.NNNN[N[vN]]': {arxivid!r}")

            prefix, suffix = arxivid.split(".", maxsplit=1)
            if not (len(prefix) == 4 and isdigit(prefix)):
                raise ValueError(f"arXiv prefix must be numeric: {arxivid!r}")

            # TODO: also allow `arXiv [archive.class] <DATE>`. Not clear if this
            # is used anywhere in our imported sources, so we'll see.
            if "v" in suffix:
                suffix, version = suffix.split("v", maxsplit=1)
                if not isdigit(version):
                    raise ValueError(
                        f"arXiv identifier has a dangling version: {arxivid!r}"
                    )
            else:
                version = None

            if not (isdigit(suffix) and (version is None or isdigit(version))):
                raise ValueError(f"arXiv suffix must be numeric: {arxivid!r}")

            # NOTE: because this started in 2007, the years span 2007-2106
            year = int(prefix[:2])
            year = (2000 + year) if year >= 7 else (2100 + year)

            return ModernArXiv(
                year=year,
                month=int(prefix[2:]),
                number=suffix,
                version=int(version) if version else None,
                archive=None,
                subjectclass=None,
            )


@dataclass(frozen=True)
class ModernArXiv(arXiv):
    """A modern arXiv identifier of the form `YYMM.NNNN[N][vN]`."""

    def latest(self) -> str:
        return f"{self.year % 100:02d}{self.month:02d}.{self.number}"

    def stamp(self) -> str:
        # https://info.arxiv.org/help/arxiv_identifier_for_services.html
        archive = self.archive if self.archive is not None else ""
        if archive and self.subjectclass:
            archive = f"{archive}.{self.subjectclass}"

        if archive:
            archive = f" [{archive}] 1 {ARXIV_SHORT_MONTH[self.month]} {self.year}"

        return f"arXiv:{self}{archive}"

    @property
    def is_valid(self) -> bool:
        # NOTE: see https://info.arxiv.org/help/arxiv_identifier.html
        if not (2007 <= self.year <= 2106):
            return False

        # NOTE: first valid identifiers started in April 2007
        if self.year == 2007 and self.month < 4:
            return False

        if not 1 <= self.month <= 12:
            return False

        if self.version is not None and self.version <= 0:
            return False

        if not isdigit(self.number):
            return False

        # NOTE: in 2015, the number part was padded to 5 digits
        if (self.year < 2015 and len(self.number) != 4) or (
            self.year >= 2015 and len(self.number) != 5
        ):
            return False

        # NOTE: sequence numbers start at 0001 (or 00001 from 2015 onwards),
        if int(self.number) == 0:  # ruff: ignore[needless-bool]
            return False

        return True


@dataclass(frozen=True)
class LegacyArXiv(arXiv):
    """A legacy arXiv identifier of the form `ARCHIVE.[SUBJECTCLASS]/YYMMNNN`."""

    def latest(self) -> str:
        archive = self.archive
        if self.subjectclass:
            archive = f"{archive}.{self.subjectclass}"

        return f"{archive}/{self.year % 100:02d}{self.month:02d}{self.number}"

    def stamp(self) -> str:
        return f"arXiv:{self} 1 {ARXIV_SHORT_MONTH[self.month]} {self.year}"

    @property
    def is_valid(self) -> bool:
        # NOTE: see https://info.arxiv.org/help/arxiv_identifier.html
        if self.archive is None:
            return False

        # NOTE: all categories are letters with a dash
        if not self.archive.replace("-", "").isalpha():
            return False

        # NOTE: all subject classes are letters
        if (
            self.subjectclass is not None
            and not self.subjectclass.replace("-", "").isalpha()
        ):
            return False

        if not 1991 <= self.year <= 2007:
            return False

        # NOTE: the scheme starts with 9107 (July 1991)
        if self.year == 1991 and self.month < 7:
            return False

        # NOTE: first valid identifiers ended in March 2007
        if self.year == 2007 and self.month > 3:
            return False

        if not 1 <= self.month <= 12:
            return False

        if self.version is not None and self.version <= 0:
            return False

        if len(self.number) != 3 or not isdigit(self.number):
            return False

        # NOTE: sequence numbers start at 001
        if int(self.number) == 0:  # ruff:ignore[needless-bool]
            return False

        return True


# }}}


# {{{ DOI

DOI_RESOLVER: str = "https://doi.org"
"""Default resolver for the [DOI][] class."""


def _lowercase_ascii(text: str) -> str:
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in text)


@dataclass(frozen=True, slots=True)
class DOI:
    """A parsed [Digital Object Identifier](https://en.wikipedia.org/wiki/Digital_object_identifier).

    The DOI has a standard form `NN.RRRR/suffix`, where the first part is the
    [namespace][], the second part is the [registrant][] and the last part is
    the [item][] suffix.

    !!! info

        When comparing two DOIs for equality, the suffix partially compares in
        a case-insensitive way. In particular, all ASCII letters from the
        suffix are considered to be case-insensitive, but other Unicode letters
        are compared in a case-sensitive fashion.
    """

    namespace: str
    """The namespace for the identifier. This is usually `10` for scientific
    publications."""
    registrant: str
    """The registrant for this identifier. There is no official list of all
    registrants, but some information can be obtained, e.g., from Crossref by
    querying `https://api.crossref.org/prefixes/10.1038`.
    """
    item: str
    """The unique identifier for this item."""

    def __str__(self) -> str:
        return f"{self.namespace}.{self.registrant}/{self.item}"

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    def display(self) -> str:
        """A display string for the DOI (recommended by the DOI Foundation)."""
        return f"doi:{self}"

    @property
    def url(self) -> str:
        """A URL for the DOI using a supported resolver."""
        from urllib.parse import quote

        # NOTE: forward slashes are allowed in the suffix and Crossref recommends
        # leaving them as is, so we only encode the remaining reserved characters.
        suffix = quote(self.item, safe="/")
        return f"{DOI_RESOLVER}/{self.namespace}.{self.registrant}/{suffix}"

    def __hash__(self) -> int:
        return hash((self.namespace, self.registrant, _lowercase_ascii(self.item)))

    def __eq__(self, other: object) -> bool:
        if type(other) is not type(self):
            return False

        if self is other:
            return True

        # NOTE: according to the DOI Handook, Section 3.4.4, two DOIs are considered
        # equivalent is the codepoints are the same, except ASCII letters, which
        # are case-insensitive.
        return (
            self.namespace == other.namespace
            and self.registrant == other.registrant
            and _lowercase_ascii(self.item) == _lowercase_ascii(other.item)
        )

    @staticmethod
    def from_string(doi: str) -> DOI:
        """Convert some text into a [DOI][] instance.

        Some basic structural checks are performed on the input string to ensure
        that it can represents a `DOI` (e.g. length of parts).
        """

        # TODO: maybe also support doi.org URLs

        doi = doi.strip()
        if doi.startswith("doi:") or doi.startswith("DOI:"):
            doi = doi[4:]

        if "/" not in doi:
            raise ValueError(f"DOI has a form 'prefix/suffix': {doi!r}")

        prefix, suffix = doi.split("/", maxsplit=1)
        if "." not in prefix:
            raise ValueError(f"DOI prefix must have a form '10.NNNN[N]': {doi!r}")

        namespace, registrant = prefix.split(".", maxsplit=1)
        if not (
            namespace == "10" and 4 <= len(registrant) <= 9 and isdigit(registrant)
        ):
            raise ValueError(f"DOI prefix must have a form '10.NNNN[N]': {doi!r}")

        # NOTE: according to the DOI Handbook, ASCII letters are case-insensitive
        # in a DOI, so we just lowercase them to begin with.
        return DOI(namespace, registrant, _lowercase_ascii(suffix))

    @property
    def is_valid(self) -> bool:
        """*True* if the DOI is valid.

        Note that this just checks the general format of the DOI, e.g. size,
        allowed characters, etc. The only official way to verify if a DOI is valid
        is to resolve it. This can be done using [resolve][], which effectively
        checks if [url][] is redirects successfully.
        """

        if self.namespace != "10":
            return False

        if not (4 <= len(self.registrant) <= 9 and isdigit(self.registrant)):
            return False

        if not self.item:
            return False

        for ch in self.item:
            # NOTE: the DOI syntax allows spaces, but Crossref only allows
            # [A-Za-z0-9-._;()/] in newly registered suffixes and no scholarly
            # registration agency issues identifiers containing spaces.
            if ch.isspace():
                return False

            # NOTE: DOI names are made of Unicode graphic characters, which
            # excludes all control code points, not just the ASCII ones.
            if unicodedata.category(ch) == "Cc":
                return False

        # NOTE: this just validates the form of the DOI. To truly know if a DOI
        # is valid, we have to resolve it through doi.org or something.
        return True

    def resolve(self, client: httpx2.Client | None = None) -> bool:
        """
        Parameters:
            client: A client used for the HTTP request. This function
                automatically creates a client if none is provided. However, if
                checking many DOIs at once, it is recommended to create a client,
                so that requests can be handled more efficiently.

        Returns:
            *True* if the current DOI redirects correctly.
        """
        # TODO: we should cache this result and just return it on the next call

        if not self.is_valid:
            return False

        try:
            if client:
                if not client.follow_redirects:
                    raise ValueError(
                        "'resolve' requires a client with follow_redirects=True"
                    )

                response = client.head(self.url)
            else:
                with httpx2.Client(follow_redirects=True, timeout=5.0) as c:
                    response = c.head(self.url)

            return response.status_code == 200
        except httpx2.HTTPError:
            return False


# }}}


# {{{ ISBN


def _isbn10_check_digit(isbn: str) -> str:
    assert len(isbn) == 9

    # https://en.wikipedia.org/wiki/ISBN#ISBN-10_check_digits
    checksum = sum(int(isbn[i]) * (10 - i) for i in range(9))
    checksum = (11 - (checksum % 11)) % 11

    return "X" if checksum == 10 else str(checksum)


def _isbn13_check_digit(isbn: str) -> str:
    assert len(isbn) == 12

    # https://en.wikipedia.org/wiki/ISBN#ISBN-13_check_digit_calculation
    checksum = sum(int(isbn[i]) * (1 if i % 2 == 0 else 3) for i in range(12))
    checksum = (10 - (checksum % 10)) % 10
    assert 0 <= checksum < 10

    return str(checksum)


@dataclass(frozen=True)
class ISBN10:
    """An ISBN-10 identifier."""

    parts: tuple[str, str, str, str]
    """The parts of the identifier, according to the standard. These are mostly
    internal and should not be used.

    They are: the registration group identifier, the registrant identifier (e.g.
    publisher), the publication identifier (e.g. title) and the check digit. These
    are currently not parsed correctly and should not be relied upon.
    """

    def __str__(self) -> str:
        return "".join(self.parts)

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    @staticmethod
    def from_string(isbn10: str) -> ISBN10:
        """Convert some text into an [ISBN10][] instance."""

        isbn10 = "".join(isbn10.split()).replace("-", "").upper()
        if len(isbn10) != 10:
            raise ValueError(f"ISBN10 expected to have 10 characters: {isbn10!r}")

        # TODO: it would be cool to be able to separate these, but it seems like
        # the only way to reliably do it is through the ISBN registry (?).
        return ISBN10(("", "", "", isbn10))

    @property
    def is_valid(self) -> bool:
        """True if the ISBN-10 is valid."""

        isbn = str(self)
        if len(isbn) != 10:
            return False

        isbn, check = isbn[:-1], isbn[-1]
        if not isdigit(isbn):
            return False

        if not (isdigit(check) or check == "X"):
            return False

        checksum = _isbn10_check_digit(isbn)
        if checksum != check:  # ruff:ignore[needless-bool]
            return False

        return True

    def to_isbn13(self) -> ISBN13:
        """Convert an ISBN-10 into an ISBN-13."""

        isbn13 = f"978{str(self)[:-1]}"
        checksum = _isbn13_check_digit(isbn13)

        return ISBN13.from_string(f"{isbn13}{checksum}")


@dataclass(frozen=True)
class ISBN13:
    parts: tuple[str, str, str, str, str]
    """The parts of the identifier, according to the standard. These are mostly
    internal and should not be used.
    """

    def __str__(self) -> str:
        return "".join(self.parts)

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    @staticmethod
    def from_string(isbn13: str) -> ISBN13:
        """Convert some text into an [ISBN13][] instance.

        Note that this function also supports ISBN-10 inputs, which are converted
        to ISBN-13 using [ISBN10.to_isbn13][].
        """

        isbn13 = "".join(isbn13.split()).replace("-", "").upper()
        if len(isbn13) == 10:
            isbn10 = ISBN10.from_string(isbn13)
            if not isbn10.is_valid:
                raise ValueError(
                    f"ISBN13 cannot be obtained from invalid ISBN10: {isbn10}"
                )

            return isbn10.to_isbn13()

        if len(isbn13) != 13:
            raise ValueError(f"ISBN13 expected to have 13 characters: {isbn13!r}")

        if not isdigit(isbn13):
            raise ValueError(f"ISBN13 expected to have only numbers: {isbn13!r}")

        # TODO: it would be cool to be able to separate these, but it seems like
        # the only way to reliably do it is through the ISBN registry (?).
        return ISBN13((isbn13[:3], "", "", "", isbn13[3:]))

    @property
    def is_valid(self) -> bool:
        """True if the ISBN-13 is valid."""
        isbn = str(self)
        if len(isbn) != 13:
            return False

        if isbn[:3] not in {"978", "979"}:
            return False

        isbn, check = isbn[:-1], isbn[-1]
        if not isdigit(isbn):
            return False

        if not isdigit(check):
            return False

        checksum = _isbn13_check_digit(isbn)
        if checksum != check:  # ruff:ignore[needless-bool]
            return False

        return True

    def to_isbn10(self) -> ISBN10:
        """Convert an ISBN-13 into an ISBN-10.

        Note that not all ISBN-13 identifiers can be converted to ISBN-10. Only
        those with the special prefix `978` are allowed.
        """

        isbn = str(self)
        if not isbn.startswith("978"):
            raise ValueError(f"cannot convert ISBN13 to ISBN10: {self}")

        checksum = _isbn10_check_digit(isbn[3:-1])
        return ISBN10.from_string(f"{isbn[3:-1]}{checksum}")


# }}}


# {{{ ISSN


@dataclass(frozen=True, slots=True)
class ISSN:
    """A parsed [International Standard Serial Number](https://en.wikipedia.org/wiki/ISSN)."""

    parts: tuple[str, str]
    """The two parts of the ISSN, which generally has the form `NNNN-NNNC`."""

    def __str__(self) -> str:
        return f"{self.parts[0]}-{self.parts[1]}"

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    @staticmethod
    def from_string(issn: str) -> ISSN:
        """Convert some text into an [ISSN][] instance.

        Some basic structural checks are performed on the input string to ensure
        that it can represents a `ISSN` (e.g. length of parts).
        """

        issn = issn.strip().upper()
        if "-" not in issn:
            raise ValueError(f"ISSN missing dash (expected NNNN-NNNC): {issn!r}")

        if len(issn) != 9:
            raise ValueError(f"invalid ISSN length (expected NNNN-NNNC): {issn!r}")

        part0, part1 = issn.split("-", maxsplit=1)
        if len(part0) != 4 or len(part1) != 4:
            raise ValueError(f"invalid ISSN part size (expected NNNN-NNNC): {issn!r}")

        # NOTE: we let the user check if this is a valid ISSN otherwise, since
        # they might want to just construct some for fun and games
        return ISSN((part0, part1))

    @property
    def is_valid(self) -> bool:
        """*True* if the ISSN is valid."""

        issn = f"{self.parts[0]}{self.parts[1]}"
        if len(issn) != 8:
            return False

        # NOTE: verify the "check" digit in the ISSN:
        #   https://en.wikipedia.org/wiki/ISSN#Code_format

        total = 0
        for i in range(7):
            if not isdigit(issn[i]):
                return False

            total += int(issn[i]) * (8 - i)

        check = 11 - (total % 11)
        if check == 11:
            expected = "0"
        elif check == 10:
            expected = "X"
        else:
            expected = str(check)

        return issn[-1] == expected


# }}}


# {{{ ORCiD

ORCID_ISNI_RANGES = (
    (15_000_000, 35_000_000),
    (900_000_000_000, 900_100_000_000),
)
"""Ranges of ISNI numbers from which ORCIDs are assigned.

See the [official documentation][1] for details. Only the ORCID Registry can
assign ORCIDs and it only does so from these blocks, so ISNIs outside of
them are not valid ORCIDs, even if they have a valid checksum.

[1]: https://support.orcid.org/hc/en-us/articles/360006897674
"""

ORCID_URL_PREFIXES = ("http://orcid.org/", "https://orcid.org/")
"""URL prefixes that can be stripped from an ORCID iD."""


@dataclass(frozen=True, slots=True)
class ORCiD:
    """A parsed [ORCiD](https://en.wikipedia.org/wiki/ORCID)."""

    parts: tuple[str, str, str, str]
    """The four parts of the ORCiD, which generally has the form
    `NNNN-NNNN-NNNN-NNNN`.
    """

    def __str__(self) -> str:
        return "-".join(self.parts)

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    @staticmethod
    def from_string(orcid: str) -> ORCiD:
        """Convert some text into an [ORCiD][] instance.

        Some basic structural checks are performed on the input string to ensure
        that it can represents a `ORCiD` (e.g. length of parts).
        """

        orcid = orcid.strip()
        for prefix in ORCID_URL_PREFIXES:
            if orcid.lower().startswith(prefix):
                orcid = orcid[len(prefix) :]
                break

        if "-" not in orcid:
            raise ValueError(
                f"no dash in ORCiD (format NNNN-NNNN-NNNN-NNNN): {orcid!r}"
            )

        parts = [part.strip().upper() for part in orcid.split("-")]
        if len(parts) != 4:
            raise ValueError(
                f"incorrect parts in ORCiD (format NNNN-NNNN-NNNN-NNNN): {orcid!r}"
            )

        if any(len(part) != 4 for part in parts):
            raise ValueError(
                f"incorrect part sizes in ORCiD (format NNNN-NNNN-NNNN-NNNN): {orcid!r}"
            )

        return ORCiD((parts[0], parts[1], parts[2], parts[3]))

    @property
    def is_valid(self) -> bool:
        """*True* if the [ORCiD][] is valid."""

        if any(len(part) != 4 for part in self.parts):
            return False

        if not (
            isdigit(self.parts[0])
            and isdigit(self.parts[1])
            and isdigit(self.parts[2])
            and isdigit(self.parts[3][:-1])
        ):
            return False

        check = self.parts[3][-1].upper()
        if not (isdigit(check) or check == "X"):
            return False

        total = 0
        digits = "".join(self.parts)
        for ch in digits[:-1]:
            total = 2 * (total + int(ch))

        remainder = total % 11
        result = (12 - remainder) % 11
        expected = "X" if result == 10 else str(result)

        if check != expected:
            return False

        # NOTE: ORCIDs are a subset of ISNIs, so we also need to check that the
        # identifier is in one of the ranges reserved for the ORCID Registry.
        isni = int(digits[:-1])
        if not any(start <= isni <= end for start, end in ORCID_ISNI_RANGES):  # ruff: ignore[needless-bool]
            return False

        return True


# }}}


# {{{ ResearcherID


@dataclass(frozen=True, slots=True)
class ResearcherID:
    """A parsed [ResearcherID](https://en.wikipedia.org/wiki/ResearcherID)."""

    parts: tuple[str, str, str]
    """The three parts of the ResearcherID, which generally has the form
    `X[XX]-NNNN-NNNN`, which an ASCII letter as the first part and two 4-digit
    numeric identifiers.
    """

    def __str__(self) -> str:
        return "-".join(self.parts)

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    @staticmethod
    def from_string(rid: str) -> ResearcherID:
        """Convert some text into a [ResearcherID][] instance.

        Some basic structural checks are performed on the input string to ensure
        that it can represents a `ResearcherID` (e.g. length of parts).
        """

        if "-" not in rid:
            raise ValueError(
                f"no dash in ResearcherID (format X[XX]-NNNN-NNNN): {rid!r}"
            )

        parts = [part.strip().upper() for part in rid.upper().split("-")]
        if len(parts) != 3:
            raise ValueError(
                f"incorrect parts in ResearcherID (format X[XX]-NNNN-NNNN): {rid!r}"
            )

        if not (len(parts[0]) >= 1 and len(parts[1]) == 4 and len(parts[2]) == 4):
            raise ValueError(
                f"incorrect part size in ResearcherID (format X[XX]-NNNN-NNNN): {rid!r}"
            )

        return ResearcherID((parts[0], parts[1], parts[2]))

    @property
    def year(self) -> int:
        """The year the `ResearcherID` was registered. This is only the last 4 digits
        of the identifier.
        """
        return int(self.parts[-1])

    @property
    def is_valid(self) -> bool:
        """*True* if the [ResearcherID][] is valid.

        Note that there is no standardized format for the `ResearcherID`, so this
        validation should be taken with a grain of salt. It mainly checks that
        values found in the wild are considered valid.
        """

        if not (
            len(self.parts[0]) >= 1
            and len(self.parts[1]) == 4
            and len(self.parts[2]) == 4
        ):
            return False

        if not all("A" <= ch <= "Z" for ch in self.parts[0]):
            return False

        if not (isdigit(self.parts[1]) and isdigit(self.parts[2])):
            return False

        from datetime import datetime

        # NOTE: the last part of the ResearcherID should represent the year. Given
        # that it started in 2008, we do not expect to see earlier values there.
        year = int(self.parts[2])
        return 2008 <= year < datetime.now().year + 1


# }}}


# {{{ ScopusID


@dataclass(frozen=True, slots=True)
class ScopusID:
    """A parsed Scopus Author ID."""

    value: str
    """The Scopus identifier."""

    def __str__(self) -> str:
        return self.value

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    @staticmethod
    def from_string(sid: str) -> ScopusID:
        sid = sid.strip()
        if not isdigit(sid):
            raise ValueError(f"Scopus Author IDs are numeric: {sid}")

        return ScopusID(sid)

    @property
    def is_valid(self) -> bool:
        # NOTE: theres no format to Scopus Author IDs, so we just check that it
        # is numeric and leave it at that. The only way to check would be to
        # query the API, I guess.
        return isdigit(self.value)


# }}}


# {{{ ScopusElectronicID

SCOPUS_EID_PREFIX = "2-s2.0"


@dataclass(frozen=True, slots=True)
class ScopusElectronicID:
    """A parsed Scopus Electronic Identifier (EID) for Scopus records."""

    prefix: str
    """The Scopus EID prefix. This is fixed to :data:`SCOPUS_EID_PREFIX`."""
    identifier: str
    """The Scopus EID itself."""

    def __str__(self) -> str:
        return f"{self.prefix}-{self.identifier}"

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    @staticmethod
    def from_string(eid: str) -> ScopusElectronicID:
        eid = eid.strip().lower()
        if "-" not in eid:
            raise ValueError(f"Scopus EID invalid format: {eid!r}")

        prefix, identifier = eid.rsplit("-", maxsplit=1)
        if prefix != SCOPUS_EID_PREFIX:
            raise ValueError(
                f"Scopus EIDs must start with '{SCOPUS_EID_PREFIX}': {eid!r}"
            )

        if not isdigit(identifier):
            raise ValueError(f"Scopus EIDs must be numeric: {eid!r}")

        return ScopusElectronicID(prefix, identifier)

    @property
    def is_valid(self) -> bool:
        if self.prefix != SCOPUS_EID_PREFIX:
            return False

        if not isdigit(self.identifier):  # ruff: ignore[needless-bool]
            return False

        return True


# }}}


# {{{ GoogleScholarID


@dataclass(frozen=True, slots=True)
class GoogleScholarID:
    """A parsed Google Scholar ID."""

    value: str
    """The Google Scholar identifier."""

    def __str__(self) -> str:
        return self.value

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    @staticmethod
    def from_string(gsid: str) -> GoogleScholarID:
        # NOTE: there are no documented rules for a Google Schoar ID, so these
        # are heuristic. If they turn out to be too strict, just remove them.
        gsid = gsid.strip()
        if len(gsid) != 12:
            raise ValueError(f"Google Scholar IDs has length 12: {gsid!r}")

        if not (gsid.isascii() and gsid.replace("-", "").replace("_", "").isalnum()):
            raise ValueError(f"Google Scholar IDs are alphanumeric: {gsid!r}")

        return GoogleScholarID(gsid)

    @property
    def is_valid(self) -> bool:
        gsid = self.value
        if len(gsid) != 12:
            return False

        if not (gsid.isascii() and gsid.replace("-", "").replace("_", "").isalnum()):  # ruff: ignore[needless-bool]
            return False

        return True


# }}}


# {{{ PMID

# https://wayback.archive-it.org/org-350/20240220194809/https://www.nlm.nih.gov/bsd/licensee/elements_descriptions.html


@dataclass(frozen=True, slots=True)
class PMID:
    """A parsed PubMed ID."""

    value: str
    """The PubMed unique identifier."""

    def __str__(self) -> str:
        return self.value

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    @staticmethod
    def from_string(pmid: str) -> PMID:
        pmid = pmid.strip()
        if not (1 <= len(pmid) <= 8):
            raise ValueError(f"PMID expected to have length 1-8: {pmid!r}")

        if not isdigit(pmid):
            raise ValueError(f"PMID must be numeric: {pmid!r}")

        if pmid[0] == "0":
            raise ValueError(f"PMID cannot have a leading zero: {pmid!r}")

        return PMID(pmid)

    @property
    def is_valid(self) -> bool:
        return (
            1 <= len(self.value) <= 8 and isdigit(self.value) and self.value[0] != "0"
        )


# }}}


# {{{ PMCID


@dataclass(frozen=True, slots=True)
class PMCID:
    """A parsed PubMed Central article ID."""

    value: str
    """The PubMed central article identifier."""
    version: str | None

    def __str__(self) -> str:
        version = f".{self.version}" if self.version is not None else ""
        return f"PMC{self.value}{version}"

    def __repr__(self) -> str:
        return f"{type(self).__name__}('{self}')"

    @staticmethod
    def from_string(text: str) -> PMCID:
        pmcid = text.strip()
        if pmcid.startswith("PMC"):
            pmcid = pmcid[3:]

        if "." in pmcid:
            pmcid, version = pmcid.split(".", maxsplit=1)
            if not isdigit(version):
                raise ValueError(
                    f"versioned PMCID should have integer version: {text!r}"
                )
        else:
            version = None

        if not isdigit(pmcid):
            raise ValueError(f"PMCID must be numeric: {text!r}")

        return PMCID(pmcid, version)

    @property
    def is_valid(self) -> bool:
        if self.version is not None and not isdigit(self.version):
            return False

        if not isdigit(self.value):  # ruff: ignore[needless-bool]
            return False

        return True


# }}}
