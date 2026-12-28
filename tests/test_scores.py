# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import pathlib
import tempfile
from typing import ClassVar

import httpx2
import pytest

from uvt_scholarly.identifiers import ISSN
from uvt_scholarly.logging import make_logger
from uvt_scholarly.publication import DocumentType, Journal, Pages, Publication
from uvt_scholarly.scores import (
    JournalCategory,
    JournalScore,
    Quartile,
    add_journal_category,
    add_journal_quartiles,
    add_journal_scores,
)
from uvt_scholarly.uefiscdi.common import Database, Score

log = make_logger(__name__)
DATADIR = pathlib.Path(__file__).parent / "data"
TMPDIR = pathlib.Path(tempfile.gettempdir())

# {{{ FakeDatabase


class FakeDatabase(Database[Score]):
    def __init__(self, filename: pathlib.Path, *, value: float | None = None) -> None:
        super().__init__(filename)
        self.value = value
        self.year = 2026
        self.calls: list[tuple[str | ISSN, tuple[int, int]]] = []

    def max_score_by_issn(
        self, text: str | ISSN, *, window: tuple[int, int]
    ) -> tuple[float, int] | None:
        self.calls.append((text, window))
        if self.value is None:
            return None

        return self.value, self.year


class FakeRISDatabase(FakeDatabase):
    score_type: ClassVar[JournalScore] = JournalScore.RIS


class FakeRIFDatabase(FakeDatabase):
    score_type: ClassVar[JournalScore] = JournalScore.RIF


class FakeAISDatabase(Database[Score]):
    def __init__(
        self, filename: pathlib.Path, *, value: Quartile | None = None
    ) -> None:
        super().__init__(filename)
        self.value = value
        self.year = 2026
        self.calls: list[tuple[str | ISSN, tuple[int, int]]] = []

    score_type: ClassVar[JournalScore] = JournalScore.AIS

    def find_best_quartile_by_issn(
        self, text: str | ISSN, *, window: tuple[int, int]
    ) -> tuple[Quartile, int] | None:
        self.calls.append((text, window))
        if self.value is None:
            return None

        return self.value, self.year


class FakeAISCategoryDatabase(FakeAISDatabase):
    def __init__(
        self,
        filename: pathlib.Path,
        *,
        category: JournalCategory | None = None,
        years: set[int] | None = None,
    ) -> None:
        super().__init__(filename)
        self.category = category
        self.years = set(range(2020, 2027)) if years is None else set(years)
        self.category_calls: list[tuple[str | ISSN, int]] = []

    def available_years(self) -> set[int]:
        return set(self.years)

    def find_category(self, text: str | ISSN, year: int) -> JournalCategory | None:
        self.category_calls.append((text, year))
        return self.category


def make_fake_publication(
    *,
    issn: str | None = "1234-5679",
    eissn: str | None = None,
    scores: dict[JournalScore, tuple[float, int]] | None = None,
    year: int = 2025,
) -> Publication:
    return Publication(
        authors=(),
        title="Title",
        journal=Journal(
            name="Journal",
            issn=ISSN.from_string(issn) if issn else None,
            eissn=ISSN.from_string(eissn) if eissn else None,
            publisher=None,
            scores=scores if scores is not None else {},
        ),
        year=year,
        volume="1",
        issue="1",
        pages=Pages("1", "10", 10),
        doi=None,
        isbn=None,
        dtype=DocumentType.Article,
        identifier="pub",
        cited_by_count=0,
        cited_by=(),
        citations={},
    )


# }}}


# {{{ test_add_journal_scores


