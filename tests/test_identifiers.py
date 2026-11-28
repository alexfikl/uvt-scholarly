# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import pytest

from uvt_scholarly.logging import make_logger

log = make_logger(__name__)


# {{{ test_issn

TEST_ISSN_VALID = (
    "0378-5955",
    "0028-0836",
    "0036-8075",
    "0006-808X",
    "0006-808x",  # lowercase is fine
    "0016-7568",
    "0022-1694",
    "0044-7447",
    "0264-9381",
    "0950-9232",
    "1234-5679",
)

TEST_ISSN_INVALID = (
    "0378-5954",
    "0028-0837",
    "0036-8074",
    "0006-8081",
    "1234-5678",
    "1234-567X",
    "123-45678",
    "12345-678",
    "ABCD-1234",
    "12345678",
)


def test_issn() -> None:
    from uvt_scholarly.identifiers import ISSN

    for value in TEST_ISSN_VALID:
        issn = ISSN.from_string(value)
        assert issn.is_valid
        assert str(issn) == value.upper()

    for value in TEST_ISSN_INVALID:
        try:
            issn = ISSN.from_string(value)
            is_valid = issn.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value

    with pytest.raises(ValueError, match="missing dash"):
        ISSN.from_string("123456789")

    with pytest.raises(ValueError, match="invalid ISSN length"):
        ISSN.from_string("1234-123")

    with pytest.raises(ValueError, match="invalid ISSN part size"):
        ISSN.from_string("123-A123A")


# }}}


# {{{ test_doi

TEST_DOI_VALID = (
    "10.1000/182",
    "10.10001/182",
    "10.1000/xyz123",
    "10.1016/j.cell.2019.05.001",
    "10.1038/nphys1170",
    "10.1126/science.169.3946.635",
    "10.1093/mind/LIX.236.433",
    "10.1007/s00134-020-06050-2",
    "10.1145/3375637.3392412",
    "10.1371/journal.pone.0152612",
    "10.1080/02626667.2018.1560449",
    "10.1000/<>?",
    "10.1000//1234",
)

TEST_DOI_INVALID = (
    "11.1000/182",
    "10.abc/12345",
    "10.1000",
    "10.1000\182",
    "10.1000/",
    "10./12345",
    "10.1000/white space",
    "10.1000/a\x81b",  # C1 control character
    "10.1000/a\x9fb",  # C1 control character
    "10.1234567890/abc",  # registrant is too long
)


def test_doi() -> None:
    # ruff:ignore[import-private-name]
    from uvt_scholarly.identifiers import DOI, _lowercase_ascii

    for value in TEST_DOI_VALID:
        doi = DOI.from_string(value)
        assert str(doi) == _lowercase_ascii(value)
        assert doi.display() == f"doi:{_lowercase_ascii(value)}"

    for value in TEST_DOI_INVALID:
        try:
            doi = DOI.from_string(value)
            is_valid = doi.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value

    with pytest.raises(ValueError, match="prefix/suffix"):
        DOI.from_string("10.1000")

    with pytest.raises(ValueError, match="prefix must have a form"):
        DOI.from_string("101000/12345")

    with pytest.raises(ValueError, match="prefix must have a form"):
        DOI.from_string("11.1000/12345")

    with pytest.raises(ValueError, match="prefix must have a form"):
        DOI.from_string("10.1A000/12345")

    doi = DOI.from_string("10.1000/<>?")
    assert doi.url == "https://doi.org/10.1000/%3C%3E%3F"


def test_doi_url() -> None:
    from uvt_scholarly.identifiers import DOI

    # NOTE: forward slashes are allowed in the suffix and are not encoded
    doi = DOI.from_string("10.1000/foo/bar")
    assert doi.url == "https://doi.org/10.1000/foo/bar"

    # NOTE: a literal percent sign is encoded again, so this is a different
    # DOI name from `10.1000/a b`, which is not accepted
    doi = DOI.from_string("10.1000/a%20b")
    assert doi.url == "https://doi.org/10.1000/a%2520b"

    # NOTE: non-ASCII characters are percent-encoded as UTF-8
    doi = DOI.from_string("10.1000/é")
    assert doi.url == "https://doi.org/10.1000/%C3%A9"


