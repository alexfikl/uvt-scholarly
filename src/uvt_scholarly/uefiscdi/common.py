# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import enum
import sqlite3
from abc import ABC, abstractmethod
from dataclasses import dataclass, fields
from typing import TYPE_CHECKING, ClassVar

from uvt_scholarly.identifiers import ISSN
from uvt_scholarly.logging import make_logger
from uvt_scholarly.scores import JournalCategory, JournalScore, Quartile
from uvt_scholarly.utils import UVT_SCHOLARLY_CACHE_DIR

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Sequence
    from types import TracebackType

    from openpyxl.cell import ReadOnlyCell


log = make_logger(__name__)

UEFISCDI_CACHE_DIRNAME = "uefiscdi-cache"

UEFISCDI_CACHE_DIR = UVT_SCHOLARLY_CACHE_DIR / UEFISCDI_CACHE_DIRNAME

UEFISCDI_DB_FILE = UVT_SCHOLARLY_CACHE_DIR / "uefiscdi.sqlite"

# {{{ misc


EMPTY_VALUE = {"", "N/A", "NA"}


def to_float(value: str, default: float = 0.0) -> float:
    if isinstance(value, (int, float)):
        return value

    value = value.strip().upper()
    if value in EMPTY_VALUE:
        return default

    return float(value)


def to_int(value: int | str, default: int = 0) -> int:
    if isinstance(value, int):
        return value

    value = value.strip().upper()
    if value in EMPTY_VALUE:
        return default

    return int(value)


def to_quartile(value: object) -> Quartile:
    if isinstance(value, Quartile):
        return value

    if isinstance(value, int):
        value = "NA" if value in {0, 99} else f"Q{value}"

    if not isinstance(value, str):
        raise KeyError(f"unknown quartile: {value!r}")

    value = value.strip().upper()
    if value in EMPTY_VALUE:
        return Quartile.NA

    if not value.startswith("Q"):
        value = f"Q{value}"

    for member in Quartile:
        if member.name == value:
            return member

    raise KeyError(f"unknown quartile: {value!r}")


# NOTE:
#   - "N/A" seems to be the common value
#   - "0" appears in RIS/2023
#   - "****-****" appears in RIS/2021
EMPTY_ISSN = {"0", "N/A", "****-****"}


def normalize_issn(issn: str) -> ISSN | None:
    """A helper function to normalize ISSNs from UEFISCDI documents."""

    issn = issn.strip().upper()
    if issn in EMPTY_ISSN:
        return None

    return ISSN.from_string(issn)


def is_valid_issn(text: str | ISSN) -> bool:
    """Check if the given text is a valid ISSN."""
    if isinstance(text, str):
        try:
            text = ISSN.from_string(text)
        except ValueError:
            return False

    return text.is_valid


# }}}


# {{{ URLs

# NOTE: This mostly has the last 5-ish years, since those are required for UEFISCDI,
# CNATDCU, or university competitions and accreditations.
# NOTE: Keys are the years in which UEFISCDI published the lists (also stored
# as `year` in the score databases). The corresponding AIS/JCR ranking year is
# one less (e.g. `2026` contains JCR 2025 values).
UEFISCDI_DATABASE_URL = {
    2026: {
        JournalScore.AIS: "https://uefiscdi.gov.ro/resource-832705-AIS.JCR2025.iunie2026.xlsx",
        JournalScore.RIS: "https://uefiscdi.gov.ro/resource-832984-RIS.2025.iunie.2026.xlsx",
        JournalScore.RIF: "https://uefiscdi.gov.ro/resource-832921-RIF.2025.iunie.2026.xlsx",
    },
    2025: {
        JournalScore.AIS: "https://uefiscdi.gov.ro/resource-865528-AIS.JCR2024.iunie2025.xlsx",
        JournalScore.RIS: "https://uefiscdi.gov.ro/resource-865521-RIS.2024.iunie-2025.xlsx",
        JournalScore.RIF: "https://uefiscdi.gov.ro/resource-865599-RIF.iunie2025.xlsx",
    },
    2024: {
        JournalScore.AIS: "https://uefiscdi.gov.ro/resource-861731-AIS.JCR2023.iunie2024.xlsx",
        JournalScore.RIS: "https://uefiscdi.gov.ro/resource-861773-RIS.2023iunie2024.xlsx",
        JournalScore.RIF: "https://uefiscdi.gov.ro/resource-861735-FIR.2023iunie2024.xlsx",
    },
    2023: {
        JournalScore.AIS: "https://uefiscdi.gov.ro/resource-863884-ais_2022.xlsx",
        JournalScore.RIS: "https://uefiscdi.gov.ro/resource-863882-ris_2022.xlsx",
        JournalScore.RIF: "https://uefiscdi.gov.ro/resource-863887-rif_2022.xlsx",
    },
    2022: {
        JournalScore.AIS: "https://uefiscdi.gov.ro/resource-862108-ais.2021.xlsx",
        JournalScore.RIS: "https://uefiscdi.gov.ro/resource-862102-ris.2021.xlsx",
        JournalScore.RIF: "https://uefiscdi.gov.ro/resource-862155-rif.2021.xlsx",
    },
    2021: {
        JournalScore.AIS: "https://uefiscdi.gov.ro/resource-820980-ais.2020.xlsx",
        JournalScore.RIS: "https://uefiscdi.gov.ro/resource-820984-sri.2020.xlsx",
        JournalScore.RIF: "https://uefiscdi.gov.ro/resource-820987-rif.2020.xlsx",
    },
    2020: {
        JournalScore.AIS: "https://uefiscdi.gov.ro/resource-821312-ais2019-iunie2020-.valori.cuartile.xlsx",
        JournalScore.RIS: "https://uefiscdi.gov.ro/resource-829001-sri.2019.xlsx",
        JournalScore.RIF: "https://uefiscdi.gov.ro/resource-829003-rif.2019.xlsx",
    },
}
"""A mapping of database identifiers to URLs containing the databases themselves."""

