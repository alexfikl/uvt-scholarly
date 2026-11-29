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
from uvt_scholarly.scores import JournalScore, add_journal_scores
from uvt_scholarly.uefiscdi.common import Database, Score

log = make_logger(__name__)
DATADIR = pathlib.Path(__file__).parent / "data"
TMPDIR = pathlib.Path(tempfile.gettempdir())

# {{{ FakeDatabase


class FakeDatabase(Database[Score]):
    def __init__(self, filename: pathlib.Path, *, value: float | None = None) -> None:
        super().__init__(filename)
        self.value = value
        self.calls: list[tuple[str | ISSN, int]] = []

    def max_score_by_issn(self, text: str | ISSN, past: int = 5) -> float | None:
        self.calls.append((text, past))
        return self.value


class FakeRISDatabase(FakeDatabase):
    score_type: ClassVar[JournalScore] = JournalScore.RIS


class FakeRIFDatabase(FakeDatabase):
    score_type: ClassVar[JournalScore] = JournalScore.RIF


def make_fake_publication(
    *,
    issn: str | None = "1234-5679",
    eissn: str | None = None,
    scores: dict[JournalScore, float] | None = None,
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
        year=2025,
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
    pub = make_fake_publication(scores={JournalScore.AIS: 1.0})
    ris_db = FakeRISDatabase(filename, value=2.5)
    rif_db = FakeRIFDatabase(filename, value=4.5)

    # add a score while preserving existing scores
    (pub_with_ris,) = add_journal_scores((pub,), ris_db, past=3)
    assert pub_with_ris.journal.scores == {
        JournalScore.AIS: 1.0,
        JournalScore.RIS: 2.5,
    }
    assert ris_db.calls == [(pub.journal.issn, 3)]

    # successive calls accumulate scores
    (pub_with_rif,) = add_journal_scores((pub_with_ris,), rif_db)
    assert pub_with_rif.journal.scores == {
        JournalScore.AIS: 1.0,
        JournalScore.RIS: 2.5,
        JournalScore.RIF: 4.5,
    }
    assert rif_db.calls == [(pub.journal.issn, 5)]

    # existing scores are not overwritten unless forced
    (pub_again,) = add_journal_scores((pub_with_rif,), ris_db)
    assert pub_again.journal.scores == pub_with_rif.journal.scores
    assert len(ris_db.calls) == 1

    ris_db.value = 9.5
    (pub_forced,) = add_journal_scores((pub_with_rif,), ris_db, force=True)
    assert pub_forced.journal.scores[JournalScore.RIS] == pytest.approx(9.5)
    assert len(ris_db.calls) == 2

    # fall back to the eISSN
    pub_eissn = make_fake_publication(issn=None, eissn="1234-5679")
    eissn_db = FakeRISDatabase(filename, value=3.5)
    (pub_eissn_result,) = add_journal_scores((pub_eissn,), eissn_db)
    assert pub_eissn_result.journal.scores == {JournalScore.RIS: 3.5}
    assert eissn_db.calls == [(pub_eissn.journal.eissn, 5)]

    # publications without an ISSN are left unchanged
    pub_no_issn = make_fake_publication(issn=None, eissn=None)
    no_issn_db = FakeRISDatabase(filename, value=1.0)
    assert add_journal_scores((pub_no_issn,), no_issn_db) == (pub_no_issn,)
    assert no_issn_db.calls == []

    # publications missing from the database are left unchanged
    pub_missing = make_fake_publication()
    missing_db = FakeRISDatabase(filename, value=None)
    (pub_missing_result,) = add_journal_scores((pub_missing,), missing_db)
    assert pub_missing_result.journal.scores == {}
    assert missing_db.calls == [(pub_missing.journal.issn, 5)]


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
        publications = add_journal_scores(publications, db)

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