# }}}


# {{{ test_researcherid

TEST_RESEARCHERID_VALID = (
    "A-1234-2008",
    "B-9876-2012",
    "Z-0001-2015",
    "AB-4321-2019",
    "XY-8080-2020",
    "IWL-8088-2023",
    "QRS-1000-2010",
    "T-5555-2018",
    "MN-2468-2016",
    "KLM-9999-2024",
)

TEST_RESEARCHERID_INVALID = (
    "A-123-2019",
    "A-12345-2019",
    "A-1234-1999",
    "A1234-2019",
    "A-1234-19",
    "A-1234-201X",
    "12-1234-2019",
    "A--1234-2019",
)


def test_researcherid() -> None:
    from uvt_scholarly.identifiers import ResearcherID

    for value in TEST_RESEARCHERID_VALID:
        rid = ResearcherID.from_string(value)
        assert str(rid) == value

    for value in TEST_RESEARCHERID_INVALID:
        try:
            doi = ResearcherID.from_string(value)
            is_valid = doi.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value

    with pytest.raises(ValueError, match="no dash"):
        ResearcherID.from_string("A00002009")

    with pytest.raises(ValueError, match="incorrect parts"):
        ResearcherID.from_string("A-2009")

    with pytest.raises(ValueError, match="incorrect part size"):
        ResearcherID.from_string("A-203-2009")


# }}}


# {{{ test_orcid

TEST_ORCID_VALID = (
    "0000-0002-1825-0097",
    "0000-0001-5109-3700",
    "0000-0002-1694-233X",
    "0000-0003-1419-2405",
    "0000-0002-9079-593X",
    "0000-0001-5000-0007",  # lower bound of the first ISNI range
    "0000-0002-0000-0015",
    "0000-0003-0000-0006",
    "0000-0001-9999-9991",
    "0000-0003-5000-0001",  # upper bound of the first ISNI range
    "0009-0000-0000-0009",  # in the second ISNI range
)

TEST_ORCID_INVALID = (
    # invalid checksums
    "0000-0002-1825-0098",
    "0000-0001-5109-3701",
    "0000-0002-1694-2339",
    "0000-0003-1419-2400",
    "0000-0001-0000-0000",
    "0000-0002-1825-009x",
    # valid checksums, but outside of the ISNI ranges assigned to ORCID
    "0000-0000-0000-0001",
    "0000-0001-0000-0007",
    "0000-0001-2345-6789",
    # invalid format
    "0000-0002-1825-009",
    "0000-0002-1825-00977",
    "0000-0002-1825-00A7",
    "0000000218250097",
)


def test_orcid() -> None:
    from uvt_scholarly.identifiers import ORCiD

    for value in TEST_ORCID_VALID:
        orcid = ORCiD.from_string(value)
        assert str(orcid) == value

    for value in TEST_ORCID_INVALID:
        try:
            orcid = ORCiD.from_string(value)
            is_valid = orcid.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value

    with pytest.raises(ValueError, match="no dash"):
        ORCiD.from_string("0000000100000000")

    with pytest.raises(ValueError, match="incorrect parts"):
        ORCiD.from_string("0000-0001-0000")

    with pytest.raises(ValueError, match="incorrect part sizes"):
        ORCiD.from_string("0000-0001-0000-000")

    # check case insensitive
    orcid = ORCiD.from_string("0000-0002-1694-233x")
    assert orcid.is_valid


def test_orcid_url() -> None:
    from uvt_scholarly.identifiers import ORCiD

    for value in (
        "https://orcid.org/0000-0002-1825-0097",
        "http://orcid.org/0000-0002-1825-0097",
        "HTTPS://ORCID.ORG/0000-0002-1825-0097",
        "  https://orcid.org/0000-0002-1825-0097  ",
    ):
        orcid = ORCiD.from_string(value)
        assert str(orcid) == "0000-0002-1825-0097", value
        assert orcid.is_valid, value

    with pytest.raises(ValueError, match="incorrect part sizes"):
        ORCiD.from_string("https://example.com/0000-0002-1825-0097")