UEFISCDI_DATABASE_QUARTILES_URL = {
    2023: {
        JournalScore.JIF: "https://www.dropbox.com/scl/fi/b8haf4rzb74k0n1wrj035/zone_iunie_2023_JIF.xlsx?rlkey=0uvigabra7rbhte6j084vbi9n&st=sza2c58u&dl=0",
    }
}
"""A mapping of database identifiers to URLs containing the databases themselves."""

UEFISCDI_DEFAULT_VERSION = max(UEFISCDI_DATABASE_URL)
"""Default version used for databases."""

UEFISCDI_DEFAULT_PASSWORD = "uefiscdi"  # ruff:ignore[hardcoded-password-string]
"""Default password used in several UEFISCDI documents."""

UEFISCDI_LATEST_YEAR = max(UEFISCDI_DATABASE_URL)
"""The latest UEFISCDI list publication year supported by the library."""


# }}}


# {{{ CitationIndex


@enum.unique
class CitationIndex(enum.Enum):
    """The citation index to which a given score belongs to.

    Many relative scores are generally computed per field of research. These
    are the citation indices used by the UEFISCDI (by way of Web of Science).
    """

    AHCI = enum.auto()
    """Arts Humanities Citation Index."""
    ESCI = enum.auto()
    """Emerging Sources Citation Index."""
    SCIE = enum.auto()
    """Science Citation Index Expanded."""
    SSCI = enum.auto()
    """Social Sciences Citation Index."""

    @property
    def display_name(self) -> str:
        """Show a full display name for the index."""
        return CITATION_INDEX_DISPLAY_NAME[self]

    @classmethod
    def _missing_(cls, value: object) -> CitationIndex | None:
        if not isinstance(value, str):
            return None

        value = value.strip().upper()
        for member in cls:
            if member.name == value:
                return member

        return None


CITATION_INDEX_DISPLAY_NAME = {
    CitationIndex.AHCI: "Arts Humanities Citation Index",
    CitationIndex.ESCI: "Emerging Sources Citation Index",
    CitationIndex.SCIE: "Science Citation Index Expanded",
    CitationIndex.SSCI: "Social Sciences Citation Index",
}
"""A mapping of citation indices (as they appear in the UEFISCDI databases) to their
full names.
"""

# }}}


# {{{ Score


