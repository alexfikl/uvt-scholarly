# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import pathlib
import tempfile

import httpx2
import pytest

from uvt_scholarly.logging import make_logger
from uvt_scholarly.uefiscdi import UEFISCDI_DATABASE_URL
from uvt_scholarly.utils import block_timer, download_file

log = make_logger(__name__)
DATADIR = pathlib.Path(__file__).parent / "data"
TMPDIR = pathlib.Path(tempfile.gettempdir())

# {{{ test_parse_relative_influence_score

# NOTE: extracted from the Excel files by going to the last row.
# NOTE: some duplicates were removed as well, so it's not exactly the same.
EXPECTED_RIS_ENTRIES_PER_YEAR = {
    2020: 11484,
    2021: 12203,
    2022: 13655,
    2023: 13651,
    2024: 21846,
    2025: 22247,
    2026: 21766,
}


@pytest.mark.xfail(raises=httpx2.ReadTimeout)
@pytest.mark.parametrize("year", [2020, 2021, 2022, 2023, 2024, 2025, 2026])
def test_parse_relative_influence_score(year: int) -> None:
    pytest.importorskip("openpyxl")

    from uvt_scholarly.scores import JournalScore
    from uvt_scholarly.uefiscdi.ris import parse_relative_influence_score

    url = UEFISCDI_DATABASE_URL[year][JournalScore.RIS]
    filename = TMPDIR / f"uvt-scholarly-test-ris-{year}.xlsx"

    with block_timer(f"download-ris-{year}"):
        download_file(url, filename)

    with block_timer(f"parse-ris-{year}"):
        scores = parse_relative_influence_score(filename, year)

    nscores = len(scores)
    assert nscores == EXPECTED_RIS_ENTRIES_PER_YEAR[year], nscores


@pytest.mark.xfail(raises=httpx2.ReadTimeout)
def test_ris_database() -> None:
    pytest.importorskip("openpyxl")

    from uvt_scholarly.scores import JournalScore

    year = 2025
    url = UEFISCDI_DATABASE_URL[year][JournalScore.RIS]

    filename = TMPDIR / f"uvt-scholarly-test-ris-{year}.xlsx"
    download_file(url, filename)

    from uvt_scholarly.uefiscdi.ris import (
        RelativeInfluenceScoreDatabase,
        parse_relative_influence_score,
    )

    # NOTE: we unlink the file so that the test can run again. Otherwise
    # it would crash when trying to add duplicate entries to the existing database
    dbfile = TMPDIR / f"uvt-scholarly-test-ris-{year}.sqlite"
    if dbfile.exists():
        dbfile.unlink()

    with RelativeInfluenceScoreDatabase(dbfile) as db:
        scores = parse_relative_influence_score(filename, year)
        db.insert(year, scores)

    with RelativeInfluenceScoreDatabase(dbfile) as db:
        search_issn = "2054-4251"
        search_result = None

        for score in scores:
            if search_issn in {score.issns, score.eissns}:
                search_result = score
                break

        assert search_result is not None
        log.info(
            "Found by iteration: '%s' ISSN '%s'.",
            search_result.journal,
            search_result.issn,
        )

        db_result = db.find_by_issn(search_issn, year)
        assert search_result == db_result

        # NOTE scores seem to have 3-4 digits max, but they're floating point
        # numbers, so we compare them with abs for safety.
        db_score_year = db.max_score_by_issn(search_issn, window=(year, year + 1))
        assert db_score_year is not None
        db_score, db_year = db_score_year
        assert db_year == year
        assert abs(db_score - search_result.score) < 1.0e-14

        # NOTE: it's hard to find an unused ISSN that is also valid
        db_result = db.find_by_issn("1234-5679", year)
        assert db_result is None

        score = db.max_score_by_issn("1234-5679", window=(year, year + 1))
        assert score is None

        with pytest.raises(ValueError, match="valid ISSN"):
            db_result = db.find_by_issn("1234-567X", year)