# }}}


# {{{ test_arxiv

TEST_MODERN_ARXIV_VALID = (
    "0704.0001",  # First ever new-style ID (April 2007)
    "0709.4123",  # 4-digit sequence
    "1001.4538",  # 4-digit sequence
    "1501.00001",  # First 5-digit sequence (January 2015)
    "1507.04356",  # 5-digit sequence
    "2301.00001",  # Leading zeros in sequence
    "2312.99999",  # Max month, large sequence
    "2403.12345",  # Typical recent ID
    "0704.0001v1",  # Version 1 suffix
    "2301.12345v2",  # Version 2 suffix
    "2210.07032v14",  # High version number
)

TEST_MODERN_ARXIV_INVALID = (
    "0701.1234",  # Modern IDs start from 0704
    "0704.0000",  # Sequence numbers start at 0001
    "1501.00000",  # Sequence numbers start at 00001
    "2300.1234",  # Month 00 is not valid
    "2313.1234",  # Month 13 is not valid
    "1001.45381",  # 5-digit sequence in a 4-digit year
    "1507.0435",  # 4-digit sequence in a 5-digit year
    "2301.123",  # Sequence number too short (only 3 digits; minimum is 4)
    "2301.123456",  # Sequence number too long (6 digits; maximum is 5)
    "230112345",  # Missing the . separator
    "2301.1234v0",  # Version 0 is not valid (must be >= 1)
    "2301.12345v",  # Version suffix has no number
    "2301.1234v1.5",  # Version is not an integer
    "abcd.1234",  # Non-numeric YYMM field
    "2301.abcd",  # Non-numeric sequence field
)

TEST_LEGACY_ARXIV_VALID = (
    "hep-th/9107001",  # First valid month (July 1991)
    "hep-th/9210001",  # Early hep-th paper, 3-digit sequence
    "math/0309136",  # Math archive, no subcategory
    "cond-mat/9901001",  # Condensed matter
    "quant-ph/0601001",  # Quantum physics (no subcategory ever used)
    "hep-ph/0512001",  # Hep phenomenology
    "cs/0401001",  # CS archive, no subcategory
    "math.AG/0101001",  # Math with algebraic geometry subcategory
    "cond-mat.str-el/0601001",  # Cond-mat with strongly-correlated subcategory
    "astro-ph/9912001",  # Astrophysics
    "gr-qc/0401001",  # General relativity & quantum cosmology
)

TEST_LEGACY_ARXIV_INVALID = (
    "hep-th/9106001",  # Scheme starts in July 1991
    "hep-th/9200001",  # Month 00 is not valid
    "hep-th/9210000",  # Sequence numbers start at 001
    "hep-th/9213001",  # Month 13 is not valid
    # "hep/9210001",  # hep alone is not a valid archive name
    "hep-th/921001",  # Sequence number too short (2 digits after YYMM)
    "9210001",  # Missing archive prefix entirely
    "hep-th/9210",  # Missing sequence number
    "hep-th/9210001v0",  # Version 0 is not valid (must be >= 1)
    "math.123/0101001",  # Subcategory must not be numeric
    "hep_th/9210001",  # Underscore instead of hyphen in archive name
    "hep-th/9210001v",  # version suffix has no number
)


@pytest.mark.parametrize(
    ("valid_ids", "invalid_ids"),
    [
        (TEST_MODERN_ARXIV_VALID, TEST_MODERN_ARXIV_INVALID),
        (TEST_LEGACY_ARXIV_VALID, TEST_LEGACY_ARXIV_INVALID),
    ],
)
def test_arxiv(valid_ids: tuple[str, ...], invalid_ids: tuple[str, ...]) -> None:
    from uvt_scholarly.identifiers import LegacyArXiv, ModernArXiv, arXiv

    for value in valid_ids:
        arxivid = arXiv.from_string(value)
        assert arxivid.is_valid, value
        assert str(arxivid) == value

        arxivid = arXiv.from_string(f"arXiv:{value}")
        assert arxivid.is_valid, value
        assert str(arxivid) == value

        if arxivid.archive is None:
            assert isinstance(arxivid, ModernArXiv)
        else:
            assert isinstance(arxivid, LegacyArXiv)

    for value in invalid_ids:
        try:
            arxivid = arXiv.from_string(value)
            is_valid = arxivid.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value