@dataclass(frozen=True, eq=False, slots=True)
class Score(ABC):
    """A base class for parsed scores from UEFISCDI documents."""

    journal: str
    """The journal this score is for."""
    issn: ISSN | None
    """The ISSN of the journal, if any."""
    eissn: ISSN | None
    """The eISSN of the journal, if any."""
    score: float
    """The score of the journal. This value can also be zero if no score is given."""

    def __hash__(self) -> int:
        return hash((self.issn, self.eissn))

    def __eq__(self, other: object) -> bool:
        if type(other) is not type(self):
            return False

        return self.issn == other.issn and self.eissn == other.eissn

    @property
    @abstractmethod
    def name(self) -> str:
        """An identifier name for the score, e.g. RIS."""

    @property
    def issns(self) -> str | None:
        """A string variant of the ISSN."""
        return str(self.issn) if self.issn else None

    @property
    def eissns(self) -> str | None:
        """A string variant of the eISSN."""
        return str(self.eissn) if self.eissn else None

    @property
    def is_valid(self) -> bool:
        """Checks if the score is valid.

        In general, the score is valid if it has a non-empty journal name, valid
        ISSN and eISSN and the value of the numerical score is positive. Subclasses
        can check additional requirements.
        """
        if self.issn and not self.issn.is_valid:
            return False

        if self.eissn and not self.eissn.is_valid:
            return False

        if not self.journal:
            return False

        if self.score < 0.0:  # ruff:ignore[needless-bool]
            return False

        return True


# }}}

# {{{ XLSXParser


class XLSXParser[ScoreT: Score](ABC):
    """A parser / reader for XLSX score files from the UEFISCDI."""

    @property
    def skip_header(self) -> bool:
        """If *True*, the first row in the file is skipped."""
        return True

    @property
    @abstractmethod
    def ncolumns(self) -> int:
        """Number of columns in the parsed file."""

    @abstractmethod
    def parse_row(self, row: tuple[ReadOnlyCell, ...]) -> ScoreT | None:
        """Parse a row from the file and return the [Score][]."""

    def parse(self, filename: pathlib.Path) -> tuple[ScoreT, ...]:
        """Read an UEFISCDI XLSX file and return the valid scores.

        Raises:
            uvt_scholarly.utils.ParsingError: if any of the scores are not valid.
                Note that all the scores from [UEFISCDI_DATABASE_URL][] are
                known to parse correctly.
        """
        result = []

        import openpyxl

        # NOTE:
        # - data_only: required because some files have formulas that we do
        #   not want to evaluate (or can't; the ones found were invalid)
        # - read_only: we are not going to be modifying these files.
        wb = openpyxl.load_workbook(filename, data_only=True, read_only=True)
        if wb is None:
            raise ValueError(f"could not load workbook from file: '{filename}'")

        rows = wb.active.rows
        if self.skip_header:
            _ = next(rows)

        from uvt_scholarly.utils import ParsingError

        result = {}
        for row in rows:
            if len(row) != self.ncolumns:
                raise ParsingError(
                    f"unexpected number of columns on row {row[0].row}: "
                    f"{len(row)} (expected {self.ncolumns})"
                )

            score = self.parse_row(row)

            if score is None:
                break

            if not score.is_valid:
                raise ParsingError(f"score on row {row[0].row} is not valid")

            if score in result:
                other = result[score]
                issn = score.issn or score.eissn
                log.warning(
                    "Journal '%s' (%s %.3f) with ISSN '%s' already exists: "
                    "'%s' (%s %.3f).",
                    score.journal,
                    score.name,
                    score.score,
                    issn,
                    other.journal,
                    score.name,
                    other.score,
                )

                # NOTE: this is probably not a great idea, but we're trying to
                # be generous and use the bigger score.
                if other.score < score.score:
                    result[score] = score

                continue

            result[score] = score

        return tuple(result.values())


# }}}


# {{{ Database


def astuple(score: Score) -> tuple[object, ...]:
    result = []
    for f in fields(score):
        field = getattr(score, f.name)

        if isinstance(field, JournalCategory):
            # NOTE: keep the numeric value for the SQL `max(category)` query
            field = field.value
        elif isinstance(field, enum.Enum):
            field = field.name
        elif field is not None and not isinstance(field, (str, int, float)):
            field = str(field)

        result.append(field)

    return tuple(result)