# }}}


# {{{ test_parse_relative_impact_factor

EXPECTED_RIF_ENTRIES_PER_YEAR = {
    2020: 12144,
    2021: 12276,
    2022: 12463,
    2023: 13651,
    2024: 21846,
    2025: 22247,
    2026: 22643,
}


@pytest.mark.xfail(raises=httpx2.ReadTimeout)
@pytest.mark.parametrize("year", [2020, 2021, 2022, 2023, 2024, 2025, 2026])
def test_parse_relative_impact_factor(year: int) -> None:
    pytest.importorskip("openpyxl")

    from uvt_scholarly.scores import JournalScore
    from uvt_scholarly.uefiscdi.rif import parse_relative_impact_factor

    url = UEFISCDI_DATABASE_URL[year][JournalScore.RIF]
    filename = TMPDIR / f"uvt-scholarly-test-rif-{year}.xlsx"

    with block_timer(f"download-rif-{year}"):
        download_file(url, filename)

    with block_timer(f"parse-rif-{year}"):
        scores = parse_relative_impact_factor(filename, year)

    nscores = len(scores)
    assert nscores == EXPECTED_RIF_ENTRIES_PER_YEAR[year], nscores


# }}}


# {{{ test_parse_article_influence_score

EXPECTED_AIS_ENTRIES_PER_YEAR = {
    2020: 18683,
    2021: 19862,
    2022: 22268,
    2023: 22094,
    2024: 30820,
    2025: 31550,
    2026: 32215,
}


@pytest.mark.xfail(raises=httpx2.ReadTimeout)
@pytest.mark.parametrize("year", [2020, 2021, 2022, 2023, 2024, 2025, 2026])
def test_parse_article_influence_score(year: int) -> None:
    pytest.importorskip("openpyxl")

    from uvt_scholarly.scores import JournalScore
    from uvt_scholarly.uefiscdi.ais import (
        KNOWN_YEARS_WITH_QUARTILES,
        parse_article_influence_score,
        recategorize_article_influence_score,
    )

    url = UEFISCDI_DATABASE_URL[year][JournalScore.AIS]
    filename = TMPDIR / f"uvt-scholarly-test-ais-{year}.xlsx"

    with block_timer(f"download-ais-{year}"):
        download_file(url, filename)

    with block_timer(f"parse-ais-{year}"):
        scores = parse_article_influence_score(filename, year)

    if year in KNOWN_YEARS_WITH_QUARTILES:
        with block_timer(f"parse-ais-categories-{year}"):
            scores = recategorize_article_influence_score(scores)

    nscores = len(scores)
    assert nscores == EXPECTED_AIS_ENTRIES_PER_YEAR[year], nscores


# }}}


# {{{ test_article_influence_score_positions


def test_article_influence_score_positions(tmp_path: pathlib.Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")

    from uvt_scholarly.uefiscdi.ais import parse_article_influence_score

    issns_and_quartiles = [
        ("0960-7692", "Q1"),
        ("0210-3702", "Q1"),
        ("1578-4126", "Q2"),
        ("2054-4251", "Q2"),
        ("0378-5955", "Q1"),
    ]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["header"] * 7)
    for k, (issn, quartile) in enumerate(issns_and_quartiles):
        ws.append([
            f"Journal {k}",
            issn,
            "N/A",
            "1.0",
            "SCIE",
            "Mathematics",
            quartile,
        ])

    filename = tmp_path / "uvt-scholarly-AIS-2021.xlsx"
    wb.save(filename)

    scores = parse_article_influence_score(filename, 2021)
    assert [s.quartile.name for s in scores] == [
        quartile for _, quartile in issns_and_quartiles
    ]
    assert [s.position for s in scores] == [1, 2, 1, 2, 1]


# }}}


# {{{ test_article_influence_score_database