def test_legacy_arxiv_normalization() -> None:
    from uvt_scholarly.identifiers import LegacyArXiv, arXiv

    # NOTE: archive names are lowercased whether or not a subject class is present.
    # NOTE: subject classes are left as given, since their case varies (e.g.
    # `math.AG` is uppercase, but `cond-mat.str-el` is lowercase).
    for value, archive, subjectclass in (
        ("Math/0309136", "math", None),
        ("MATH.AG/0101001", "math", "AG"),
        ("cond-mat.str-el/0601001", "cond-mat", "str-el"),
    ):
        arxivid = arXiv.from_string(value)
        assert isinstance(arxivid, LegacyArXiv)
        assert arxivid.archive == archive, value
        assert arxivid.subjectclass == subjectclass, value
        assert arxivid.is_valid, value


# }}}


# {{{ test_isbn10

TEST_ISBN10_VALID = (
    "0306406152",
    "0198534531",
    "9992158107",
    "123456789X",
    "0000000000",
    "0471958697",
    "0201633612",
    "0521406498",
    "0804428352",
    "059104885X",
)

TEST_ISBN10_INVALID = (
    "030406153",
    # invalid checksums
    "0306406153",
    "0198534532",
    "9992158108",
    "1234567891",
    "0000000001",
    "0471958698",
    "0201633613",
    "0521406499",
    "0804428353",
    "0591048859",
)


def test_isbn10() -> None:
    from uvt_scholarly.identifiers import ISBN10

    for value in TEST_ISBN10_VALID:
        isbn = ISBN10.from_string(value)
        assert isbn.is_valid, value
        assert str(isbn) == value

        isbn13 = isbn.to_isbn13()
        assert isbn13.is_valid
        assert isbn == isbn13.to_isbn10()

    for value in TEST_ISBN10_INVALID:
        try:
            isbn = ISBN10.from_string(value)
            is_valid = isbn.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value


# }}}


# {{{ test_isbn13

TEST_ISBN13_VALID = (
    # converts to ISBN10
    "9781000000009",
    "9789876543217",
    "9781111111113",
    "9785555555557",
    "9782468135791",
    # does not convert to ISBN10
    "9791234567896",
    "9798765432105",
    "9791111111112",
    "9792468135790",
    "9795555555556",
)

TEST_ISBN13_INVALID = (
    # incorrect checksums
    "9781000000008",
    "9789876543218",
    "9781111111114",
    "9785555555558",
    "9782468135792",
    "9791234567897",
    "9798765432106",
    "9791111111113",
    "9792468135791",
    "9795555555557",
    # others
    "9775555555557",  # incorrect prefix
    "979111111113",  # incorrect length
)


def test_isbn13() -> None:
    from uvt_scholarly.identifiers import ISBN13

    for value in TEST_ISBN13_VALID:
        isbn = ISBN13.from_string(value)
        assert isbn.is_valid, value
        assert str(isbn) == value

        if value.startswith("978"):
            isbn10 = isbn.to_isbn10()
            assert isbn10.is_valid
            assert isbn10.to_isbn13() == isbn

    for value in TEST_ISBN13_INVALID:
        try:
            isbn = ISBN13.from_string(value)
            is_valid = isbn.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value

    # NOTE: an invalid ISBN-10 must not be silently repaired into a valid ISBN-13
    with pytest.raises(ValueError, match="invalid ISBN10"):
        ISBN13.from_string("0306406153")


# }}}


# {{{ test_isbn_normalization