class Database[ScoreT: Score]:
    """A context manager that can be used to add scores to a [sqlite3][] database.

    This class will handle creating the database from a given schema and an
    index for efficient searching.
    """

    name: ClassVar[str]
    """The name of the database."""
    schema: ClassVar[str]
    """A schema for the database. Note that the database name should match [name][]."""
    index: ClassVar[str]
    """An statement used to create an index for the database. Note that the
    database and index names should match [name][].
    """
    score_type: ClassVar[JournalScore]
    """The journal score type this database holds."""

    filename: pathlib.Path
    """The file containing the database."""

    conn: sqlite3.Connection | None

    def __init__(self, filename: pathlib.Path) -> None:
        self.filename = filename
        self.conn = None

    def init(self) -> None:
        self.conn = conn = sqlite3.connect(self.filename)

        # NOTE: this should only be executed on creation, but it's not a problem
        conn.execute(self.schema)
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")

    def __enter__(self) -> Database:
        self.init()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        if self.conn:
            # NOTE: we only create the index on exist so that the database
            # already contains all the rows. This should be more efficient.
            self.conn.execute(self.index)

            self.conn.commit()
            self.conn.close()

        self.conn = None

    def insert(self, year: int, rif: Sequence[ScoreT]) -> None:
        if self.conn is None:
            raise ValueError(f"not connected to database '{self.filename}'")

        if not rif:
            return

        columns = ", ".join(f.name for f in fields(rif[0]))
        values = ", ".join("?" for _ in fields(rif[0]))

        self.conn.executemany(
            f"""
            INSERT INTO {self.name} (year, {columns})
            VALUES (?, {values})
            """,  # ruff:ignore[suspicious-sql-string-construction]
            ((year, *astuple(r)) for r in rif),
        )

    def available_years(self) -> set[int]:
        """Return the list publication years present in the database."""
        if self.conn is None:
            raise ValueError(f"not connected to database '{self.filename}'")

        result = self.conn.execute(
            f"SELECT DISTINCT year FROM {self.name}"  # ruff:ignore[suspicious-sql-string-construction]
        )
        return {int(year) for (year,) in result.fetchall()}

    def find_category(self, text: str | ISSN, year: int) -> JournalCategory | None:
        if self.conn is None:
            raise ValueError(f"not connected to database '{self.filename}'")

        if not is_valid_issn(text):
            raise ValueError(f"not a valid ISSN: '{text}'")

        if year not in self.available_years():
            raise ValueError(f"unsupported year: '{year}'")

        result = self.conn.execute(
            f"""
            SELECT max(category)
            FROM {self.name}
            WHERE (issn = ? OR eissn = ?) AND year == ?
            """,  # ruff:ignore[suspicious-sql-string-construction]
            (str(text), str(text), year),
        )

        row = result.fetchone()
        return JournalCategory(int(row[0])) if row[0] is not None else None

    def find_by_issn_impl(self, text: ISSN, year: int) -> ScoreT | None:
        raise NotImplementedError(f"{type(self)} does not implement 'find_by_issn'")

    def find_by_issn(self, text: str | ISSN, year: int) -> ScoreT | None:
        if self.conn is None:
            raise ValueError(f"not connected to database '{self.filename}'")

        if not is_valid_issn(text):
            raise ValueError(f"not a valid ISSN: '{text}'")

        if year not in self.available_years():
            raise ValueError(f"unsupported year: '{year}'")

        return self.find_by_issn_impl(
            text if isinstance(text, ISSN) else ISSN.from_string(text), year
        )

    def max_score_by_issn(
        self, text: str | ISSN, *, window: tuple[int, int]
    ) -> tuple[float, int] | None:
        """Return the maximum score and its database year over *window*.

        The *window* is a half-open ``(start, end)`` tuple of list publication
        years, equivalent to ``range(start, end)``.
        """
        if self.conn is None:
            raise ValueError(f"not connected to database '{self.filename}'")

        if not is_valid_issn(text):
            raise ValueError(f"not a valid ISSN: '{text}'")

        start_year, end_year = window
        result = self.conn.execute(
            f"""
            SELECT score, year
            FROM {self.name}
            WHERE (issn = ? OR eissn = ?) AND year >= ? AND year < ?
            ORDER BY score DESC, year DESC
            LIMIT 1
            """,  # ruff:ignore[suspicious-sql-string-construction]
            (str(text), str(text), start_year, end_year),
        )

        row = result.fetchone()
        return (float(row[0]), int(row[1])) if row is not None else None

    def find_best_quartile_by_issn(
        self, text: str | ISSN, *, window: tuple[int, int]
    ) -> tuple[Quartile, int] | None:
        """Return the most favorable quartile and its database year over *window*.

        The *window* is a half-open ``(start, end)`` tuple of list publication
        years, equivalent to ``range(start, end)``. Returns *None* if no valid
        quartile is found.
        """
        raise NotImplementedError(
            f"{type(self)} does not implement 'find_best_quartile_by_issn'"
        )


# }}}