def test_article_influence_score_database(tmp_path: pathlib.Path) -> None:
    from uvt_scholarly.identifiers import ISSN
    from uvt_scholarly.scores import JournalCategory, Quartile
    from uvt_scholarly.uefiscdi.ais import (
        ArticleInfluenceScore,
        ArticleInfluenceScoreDatabase,
    )
    from uvt_scholarly.uefiscdi.common import CitationIndex

    year = 2025
    dbfile = tmp_path / "uvt-scholarly-AIS.sqlite"

    scores = (
        # Q1, ISSN only, highest category
        ArticleInfluenceScore.from_strings(
            "Journal A",
            "0960-7692",
            "N/A",
            "Mathematics",
            "SCIE",
            "2.207",
            "Q1",
            1,
            category=JournalCategory.S,
        ),
        # Q4, both ISSN and eISSN
        ArticleInfluenceScore.from_strings(
            "Journal B",
            "0210-3702",
            "1578-4126",
            "Psychology, Developmental",
            "SSCI",
            "0.375",
            "Q4",
            5,
            category=JournalCategory.C,
        ),
        # eISSN only; the same journal in two subjects with categories A and C,
        # so `max(category)` has to be numeric (A), not lexicographic (C)
        ArticleInfluenceScore.from_strings(
            "Journal C",
            "N/A",
            "2054-4251",
            "Mathematics",
            "SCIE",
            "0.5",
            "Q2",
            2,
            category=JournalCategory.A,
        ),
        ArticleInfluenceScore.from_strings(
            "Journal C",
            "N/A",
            "2054-4251",
            "Physics",
            "SCIE",
            "0.4",
            "Q2",
            3,
            category=JournalCategory.C,
        ),
        # no category and no quartile
        ArticleInfluenceScore.from_strings(
            "Journal D",
            "1234-5679",
            "N/A",
            "Mathematics",
            "SCIE",
            "0.25",
            "NA",
            0,
            category=None,
        ),
    )

    with ArticleInfluenceScoreDatabase(dbfile) as db:
        db.insert(year, scores)

    with ArticleInfluenceScoreDatabase(dbfile) as db:
        # lookup by ISSN
        result = db.find_by_issn("0960-7692", year)
        assert result is not None
        assert result.issn == ISSN.from_string("0960-7692")
        assert result.eissn is None
        assert result.citation_index == CitationIndex.SCIE
        assert result.quartile is Quartile.Q1
        assert result.position == 1
        assert result.category is JournalCategory.S
        assert result.score == pytest.approx(2.207)

        # lookup by eISSN
        result = db.find_by_issn("1578-4126", year)
        assert result is not None
        assert result.issn == ISSN.from_string("0210-3702")
        assert result.eissn == ISSN.from_string("1578-4126")
        assert result.category is JournalCategory.C

        result = db.find_by_issn("1234-5679", year)
        assert result is not None
        assert result.quartile is Quartile.NA
        assert result.category is None

        assert db.find_category("2054-4251", year) is JournalCategory.A
        score_year = db.max_score_by_issn("0960-7692", window=(year, year + 1))
        assert score_year is not None
        assert score_year[0] == pytest.approx(2.207)
        assert score_year[1] == year
        assert db.find_by_issn("9999-9994", year) is None

        with pytest.raises(ValueError, match="valid ISSN"):
            db.find_by_issn("1234-567X", year)

        # NOTE: enum names are stored as text, category as an integer
        assert db.conn is not None
        row = db.conn.execute(
            "SELECT quartile, category FROM article_influence_scores "
            "WHERE issn = ? AND year = ?",
            ("0960-7692", year),
        ).fetchone()
        assert row == ("Q1", 4)


# }}}


# {{{ test_article_influence_score_database_best_quartile