def test_add_journal_scores() -> None:
    filename = TMPDIR / "scores.sqlite"
    pub = make_fake_publication(scores={JournalScore.AIS: (1.0, 2026)})
    ris_db = FakeRISDatabase(filename, value=2.5)
    rif_db = FakeRIFDatabase(filename, value=4.5)

    # add a score while preserving existing scores
    window = (2022, 2025)
    (pub_with_ris,) = add_journal_scores((pub,), ris_db, window=window)
    assert pub_with_ris.journal.scores == {
        JournalScore.AIS: (1.0, 2026),
        JournalScore.RIS: (2.5, 2026),
    }
    assert ris_db.calls == [(pub.journal.issn, window)]

    # successive calls accumulate scores
    window = (2020, 2025)
    (pub_with_rif,) = add_journal_scores((pub_with_ris,), rif_db, window=window)
    assert pub_with_rif.journal.scores == {
        JournalScore.AIS: (1.0, 2026),
        JournalScore.RIS: (2.5, 2026),
        JournalScore.RIF: (4.5, 2026),
    }
    assert rif_db.calls == [(pub.journal.issn, window)]

    # existing scores are not overwritten unless forced
    (pub_again,) = add_journal_scores((pub_with_rif,), ris_db, window=window)
    assert pub_again.journal.scores == pub_with_rif.journal.scores
    assert len(ris_db.calls) == 1

    ris_db.value = 9.5
    (pub_forced,) = add_journal_scores(
        (pub_with_rif,), ris_db, window=window, force=True
    )
    assert pub_forced.journal.scores[JournalScore.RIS] == (9.5, 2026)
    assert len(ris_db.calls) == 2

    # fall back to the eISSN
    pub_eissn = make_fake_publication(issn=None, eissn="1234-5679")
    eissn_db = FakeRISDatabase(filename, value=3.5)
    (pub_eissn_result,) = add_journal_scores((pub_eissn,), eissn_db, window=window)
    assert pub_eissn_result.journal.scores == {JournalScore.RIS: (3.5, 2026)}
    assert eissn_db.calls == [(pub_eissn.journal.eissn, window)]

    # publications without an ISSN are left unchanged
    pub_no_issn = make_fake_publication(issn=None, eissn=None)
    no_issn_db = FakeRISDatabase(filename, value=1.0)
    assert add_journal_scores((pub_no_issn,), no_issn_db, window=window) == (
        pub_no_issn,
    )
    assert no_issn_db.calls == []

    # publications missing from the database are left unchanged
    pub_missing = make_fake_publication()
    missing_db = FakeRISDatabase(filename, value=None)
    (pub_missing_result,) = add_journal_scores(
        (pub_missing,), missing_db, window=window
    )
    assert pub_missing_result.journal.scores == {}
    assert missing_db.calls == [(pub_missing.journal.issn, window)]


# }}}


# {{{ test_add_journal_quartiles


def test_add_journal_quartiles() -> None:
    filename = TMPDIR / "quartiles.sqlite"
    pub = make_fake_publication(scores={JournalScore.AIS: (1.0, 2026)})
    ais_db = FakeAISDatabase(filename, value=Quartile.Q2)

    # add a quartile while preserving existing scores
    window = (2022, 2025)
    (pub_with_quartile,) = add_journal_quartiles((pub,), ais_db, window=window)
    assert pub_with_quartile.journal.quartile == {JournalScore.AIS: (Quartile.Q2, 2026)}
    assert pub_with_quartile.journal.scores == {JournalScore.AIS: (1.0, 2026)}
    assert ais_db.calls == [(pub.journal.issn, window)]

    # existing quartiles are not overwritten unless forced
    ais_db.value = Quartile.Q1
    (pub_again,) = add_journal_quartiles((pub_with_quartile,), ais_db, window=window)
    assert pub_again.journal.quartile == {JournalScore.AIS: (Quartile.Q2, 2026)}
    assert len(ais_db.calls) == 1

    (pub_forced,) = add_journal_quartiles(
        (pub_with_quartile,), ais_db, window=window, force=True
    )
    assert pub_forced.journal.quartile == {JournalScore.AIS: (Quartile.Q1, 2026)}
    assert len(ais_db.calls) == 2

    # fall back to the eISSN
    pub_eissn = make_fake_publication(issn=None, eissn="1234-5679")
    eissn_db = FakeAISDatabase(filename, value=Quartile.Q3)
    (pub_eissn_result,) = add_journal_quartiles((pub_eissn,), eissn_db, window=window)
    assert pub_eissn_result.journal.quartile == {JournalScore.AIS: (Quartile.Q3, 2026)}
    assert eissn_db.calls == [(pub_eissn.journal.eissn, window)]

    # publications without an ISSN are left unchanged
    pub_no_issn = make_fake_publication(issn=None, eissn=None)
    no_issn_db = FakeAISDatabase(filename, value=Quartile.Q1)
    assert add_journal_quartiles((pub_no_issn,), no_issn_db, window=window) == (
        pub_no_issn,
    )
    assert no_issn_db.calls == []

    # publications missing from the database are left unchanged
    pub_missing = make_fake_publication()
    missing_db = FakeAISDatabase(filename, value=None)
    (pub_missing_result,) = add_journal_quartiles(
        (pub_missing,), missing_db, window=window
    )
    assert pub_missing_result.journal.quartile == {}
    assert missing_db.calls == [(pub_missing.journal.issn, window)]

    # only AIS databases are supported
    ris_db = FakeRISDatabase(filename, value=2.5)
    with pytest.raises(ValueError, match="expected an AIS database"):
        add_journal_quartiles((pub,), ris_db, window=(2021, 2026))