def test_isbn_normalization() -> None:
    from uvt_scholarly.identifiers import ISBN10, ISBN13

    # NOTE: ISBNs are commonly presented with spaces and hyphens (e.g. as
    # printed on the book), which are ignored during parsing
    for value in (
        "0 306 40615 2",
        " 0-306-40615-2 ",
        "0306406152",
    ):
        isbn10 = ISBN10.from_string(value)
        assert isbn10.is_valid, value
        assert str(isbn10) == "0306406152", value

    for value in (
        "978 0 306 40615 7",
        "978-0-306-40615-7",
        " 9780306406157 ",
    ):
        isbn13 = ISBN13.from_string(value)
        assert isbn13.is_valid, value
        assert str(isbn13) == "9780306406157", value


# }}}


# {{{ test_scopusid

TEST_SCOPUSID_VALID = (
    "7004212771",
    "6602195159",
    "57195564482",
)

TEST_SCOPUSID_INVALID = (
    "",
    "abc",
    "12a34",
    "12 34",
    "-123",
    "12.34",
    "\u0661\u0662\u0663",  # non-ASCII digits
)


def test_scopusid() -> None:
    from uvt_scholarly.identifiers import ScopusID

    for value in TEST_SCOPUSID_VALID:
        sid = ScopusID.from_string(value)
        assert sid.is_valid, value
        assert str(sid) == value

    for value in TEST_SCOPUSID_INVALID:
        try:
            sid = ScopusID.from_string(value)
            is_valid = sid.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value

    # NOTE: surrounding whitespace is stripped
    sid = ScopusID.from_string("  7004212771  ")
    assert str(sid) == "7004212771"
    assert sid.is_valid

    # NOTE: directly constructed values are also validated
    assert ScopusID("7004212771").is_valid
    assert not ScopusID("12a34").is_valid

    with pytest.raises(ValueError, match="numeric"):
        ScopusID.from_string("abc")


# }}}


# {{{ test_scopus_eid

TEST_SCOPUS_EID_VALID = (
    "2-s2.0-85012345678",
    "2-s2.0-1234567890",
)

TEST_SCOPUS_EID_INVALID = (
    "",
    "85012345678",
    "2-s2.0-",
    "2-s2.0-85012a45678",
    "2-s2.1-85012345678",
    "2-s2.0-850-123",  # extra dash makes the prefix invalid
)


def test_scopus_eid() -> None:
    from uvt_scholarly.identifiers import ScopusElectronicID

    for value in TEST_SCOPUS_EID_VALID:
        eid = ScopusElectronicID.from_string(value)
        assert eid.is_valid, value
        assert str(eid) == value

    for value in TEST_SCOPUS_EID_INVALID:
        try:
            eid = ScopusElectronicID.from_string(value)
            is_valid = eid.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value

    # NOTE: the prefix is normalized to lowercase
    eid = ScopusElectronicID.from_string("2-S2.0-85012345678")
    assert str(eid) == "2-s2.0-85012345678"
    assert eid.is_valid

    # NOTE: surrounding whitespace is stripped
    eid = ScopusElectronicID.from_string("  2-s2.0-85012345678  ")
    assert str(eid) == "2-s2.0-85012345678"
    assert eid.is_valid

    # NOTE: directly constructed values are also validated
    assert ScopusElectronicID("2-s2.0", "85012345678").is_valid
    assert not ScopusElectronicID("2-s2.0", "85012a45678").is_valid
    assert not ScopusElectronicID("2-s2.1", "85012345678").is_valid

    with pytest.raises(ValueError, match="invalid format"):
        ScopusElectronicID.from_string("85012345678")


# }}}


# {{{ test_googlescholar

TEST_GOOGLESCHOLAR_VALID = (
    "EmD_lTEAAAAJ",
    "_cMw1IUAAAAJ",
    "Smr99uEAAAAJ",
    "jN9Y3q0AAAAJ",
    "abc-def-1234",
)

TEST_GOOGLESCHOLAR_INVALID = (
    "",
    "EmD lTEAAAAJ",
    "EmD.lTEAAAAJ",
    "EmD/lTEAAAAJ",
    "EmD*lTEAAAAJ",
    "EmD_lTEAAAAJ\u00e9",  # non-ASCII
)