def test_article_influence_score_database_best_quartile(
    tmp_path: pathlib.Path,
) -> None:
    from uvt_scholarly.scores import Quartile
    from uvt_scholarly.uefiscdi.ais import (
        ArticleInfluenceScore,
        ArticleInfluenceScoreDatabase,
    )

    dbfile = tmp_path / "uvt-scholarly-AIS.sqlite"
    window = (2021, 2026)

    def make_score(year: int, issn: str, quartile: Quartile) -> ArticleInfluenceScore:
        return ArticleInfluenceScore.from_strings(
            "Journal",
            issn,
            "N/A",
            "Mathematics",
            "SCIE",
            "1.0",
            quartile.name,
            1,
        )

    with ArticleInfluenceScoreDatabase(dbfile) as db:
        # Outside the five-year window: should be ignored even though it is Q1.
        db.insert(
            window[0] - 1,
            [make_score(window[0] - 1, "0960-7692", Quartile.Q1)],
        )
        # Oldest included year.
        db.insert(
            window[0],
            [make_score(window[0], "0960-7692", Quartile.Q3)],
        )
        # Latest included year.
        db.insert(
            window[1] - 1,
            [make_score(window[1] - 1, "0960-7692", Quartile.Q2)],
        )
        # Just after the window: should also be ignored.
        db.insert(
            window[1],
            [make_score(window[1], "2054-4251", Quartile.Q1)],
        )

        # Same quartile in multiple years: the earliest year should be returned.
        db.insert(
            window[0],
            [make_score(window[0], "0210-3702", Quartile.Q2)],
        )
        db.insert(
            window[1] - 1,
            [make_score(window[1] - 1, "0210-3702", Quartile.Q2)],
        )

        # A journal that only appears outside the window.
        db.insert(
            window[0] - 1,
            [make_score(window[0] - 1, "1234-5679", Quartile.Q1)],
        )

        assert db.available_years() == {
            window[0] - 1,
            window[0],
            window[1] - 1,
            window[1],
        }

    with ArticleInfluenceScoreDatabase(dbfile) as db:
        assert db.find_best_quartile_by_issn("0960-7692", window=window) == (
            Quartile.Q2,
            window[1] - 1,
        )
        assert db.find_best_quartile_by_issn("0210-3702", window=window) == (
            Quartile.Q2,
            window[0],
        )
        assert db.find_best_quartile_by_issn("1234-5679", window=window) is None
        assert db.find_best_quartile_by_issn("2054-4251", window=window) is None


# }}}


# {{{ test_missing_issn


def test_missing_issn() -> None:
    from uvt_scholarly.identifiers import ISSN
    from uvt_scholarly.uefiscdi.ais import ArticleInfluenceScore
    from uvt_scholarly.uefiscdi.rif import RelativeImpactFactor

    # NOTE: this is one of the [AIS|RIS|RIF]_MISSING_ISSN journals
    journal = "Infancia y Aprendizaje"
    want_issn = ISSN.from_string("0210-3702")
    want_eissn = ISSN.from_string("1578-4126")

    for issn, eissn in (
        ("N/A", "N/A"),
        ("0210-3702", "N/A"),
        ("N/A", "1578-4126"),
    ):
        ais = ArticleInfluenceScore.from_strings(
            journal,
            issn,
            eissn,
            "Psychology, Developmental",
            "SSCI",
            "0.375",
            "Q4",
            1,
        )
        assert ais.issn == want_issn
        assert ais.eissn == want_eissn

        rif = RelativeImpactFactor.from_strings(journal, issn, eissn, "0.375")
        assert rif.issn == want_issn
        assert rif.eissn == want_eissn

    unknown = ArticleInfluenceScore.from_strings(
        "Unknown Journal",
        "N/A",
        "N/A",
        "Mathematics",
        "SCIE",
        "1.0",
        "Q1",
        1,
    )
    assert unknown.issn is None
    assert unknown.eissn is None


# }}}


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        exec(sys.argv[1])
    else:
        pytest.main([__file__])