# }}}


# {{{ test_add_journal_category


def test_add_journal_category() -> None:
    filename = TMPDIR / "categories.sqlite"
    pub = make_fake_publication(year=2025)
    db = FakeAISCategoryDatabase(
        filename,
        category=JournalCategory.A,
        years={2020, 2021, 2022, 2023, 2024, 2025, 2026},
    )

    (pub_with_category,) = add_journal_category((pub,), db)
    assert pub_with_category.journal.category == {
        JournalScore.AIS: (JournalCategory.A, 2026)
    }
    assert db.category_calls == [(pub.journal.issn, 2026)]

    # missing categories fall back to D with the lookup year
    missing_db = FakeAISCategoryDatabase(
        filename, category=None, years={2020, 2021, 2022, 2023, 2024, 2025, 2026}
    )
    (pub_missing,) = add_journal_category((pub,), missing_db)
    assert pub_missing.journal.category == {JournalScore.AIS: (JournalCategory.D, 2026)}

    # publications without an ISSN fall back to D with the target year
    pub_no_issn = make_fake_publication(issn=None, eissn=None, year=2025)
    no_issn_db = FakeAISCategoryDatabase(
        filename,
        category=JournalCategory.A,
        years={2020, 2021, 2022, 2023, 2024, 2025, 2026},
    )
    (pub_no_issn_result,) = add_journal_category((pub_no_issn,), no_issn_db)
    assert pub_no_issn_result.journal.category == {
        JournalScore.AIS: (JournalCategory.D, 2026)
    }
    assert no_issn_db.category_calls == []

    # A gap should select the nearest previous list, not the nearest list.
    gap_db = FakeAISCategoryDatabase(
        filename, category=JournalCategory.A, years={2020, 2024}
    )
    pub_gap = make_fake_publication(year=2022)
    (pub_gap_result,) = add_journal_category((pub_gap,), gap_db)
    assert pub_gap_result.journal.category == {
        JournalScore.AIS: (JournalCategory.A, 2020)
    }
    assert gap_db.category_calls == [(pub_gap.journal.issn, 2020)]

    # The lookup uses actual database years, not the URL map.
    db_years = FakeAISCategoryDatabase(
        filename, category=JournalCategory.A, years={2025}
    )
    (pub_db_years,) = add_journal_category((pub,), db_years)
    assert pub_db_years.journal.category == {
        JournalScore.AIS: (JournalCategory.A, 2025)
    }
    assert db_years.category_calls == [(pub.journal.issn, 2025)]

    # Publications older than the oldest available list are left unchanged.
    old_db = FakeAISCategoryDatabase(
        filename, category=JournalCategory.A, years={2020, 2024}
    )
    pub_old = make_fake_publication(year=2018)
    (pub_old_result,) = add_journal_category((pub_old,), old_db)
    assert pub_old_result.journal.category == {}
    assert old_db.category_calls == []


# }}}


# {{{ test_add_journal_scores_savedrecs


@pytest.mark.xfail(raises=httpx2.ReadTimeout)
def test_add_journal_scores_savedrecs() -> None:
    pytest.importorskip("openpyxl")

    from uvt_scholarly.uefiscdi.ris import (
        RelativeInfluenceScoreDatabase,
        store_relative_influence_score,
    )

    year = 2025
    filename = TMPDIR / f"uvt-scholarly-test-ris-{year}.sqlite"
    if filename.exists():
        filename.unlink()

    store_relative_influence_score(filename, years={2025})

    from uvt_scholarly.wos import read_from_csv

    publications = read_from_csv(DATADIR / "savedrecs.txt")

    from uvt_scholarly.publication import DocumentType
    from uvt_scholarly.scores import JournalScore, add_journal_scores

    with RelativeInfluenceScoreDatabase(filename) as db:
        publications = add_journal_scores(publications, db, window=(2021, 2026))

    for pub in publications:
        if pub.dtype != DocumentType.Article:
            continue

        assert JournalScore.RIS in pub.journal.scores
        log.info(
            "%-40s Score %.3f", pub.journal.name, pub.journal.scores[JournalScore.RIS]
        )


# }}}

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        exec(sys.argv[1])
    else:
        pytest.main([__file__])