def test_googlescholar() -> None:
    from uvt_scholarly.identifiers import GoogleScholarID

    for value in TEST_GOOGLESCHOLAR_VALID:
        gsid = GoogleScholarID.from_string(value)
        assert gsid.is_valid, value
        assert str(gsid) == value

    for value in TEST_GOOGLESCHOLAR_INVALID:
        try:
            gsid = GoogleScholarID.from_string(value)
            is_valid = gsid.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value

    # NOTE: surrounding whitespace is stripped
    gsid = GoogleScholarID.from_string("  EmD_lTEAAAAJ  ")
    assert str(gsid) == "EmD_lTEAAAAJ"
    assert gsid.is_valid

    # NOTE: directly constructed values are also validated
    assert GoogleScholarID("EmD_lTEAAAAJ").is_valid
    assert not GoogleScholarID("EmD.lTEAAAAJ").is_valid

    with pytest.raises(ValueError, match="alphanumeric"):
        GoogleScholarID.from_string("EmD.lTEAAAAJ")


# }}}


# {{{ test_pmid

TEST_PMID_VALID = (
    "1",
    "31452104",
    "12345678",
)

TEST_PMID_INVALID = (
    "",
    "  ",
    "0",
    "01234567",
    "123456789",
    "1234a678",
    "-123",
)


def test_pmid() -> None:
    from uvt_scholarly.identifiers import PMID

    for value in TEST_PMID_VALID:
        pmid = PMID.from_string(value)
        assert pmid.is_valid, value
        assert str(pmid) == value

    for value in TEST_PMID_INVALID:
        try:
            pmid = PMID.from_string(value)
            is_valid = pmid.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value

    # NOTE: surrounding whitespace is stripped
    pmid = PMID.from_string("  31452104  ")
    assert str(pmid) == "31452104"
    assert pmid.is_valid

    # NOTE: directly constructed values are also validated
    assert PMID("31452104").is_valid
    assert not PMID("01234567").is_valid
    assert not PMID("123456789").is_valid
    assert not PMID("").is_valid

    with pytest.raises(ValueError, match="length"):
        PMID.from_string("123456789")

    with pytest.raises(ValueError, match="leading zero"):
        PMID.from_string("01234567")


# }}}


# {{{ test_pmcid

TEST_PMCID_VALID = (
    "PMC1234567",
    "1234567",
    "PMC1234567.1",
    "1234567.2",
)

TEST_PMCID_INVALID = (
    "",
    "PMC",
    "PMCabc",
    "PMC1234567.",
    "PMC1234567.a",
    "PMC-1234567",
    "PMC1234567.1.2",
)


def test_pmcid() -> None:
    from uvt_scholarly.identifiers import PMCID

    for value in TEST_PMCID_VALID:
        pmcid = PMCID.from_string(value)
        assert pmcid.is_valid, value

        # NOTE: the canonical PMC prefix is always added
        expected = value if value.startswith("PMC") else f"PMC{value}"
        assert str(pmcid) == expected

    for value in TEST_PMCID_INVALID:
        try:
            pmcid = PMCID.from_string(value)
            is_valid = pmcid.is_valid
        except ValueError:
            is_valid = False

        assert not is_valid, value

    # NOTE: surrounding whitespace is stripped
    pmcid = PMCID.from_string("  PMC1234567.1  ")
    assert str(pmcid) == "PMC1234567.1"
    assert pmcid.is_valid

    # NOTE: the version is part of the string representation
    assert str(PMCID("1234567", None)) == "PMC1234567"
    assert str(PMCID("1234567", "2")) == "PMC1234567.2"

    # NOTE: directly constructed values are also validated
    assert PMCID("1234567", None).is_valid
    assert PMCID("1234567", "2").is_valid
    assert not PMCID("1234567", "").is_valid
    assert not PMCID("1234567", "a").is_valid
    assert not PMCID("", None).is_valid

    with pytest.raises(ValueError, match="numeric"):
        PMCID.from_string("PMCabc")

    with pytest.raises(ValueError, match="integer version"):
        PMCID.from_string("PMC1234567.a")


# }}}

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        exec(sys.argv[1])
    else:
        pytest.main([__file__])
