# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import math
import pathlib
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, ClassVar

from uvt_scholarly.identifiers import ISSN
from uvt_scholarly.logging import make_logger
from uvt_scholarly.scores import JournalCategory, JournalScore, Quartile
from uvt_scholarly.uefiscdi.common import (
    UEFISCDI_CACHE_DIRNAME,
    UEFISCDI_DATABASE_URL,
    UEFISCDI_DEFAULT_PASSWORD,
    CitationIndex,
    Database,
    Score,
    XLSXParser,
    is_valid_issn,
    normalize_issn,
    to_float,
    to_int,
    to_quartile,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from openpyxl.cell import ReadOnlyCell

    from uvt_scholarly.publication import SubjectArea

log = make_logger(__name__)


# {{{ parse_article_influence_score

KNOWN_YEARS_WITH_QUARTILES = frozenset({2020, 2021, 2022, 2023})
"""Years whose AIS files contain official quartiles.

Starting with the 2024 edition, the UEFISCDI AIS files no longer include a
quartile column, so it is computed from the AIS values instead.
"""

# NOTE: these seem to be the same across all the UEFISCDI databases?
AIS_INCORRECT_ISSN = {
    # eISSN: World Journal for Pediatric and Congenital Heart Surgery
    "2150-0136": "2150-136X",
    # eISSN: African Entomology (this is even wrong on their website..)
    "2254-8854": "2224-8854",
    # eISSN: Radical Philosophy
    "0030-211X": "0300-211X",
    # eISSN: Journal of Wound Care
    "2062-2916": "2052-2916",
    # eISSN: International Journal for Lesson and Learning Studies
    "2016-8261": "2046-8261",
    # eISSN: Journal of Intellectual Capital
    "758-7468": "1758-7468",
    # eISSN: Proceedings of the Institution of Mechanical Engineers Part B
    "2041-1975": "2041-2975",
    # eISSN: Sociology of Race and Ethnicity
    "2332-6505": "2332-6506",
    # eISSN: Current Topics in Medicinal Chemistry
    "1873-5294": "1873-4294",
    # ISSN: Invasive Plant Science and Management
    "1929-7291": "1939-7291",
}

# NOTE: the names should match (case sensitive) the UEFISCDI documents
# NOTE: only add cases which lack both ISSN and eISSN. It seems like most of the
# other missing ISSNs are just because ISSN == eISSN or there is only one anyway
AIS_MISSING_ISSN = {
    # https://journals.sagepub.com/home/IYA
    "Infancia y Aprendizaje": "0210-3702",
}

AIS_MISSING_EISSN = {
    # https://journals.sagepub.com/home/IYA
    "Infancia y Aprendizaje": "1578-4126",
}

# NOTE: seems to only be used in the 2021 version
AIS_EXTRA_CITATION_INDEX_NAMES = {
    "SCIENCE": "SCIE",
    "SOCIAL SCIENCES": "SSCI",
}


@dataclass(frozen=True, eq=False, slots=True)
class ArticleInfluenceScore(Score):
    """The AIS for a given journal."""

    citation_index: CitationIndex
    """The citation index this score is a part of."""
    subject: SubjectArea
    """The category the journal is part of (scores are relative to the category)."""

    quartile: Quartile
    """The quartile the journal belongs to, in its category."""
    position: int
    """The position of the journal in its quartile."""

    category: JournalCategory | None
    """A category based on the quartile used by the CS exporter."""

    def __hash__(self) -> int:
        return hash((self.issn, self.eissn, self.subject, self.citation_index))

    def __eq__(self, other: object) -> bool:
        if type(other) is not type(self):
            return False

        return (
            self.issn == other.issn
            and self.eissn == other.eissn
            and self.citation_index == other.citation_index
            and self.subject == other.subject
        )

    @property
    def name(self) -> str:
        return f"AIS[{self.citation_index.name}]"

    @staticmethod
    def from_strings(
        journal: str,
        issn: str,
        eissn: str,
        subject: str,
        citation_index: str,
        score: str,
        quartile: int | str | Quartile,
        position: int | str,
        category: JournalCategory | None = None,
    ) -> ArticleInfluenceScore:
        """Convert the given data into an [ArticleInfluenceScore][].

        The given data is normalized and cleaned up, as appropriate. This function
        can raise if the data is incorrect (e.g. a non-numeric *score*).
        """
        from uvt_scholarly.uefiscdi.common import EMPTY_ISSN
        from uvt_scholarly.wos import parse_wos_categories

        journal = journal.strip()
        issn = issn.strip().upper()
        eissn = eissn.strip().upper()

        if issn in EMPTY_ISSN:
            issn = AIS_MISSING_ISSN.get(journal, issn)

        if eissn in EMPTY_ISSN:
            eissn = AIS_MISSING_EISSN.get(journal, eissn)

        # NOTE: some entries have "AHCI, SSCI" or something. Not quite sure why..
        if "," in citation_index:
            citation_index, _ = citation_index.split(",", maxsplit=1)
        citation_index = citation_index.strip().upper()

        return ArticleInfluenceScore(
            journal=journal,
            issn=normalize_issn(AIS_INCORRECT_ISSN.get(issn, issn)),
            eissn=normalize_issn(AIS_INCORRECT_ISSN.get(eissn, eissn)),
            score=to_float(score),
            citation_index=CitationIndex[citation_index],
            subject=parse_wos_categories(subject)[0],
            quartile=to_quartile(quartile),
            position=to_int(position),
            category=category,
        )


class ArticleInfluenceScoreParser(XLSXParser[ArticleInfluenceScore]):
    def __init__(self) -> None:
        # NOTE: these are only used by versions that have a quartile and do not
        # have a position inside that quartile
        self.position: int = 0
        self.quartile: Quartile = Quartile.Q1

    def update_position(self, quartile: Quartile) -> int:
        if self.quartile != quartile:
            self.quartile = quartile
            self.position = 0

        self.position += 1
        return self.position

    @property
    def ncolumns(self) -> int:
        return 6

    def parse_row(
        self,
        row: tuple[ReadOnlyCell, ...],
    ) -> ArticleInfluenceScore | None:
        from openpyxl.cell.read_only import EmptyCell

        assert len(row) == self.ncolumns
        if isinstance(row[-1], EmptyCell):
            return None

        journal = str(row[0].value).strip()
        issn = str(row[1].value).strip()
        eissn = str(row[2].value).strip()
        subject = str(row[3].value).strip()
        citation_index = str(row[4].value).strip()
        score = str(row[5].value).strip()

        return ArticleInfluenceScore.from_strings(
            journal, issn, eissn, subject, citation_index, score, "N/A", "N/A"
        )


class ArticleInfluenceScore2023Parser(ArticleInfluenceScoreParser):
    def parse_row(
        self,
        row: tuple[ReadOnlyCell, ...],
    ) -> ArticleInfluenceScore | None:
        from openpyxl.cell.read_only import EmptyCell

        assert len(row) == self.ncolumns
        if isinstance(row[-1], EmptyCell):
            return None

        journal = str(row[0].value).strip()
        issn = str(row[1].value).strip()
        eissn = str(row[2].value).strip()
        # NOTE: column is `CATEGORY - INDEX` in this version of the file
        subject, citation_index = str(row[3].value).strip().rsplit("-", maxsplit=1)
        score = str(row[4].value).strip()
        quartile = to_quartile(str(row[5].value))
        position = self.update_position(quartile)

        return ArticleInfluenceScore.from_strings(
            journal,
            issn,
            eissn,
            subject,
            citation_index,
            score,
            quartile,
            position,
        )


class ArticleInfluenceScore2022Parser(ArticleInfluenceScoreParser):
    @property
    def ncolumns(self) -> int:
        return 7

    def parse_row(
        self,
        row: tuple[ReadOnlyCell, ...],
    ) -> ArticleInfluenceScore | None:
        from openpyxl.cell.read_only import EmptyCell

        assert len(row) == self.ncolumns
        if isinstance(row[-1], EmptyCell):
            return None

        journal = str(row[0].value).strip()
        issn = str(row[1].value).strip()
        eissn = str(row[2].value).strip()
        score = str(row[3].value).strip()
        citation_index = str(row[4].value).strip()
        # NOTE: column is `CATEGORY - INDEX` in this version of the file
        subject, _ = str(row[5].value).strip().rsplit("-", maxsplit=1)
        quartile = to_quartile(str(row[6].value))
        position = self.update_position(quartile)

        return ArticleInfluenceScore.from_strings(
            journal,
            issn,
            eissn,
            subject,
            citation_index,
            score,
            quartile,
            position,
        )


class ArticleInfluenceScore2021Parser(ArticleInfluenceScoreParser):
    @property
    def ncolumns(self) -> int:
        return 7

    def parse_row(
        self,
        row: tuple[ReadOnlyCell, ...],
    ) -> ArticleInfluenceScore | None:
        from openpyxl.cell.read_only import EmptyCell

        assert len(row) == self.ncolumns
        if isinstance(row[-1], EmptyCell):
            return None

        journal = str(row[0].value).strip()
        issn = str(row[1].value).strip()
        eissn = str(row[2].value).strip()
        score = str(row[3].value).strip()
        citation_index = str(row[4].value).strip()
        subject = str(row[5].value).strip()
        quartile = to_quartile(str(row[6].value))
        position = self.update_position(quartile)

        return ArticleInfluenceScore.from_strings(
            journal,
            issn,
            eissn,
            subject,
            AIS_EXTRA_CITATION_INDEX_NAMES.get(citation_index, citation_index),
            score,
            quartile,
            position,
        )


class ArticleInfluenceScore2020Parser(ArticleInfluenceScoreParser):
    def parse_row(
        self,
        row: tuple[ReadOnlyCell, ...],
    ) -> ArticleInfluenceScore | None:
        from openpyxl.cell.read_only import EmptyCell

        assert len(row) == self.ncolumns
        if isinstance(row[-1], EmptyCell):
            return None

        journal = str(row[0].value).strip()
        issn = str(row[1].value).strip()
        score = str(row[2].value).strip()
        citation_index = str(row[3].value).strip()
        subject = str(row[4].value).strip()
        quartile = to_quartile(str(row[5].value))
        position = self.update_position(quartile)

        return ArticleInfluenceScore.from_strings(
            journal,
            issn,
            "N/A",
            subject,
            citation_index,
            score,
            quartile,
            position,
        )


def _decrypt_file(filename: pathlib.Path, password: str) -> pathlib.Path:
    import tempfile

    import msoffcrypto

    try:
        with tempfile.NamedTemporaryFile(suffix=filename.suffix, delete=False) as outf:
            with open(filename, "rb") as f:
                msfile = msoffcrypto.OfficeFile(f)
                msfile.load_key(password=password)
                msfile.decrypt(outf)

            return pathlib.Path(outf.name)
    except msoffcrypto.exceptions.DecryptionError:
        return filename


def compute_article_influence_quartiles(
    scores: Sequence[ArticleInfluenceScore],
) -> tuple[ArticleInfluenceScore, ...]:
    """Compute missing quartiles and positions from the AIS values.

    The newer UEFISCDI AIS files no longer contain a quartile column. The
    quartiles are provided separately in harder to parser PDF files.

    We recover quartiles by ranking journals by their AIS value within each Web
    of Science category, which is how the JCR quartiles are defined. The
    position is the rank inside the quartile and is required by
    [recategorize_article_influence_score][] to determine its categories.

    Note that this does not match the official lists 100%, since some of the
    boundary entries are not always normalized the same and end up in a different
    quartile.
    """
    groups: dict[SubjectArea, list[ArticleInfluenceScore]] = {}
    for score in scores:
        groups.setdefault(score.subject, []).append(score)

    result: list[ArticleInfluenceScore] = []
    for group in groups.values():
        # NOTE: an AIS of zero means the original column contained "N/A"
        ranked = sorted(
            (
                score
                for score in group
                if score.quartile == Quartile.NA and score.score > 0.0
            ),
            key=lambda score: score.score,
            reverse=True,
        )

        n = len(ranked)
        position = 0
        quartile = Quartile.NA
        for rank, score in enumerate(ranked, start=1):
            new_quartile = (
                Quartile.Q1
                if rank / n <= 0.25
                else Quartile.Q2
                if rank / n <= 0.50
                else Quartile.Q3
                if rank / n <= 0.75
                else Quartile.Q4
            )

            if new_quartile != quartile:
                quartile = new_quartile
                position = 0

            position += 1
            result.append(replace(score, quartile=quartile, position=position))

        # keep the rows that were not ranked: existing quartiles and N/A scores
        result.extend(
            score
            for score in group
            if score.quartile != Quartile.NA or score.score <= 0.0
        )

    return tuple(result)


def parse_article_influence_score(
    filename: pathlib.Path, version: int
) -> tuple[ArticleInfluenceScore, ...]:
    """Read AIS scores from the given *file*.

    Parameters:
        version: the year the list in *filename* was published.

    Raises:
        uvt_scholarly.utils.ParsingError: if entries in the file are not valid.
    """
    if not filename.exists():
        raise FileNotFoundError(filename)

    if version not in UEFISCDI_DATABASE_URL:
        raise ValueError(f"unsupported database version: {version}")

    if version == 2023:
        parser = ArticleInfluenceScore2023Parser()
    elif version == 2022:
        parser = ArticleInfluenceScore2022Parser()
    elif version == 2021:
        parser = ArticleInfluenceScore2021Parser()
    elif version == 2020:
        parser = ArticleInfluenceScore2020Parser()
    else:
        parser = ArticleInfluenceScoreParser()

    from uvt_scholarly.utils import ParsingError

    decrypted_filename = _decrypt_file(filename, UEFISCDI_DEFAULT_PASSWORD)
    try:
        scores = parser.parse(decrypted_filename)
        if version not in KNOWN_YEARS_WITH_QUARTILES:
            scores = compute_article_influence_quartiles(scores)

        return scores
    except Exception as exc:
        raise ParsingError() from exc


# }}}


# {{{ recategorize_article_influence_score


def recategorize_article_influence_score(
    scores: Sequence[ArticleInfluenceScore],
    *,
    a_star_percentage: int = 20,
) -> tuple[ArticleInfluenceScore, ...]:
    """Assign journal categories to AIS scores based on quartile and position.

    The top *a_star_percentage* percent of the Q1 entries are assigned to the
    S category, while the remaining entries are assigned to A, B, C and D
    based on their quartile and position, following the UEFISCDI rules.

    Parameters:
        a_star_percentage: Percentage of Q1 journals assigned to the S category.

    Returns:
        The scores with their ``category`` field updated.

    Raises:
        ValueError: if *a_star_percentage* is not in :math:`(0, 100)`, or if
            a subject category has no Q1 entries.
    """
    if not 0 < a_star_percentage < 100:
        raise ValueError(
            f"'a_star_percentage' should be in (0, 100): {a_star_percentage}"
        )
    a_star_percentage = int(a_star_percentage)

    # gather all the scores in a helpful dict
    journal_category_quartile: dict[
        SubjectArea, dict[Quartile, list[ArticleInfluenceScore]]
    ] = {}
    for ais in scores:
        zones = journal_category_quartile.setdefault(ais.subject, {})
        if not zones:
            for quartile in Quartile:
                zones[quartile] = []

        zones[ais.quartile].append(ais)

    assert len(scores) == sum(
        len(scs) for qs in journal_category_quartile.values() for scs in qs.values()
    )

    # determine all the categories and update the scores
    result: list[ArticleInfluenceScore] = []
    for subject, zones_ in journal_category_quartile.items():
        if not zones_[Quartile.Q1]:
            raise ValueError(f"no Q1 quartile in '{subject}' category")

        # FIXME: not clear if this needs sorting
        zones = {
            quartile: sorted(aiss, key=lambda s: s.position)
            for quartile, aiss in zones_.items()
        }

        nmax = len(zones[Quartile.Q1])
        n = math.ceil(a_star_percentage * nmax / 100)

        # S
        result.extend(
            replace(s, category=JournalCategory.S) for s in zones[Quartile.Q1][:n]
        )

        # A
        result.extend(
            replace(s, category=JournalCategory.A) for s in zones[Quartile.Q1][n:]
        )
        result.extend(
            replace(s, category=JournalCategory.A) for s in zones[Quartile.Q2][:n]
        )

        # B
        result.extend(
            replace(s, category=JournalCategory.B) for s in zones[Quartile.Q2][n:]
        )
        result.extend(
            replace(s, category=JournalCategory.B) for s in zones[Quartile.Q3][:n]
        )

        # C
        result.extend(
            replace(s, category=JournalCategory.C) for s in zones[Quartile.Q3][n:]
        )
        result.extend(
            replace(s, category=JournalCategory.C) for s in zones[Quartile.Q4]
        )

        # D
        # FIXME: not clear from docs what to do with N/A entries
        result.extend(
            replace(s, category=JournalCategory.D) for s in zones[Quartile.NA]
        )

    return tuple(result)


# }}}


# {{{ store_article_influence_score


class ArticleInfluenceScoreDatabase(Database):
    name: ClassVar[str] = "article_influence_scores"
    schema: ClassVar[str] = f"""
        CREATE TABLE IF NOT EXISTS {name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            year INTEGER NOT NULL,
            journal TEXT NOT NULL,
            issn TEXT NULL,
            eissn TEXT NULL,
            citation_index TEXT NOT NULL,
            subject TEXT NOT NULL,
            score REAL NOT NULL,
            quartile TEXT NOT NULL,
            position INTEGER NOT NULL,
            category INTEGER NULL,
            UNIQUE(year, issn, eissn, citation_index, subject)
        );
    """
    index: ClassVar[str] = f"""
        CREATE INDEX IF NOT EXISTS {name}_index
            ON {name} (year, issn, eissn, citation_index, subject);
    """
    score_type: ClassVar[JournalScore] = JournalScore.AIS

    def find_by_issn_impl(self, text: ISSN, year: int) -> ArticleInfluenceScore | None:
        assert self.conn is not None
        result = self.conn.execute(
            f"""
            SELECT journal, issn, eissn, subject, citation_index,
                score, quartile, position, category
            FROM {self.name}
            WHERE (issn = ? OR eissn = ?) AND year = ?
            """,  # ruff:ignore[suspicious-sql-string-construction]
            (str(text), str(text), year),
        )

        from uvt_scholarly.wos import parse_wos_categories

        for (
            journal,
            issn,
            eissn,
            subject,
            citation_index,
            score,
            quartile,
            position,
            category,
        ) in result.fetchall():
            return ArticleInfluenceScore(
                journal=journal,
                issn=ISSN.from_string(issn) if issn else None,
                eissn=ISSN.from_string(eissn) if eissn else None,
                citation_index=CitationIndex[citation_index],
                subject=parse_wos_categories(subject)[0],
                score=score,
                quartile=to_quartile(quartile),
                position=position,
                category=(
                    JournalCategory(int(category)) if category is not None else None
                ),
            )

        return None

    def find_best_quartile_by_issn(
        self, text: str | ISSN, *, window: tuple[int, int]
    ) -> tuple[Quartile, int] | None:
        """Return the most favorable quartile and its database year over *window*.

        The *window* is a half-open ``(start, end)`` tuple of list publication
        years, equivalent to ``range(start, end)``. Returns *None* if no valid
        quartile is found.
        """
        if self.conn is None:
            raise ValueError(f"not connected to database '{self.filename}'")

        if not is_valid_issn(text):
            raise ValueError(f"not a valid ISSN: '{text}'")

        start_year, end_year = window
        result = self.conn.execute(
            f"""
            SELECT quartile, year
            FROM {self.name}
            WHERE (issn = ? OR eissn = ?) AND year >= ? AND year < ?
            """,  # ruff:ignore[suspicious-sql-string-construction]
            (str(text), str(text), start_year, end_year),
        )

        # NOTE: cannot put this in an `ORDER BY quartile` statement in the
        # query because it would not skip the NA values correctly.
        quartiles = [
            (quartile, int(year))
            for value, year in result.fetchall()
            if (quartile := to_quartile(value)) is not Quartile.NA
        ]
        if not quartiles:
            return None

        # NOTE: find the best (i.e. smallest) quartile. If the journal is in the
        # same quartile in multiple years, pick the earliest year
        return min(quartiles, key=lambda qy: (qy[0], qy[1]))


def store_article_influence_score(
    filename: pathlib.Path,
    *,
    years: set[int] | None = None,
    a_star_percentage: int = 20,
    force: bool = False,
) -> None:
    """Download AIS scores for the given *years* and store them in *filename*.

    Parameters:
        years: A list of years for which to download the AIS scores. By default,
            all the years in
            [uvt_scholarly.uefiscdi.UEFISCDI_DATABASE_URL][] are downloaded.
        a_star_percentage: Percentage used in determining categories for the
            Computer Science department.
        force: If *True*, all documents are re-downloaded (even if cached).

    Raises:
        uvt_scholarly.utils.ParsingError: if any of the documents fail to parse.
        uvt_scholarly.utils.DownloadError: if any of the documents do now download.
    """
    if years is None:
        years = set(UEFISCDI_DATABASE_URL)

    if unknown := years - set(UEFISCDI_DATABASE_URL):
        raise ValueError(f"unsupported years: {unknown}")

    dirname = filename.parent / UEFISCDI_CACHE_DIRNAME
    if not dirname.exists():
        dirname.mkdir(parents=True)

    from uvt_scholarly.scores import JournalScore
    from uvt_scholarly.utils import download_file

    with ArticleInfluenceScoreDatabase(filename) as db:
        for i, year in enumerate(years):
            url = UEFISCDI_DATABASE_URL[year][JournalScore.AIS]

            xlsxfile = dirname / f"uvt-scholarly-AIS-{year}.xlsx"
            download_file(url, xlsxfile, force=force)

            log.info("Processing AIS scores for %d: '%s'.", year, xlsxfile)
            scores = parse_article_influence_score(xlsxfile, year)

            scores = recategorize_article_influence_score(
                scores, a_star_percentage=a_star_percentage
            )

            log.info("Inserting %d AIS scores for %d into database.", len(scores), year)
            db.insert(year, scores)

            if i != len(years) - 1:
                log.info("")


# }}}
