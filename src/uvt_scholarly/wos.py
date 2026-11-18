# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import enum
import re
from typing import TYPE_CHECKING

from uvt_scholarly.identifiers import DOI, ISBN10, ISBN13, ISSN, ORCiD, ResearcherID
from uvt_scholarly.logging import make_logger
from uvt_scholarly.publication import (
    Author,
    Category,
    CitedPublication,
    DocumentType,
    JournalCategory,
    Pages,
    Publication,
    ScoreType,
)

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Sequence

    from bibtexparser.model import Field

log = make_logger(__name__)

# {{{ Field Tags

WOS_FIELD_TAGS = {
    "AB": "Abstract",
    "AF": "Author Full Name",
    "AR": "Article Number",
    "AU": "Authors",
    "BA": "Book Authors",  # spell: disable
    "BE": "Editors",
    "BF": "Book Authors Full Name",
    "BN": "International Standard Book Number (ISBN)",
    "BP": "Beginning Page",
    "BS": "Book Series Subtitle",
    "C1": "Author Address",
    "CA": "Group Authors",
    "CL": "Conference Location",
    "CR": "Cited References",
    "CT": "Conference Title",
    "CY": "Conference Date",
    "D2": "Book Digital Object Identifier (DOI)",
    "DE": "Author Keywords",
    "DI": "Digital Object Identifier (DOI)",
    "DT": "Document Type",
    "EF": "End of File",
    "EI": "Electronic International Standard Serial Number (eISSN)",
    "EM": "E-mail Address",
    "EP": "Ending Page",
    "ER": "End of Record",
    "FN": "File Name",
    "FU": "Funding Agency and Grant Number",
    "FX": "Funding Text",
    "GA": "Document Delivery Number",
    "GP": "Book Group Authors",
    "HO": "Conference Host",
    "ID": "Keywords Plus®",
    "IS": "Issue",
    "J9": "29-Character Source Abbreviation",
    "JI": "ISO Source Abbreviation",
    "LA": "Language",
    "MA": "Meeting Abstract",
    "NR": "Cited Reference Count",
    "OI": "ORCID Identifier (Open Researcher and Contributor ID)",
    "P2": "Chapter Count (Book Citation Index)",
    "PA": "Publisher Address",
    "PD": "Publication Date",
    "PG": "Page Count",
    "PI": "Publisher City",
    "PM": "PubMed ID",
    "PN": "Part Number",  # spell: disable
    "PT": "Publication Type (J=Journal; B=Book; S=Series; P=Patent)",
    "PU": "Publisher",
    "PY": "Year Published",
    "RI": "ResearcherID Number",
    "RP": "Reprint Address",
    "SC": "Research Areas",
    "SE": "Book Series Title",
    "SI": "Special Issue",
    "SN": "International Standard Serial Number (ISSN)",
    "SO": "Publication Name",
    "SP": "Conference Sponsors",
    "SU": "Supplement",
    "TC": "Web of Science Core Collection Times Cited Count",
    "TI": "Document Title",
    "U1": "Usage Count (Last 180 Days)",
    "U2": "Usage Count (Since 2013)",
    "UT": "Accession Number",
    "VL": "Volume",
    "VR": "Version Number",
    "WC": "Web of Science Categories",
    "Z9": "Total Times Cited Count",
}
"""A list of fields present in the *Tab delimited files* exported by Web of
Science (see the [official list of field tags](https://support.clarivate.com/ScientificandAcademicResearch/s/article/Web-of-Science-Core-Collection-List-of-field-tags-in-output)).
"""

# }}}

# {{{ publication type


@enum.unique
class PublicationType(enum.Enum):
    """Supported types of publications for the Web of Science exports."""

    Book = enum.auto()
    """A standard book type."""
    Conference = enum.auto()
    """A conference proceeding publication type."""
    Journal = enum.auto()
    """A standard journal article type."""
    Patent = enum.auto()
    """A publication of type patent."""
    Preprint = enum.auto()
    """A preprint of a journal publication."""
    Series = enum.auto()
    """A series of publications, e.g. book series or proceedings."""


PUBLICATION_TYPE = {
    "B": PublicationType.Book,
    "J": PublicationType.Journal,
    "P": PublicationType.Patent,
    "S": PublicationType.Series,
    # NOTE: Not mentioned in documentation?
    "C": PublicationType.Conference,
}
"""Initial of the publication type (as used in the Web of Science exported files)
to a [PublicationType][].
"""

# }}}

# {{{ document type

DOCUMENT_TYPE = {
    "Art Exhibit Review": DocumentType.Review,
    "Article": DocumentType.Article,
    "Bibliography": DocumentType.Other,
    "Biographical-Item": DocumentType.Other,
    "Book Chapter": DocumentType.BookChapter,
    "Book Review": DocumentType.Review,
    "Book": DocumentType.Book,
    "Correction": DocumentType.Other,
    "Dance Performance Review": DocumentType.Review,
    "Data Paper": DocumentType.Dataset,
    "Database Review": DocumentType.Review,
    "Early Access": DocumentType.Article,
    "Editorial Material": DocumentType.Other,
    "Excerpt": DocumentType.Other,
    "Expression of Concern": DocumentType.Other,
    "Fiction, Creative Prose": DocumentType.Other,
    "Film Review": DocumentType.Review,
    "Hardware Review": DocumentType.Review,
    "Item Withdrawal": DocumentType.Other,
    "Letter": DocumentType.Other,
    "Meeting Abstract": DocumentType.Report,
    "Meeting Summary": DocumentType.Report,
    "Meeting": DocumentType.Other,
    "Music Performance Review": DocumentType.Review,
    "Music Score Review": DocumentType.Review,
    "Music Score": DocumentType.Other,
    "News Item": DocumentType.Other,
    "Poetry": DocumentType.Other,
    "Proceedings Paper": DocumentType.ProceedingsPaper,
    "Publication with Expression of Concern": DocumentType.Other,
    "Record Review": DocumentType.Review,
    "Reprint": DocumentType.Article,
    "Retracted Publication": DocumentType.Article,
    "Retraction": DocumentType.Other,
    "Review": DocumentType.Review,
    "Script": DocumentType.Other,
    "Software Review": DocumentType.Review,
    "TV Review, Radio Review": DocumentType.Review,
    "Theater Review": DocumentType.Review,
    "Withdrawn Publication": DocumentType.Article,
    # NOTE: These are no longer used
    "Abstract of Published Item": DocumentType.Other,
    "Chronology": DocumentType.Review,
    "Discussion": DocumentType.Report,
    "Item About an Individual": DocumentType.Review,
    "Note": DocumentType.Other,
    "TV Review, Radio Review, Video Review": DocumentType.Review,
}
"""A list of known Web of Science
[document types](https://support.clarivate.com/ScientificandAcademicResearch/s/article/Web-of-Science-Core-Collection-Document-Type-Descriptions)
to our own [uvt_scholarly.publication.DocumentType][].
"""

# }}}

# {{{ import csv

CSV_REQUIRED_COLUMNS = {
    "AF",  # Authors
    "DI",  # DOI
    "DT",  # Document Type
    "EI",  # eISSN
    "IS",  # Issue
    "PY",  # Year
    "SN",  # ISSN
    "SO",  # Journal Name
    "TC",  # Web of Science Total Cited Count
    "TI",  # Document Title
    "VL",  # Volume
    "BP",  # Beginning Page
    "EP",  # Ending Page
    "PG",  # Page Count
    "UT",  # Accession Number
    "WC",  # Web of Science Categories
}

WOS_TITLE_CLEAN_RE = re.compile(r"\\documentclass.*?\\end\{document\}", flags=re.DOTALL)


def clean_wos_title(title: str) -> str:
    title = WOS_TITLE_CLEAN_RE.sub("", title)
    return title.strip()


def parse_doi(text: str) -> DOI | None:
    text = text.strip()
    if not text:
        return None

    doi = DOI.from_string(text)
    if not doi.is_valid:
        raise ValueError(f"DOI is not valid: {doi}")

    return doi


def parse_issn(text: str) -> ISSN | None:
    text = text.strip()
    if not text:
        return None

    issn = ISSN.from_string(text)
    if not issn.is_valid:
        raise ValueError(f"ISSN is not valid: '{issn}'")

    return issn


def parse_isbn(text: str) -> ISBN10 | ISBN13 | None:
    text = text.strip()
    if not text:
        return None

    try:
        isbn = ISBN13.from_string(text)
        if isbn.is_valid:
            return isbn
    except ValueError:
        try:
            isbn = ISBN10.from_string(text)
        except ValueError:
            raise ValueError(f"ISBN is not valid: '{isbn}'") from None

    if not isbn.is_valid:
        raise ValueError(f"ISBN is not valid: '{isbn}'")

    return isbn


def parse_rids(
    text: str, *, sep: str = ";"
) -> dict[tuple[str, str | None], ResearcherID]:
    result = {}
    for value in text.split(sep):
        if "/" not in value:
            continue

        name, rid = value.split("/")

        # NOTE: The author can be missing if they weren't correctly matched.
        # For example, hit this on an input like
        #   'Suthar, DL/E-4792-2018; /AAG-9254-2019'
        # for authors
        #   'Yadav, SK; Suthar, DL; Srivastava, A'
        # (for this example, that ResearcherID seems to correspond to Yadav)
        # NOTE: The author can also have some titles in there.
        # For example, hit this on an input like
        #   'Infante,, FACN, Marco/B-8735-2019'
        # where the FACN (Fellow of the American College of Nutrition) seems to be
        # a title of some sort. Hopefully that's a convention? No idea..
        if "," in name:
            last_name, *_, first_name = [part.strip() for part in name.split(",")]
        else:
            last_name = name.strip()
            first_name = None

        # NOTE: we use a (last_name, initial) tuple to disambiguate authors here.
        # There seem to be plenty of typos and mismatches between the AF field
        # and the RI / OI fields for author names, so it's not clear if we can do
        # any better without getting false negatives..
        initial = first_name[0] if first_name else None
        result[last_name, initial] = ResearcherID.from_string(rid)

    return result


def parse_orcids(text: str, *, sep: str = ";") -> dict[tuple[str, str | None], ORCiD]:
    result = {}
    for value in text.split(sep):
        if "/" not in value:
            continue

        name, oid = value.split("/")
        last_name, *_, first_name = [part.strip() for part in name.split(",")]

        result[last_name, first_name[0]] = ORCiD.from_string(oid)

    return result


def parse_wos_authors(
    text: str,
    *,
    author_separator: str = ";",
    id_separator: str = ";",
    researcherid: str | None = None,
    orcid: str | None = None,
) -> tuple[Author, ...]:
    from uvt_scholarly.publication import Author

    researcherids = parse_rids(researcherid, sep=id_separator) if researcherid else {}
    orcids = parse_orcids(orcid, sep=id_separator) if orcid else {}

    result = []
    for author in text.replace("\n", " ").split(author_separator):
        if "," in author:
            last_name, first_name = author.split(",")
            first_name = first_name.strip()
            last_name = last_name.strip()
        else:
            last_name = author.strip()
            first_name = None

        # NOTE: small formatting improvement: if all the letters in the first
        # name are uppercase, we assume it's just a bunch of initials
        if first_name and first_name.upper() == first_name:
            first_name = " ".join(f"{ch}." for ch in first_name)

        initial = first_name[0] if first_name else None
        result.append(
            Author(
                first_name=first_name,
                last_name=last_name,
                affiliations=(),
                researcherid=researcherids.get((last_name, initial)),
                orcid=orcids.get((last_name, first_name)),
            )
        )

    return tuple(result)


def parse_pages(start: str, end: str, count: str) -> Pages:
    start = start.strip()
    end = end.strip()
    count = count.strip()

    if not count:
        if start.isdigit() and end.isdigit():
            icount = int(end) - int(start) + 1
        else:
            icount = None
    else:
        icount = int(count) if count.isdigit() else None

    return Pages(start=start, end=end if end else None, count=icount)


def parse_wos_categories(text: str) -> tuple[JournalCategory, ...]:
    def from_string(cat: str) -> JournalCategory:
        if "," in cat:
            name, field = cat.split(",", maxsplit=1)
            field = field.strip().capitalize()
        else:
            name = cat
            field = None

        return JournalCategory(name.strip().capitalize(), field)

    return tuple(from_string(cat.strip()) for cat in text.split(";"))


def parse_wos_citations(text: str, sep: str = ";") -> dict[DOI, CitedPublication]:
    text = text.strip()
    if not text:
        return {}

    def clean_doi_text(text: str) -> str:
        # NOTE: some DOIs seem to have escaped characters (mainly _)
        text = text.replace("\\", "").replace("DOI", "")

        # NOTE: some entries seem to have multiple DOIs [..., ...], but all examples
        # found this far just show duplicates, so we choose the last one.
        if "[" in text:
            *_, text = text.split(",")
            text = text.strip(" ]")

        return text.strip(".").strip()

    result = {}
    for citation in text.split(sep):
        parts = [part.strip(" .") for part in citation.split(",")]
        if len(parts) < 4:
            log.debug("Cannot parse citation (unexpected parts): '%s'.", citation)
            continue

        author, year, journal = parts[0], parts[1], parts[2]
        if parts[1].isdigit():
            author, year, journal = parts[0], parts[1], parts[2]
        elif parts[2].isdigit():
            author, year, journal = parts[0], parts[2], parts[3]
        else:
            log.debug("Cannot parse citation (year is not an int): '%s'.", citation)
            continue

        if "DOI" not in citation:
            log.debug("Cannot parse citation (DOI not found): '%s'.", citation)
            continue

        _, doitext = citation.split("DOI", maxsplit=1)
        if "arXiv" in doitext:
            log.debug("Cannot parse citation (DOI not found): '%s'.", citation)
            continue

        try:
            doi = DOI.from_string(clean_doi_text(doitext))
            is_valid = doi.is_valid
        except ValueError:
            is_valid = False

        if not is_valid:
            log.debug("Cannot parse citation (DOI is not valid): '%s'", citation)
            continue

        author = author.strip()
        if " " in author:
            last_name, _ = author.split(" ", maxsplit=1)
        elif "." in author:
            # NOTE: found an author like "Chandra.S", which seems to have been
            # shortened from "Subrahmanyan Chandrasekhar, F. R. S.". Not sure
            # what that's about, but we just split a bit of it..
            last_name, _ = author.split(".", maxsplit=1)
        else:
            last_name = author

        pub = CitedPublication(
            first_author=last_name,
            journal=" ".join(f"{part}.".title() for part in journal.split()),
            year=int(year),
            doi=doi,
        )

        result[doi] = pub

    return result


def read_from_csv(
    filename: pathlib.Path,
    *,
    encoding: str = "utf-8",
    delimiter: str = "\t",
    include_citations: bool = False,
) -> tuple[Publication, ...]:
    """Read publications from a Web of Science exported CSV file.

    In the Web of Science export list, this is called a *Tab delimited file*.
    When exporting, it is recommended to use the **Full Record** option to ensure
    that all the required fields are available. However, this function only
    uses the fields required to fill out a [uvt_scholarly.publication.Publication][].

    Parameters:
        delimiter: A delimiter to be used when reading the file. This should
            not be changed, as all exported documents use a TAB delimiter.
        include_citations: If *True*, we also look for the `Cited-References`
            entry for each publication and attempt to parse all the citations.

    Returns:
        A list of all the publications in the given *file*. Note that entries
            that fail to parse for whatever reason (e.g. invalid DOI) are ignored.
    """
    if not filename.exists():
        raise FileNotFoundError(filename)

    import csv

    from uvt_scholarly.publication import Journal

    with open(filename, encoding=encoding) as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError("csv files does not have column names")

        columns = {name.strip() for name in reader.fieldnames}
        if missing := CSV_REQUIRED_COLUMNS - columns:
            raise ValueError(f"Web of Science export missing columns: {missing}")

        from titlecase import titlecase

        result = []
        for i, row in enumerate(reader):
            dtypes = [dtype.strip() for dtype in row.get("DT", "").split(";")]

            if any(dtype not in DOCUMENT_TYPE for dtype in dtypes):
                log.warning(
                    "Document %d does not have a known document type: '%s'.", i, dtypes
                )

            try:
                pub = Publication(
                    authors=parse_wos_authors(
                        row["AU"],
                        researcherid=row.get("RI"),
                        orcid=row.get("OI"),
                    ),
                    title=titlecase(clean_wos_title(row["TI"])),
                    journal=Journal(
                        name=row["SO"].strip(),
                        issn=parse_issn(row.get("SN", "")),
                        eissn=parse_issn(row.get("EI", "")),
                        publisher=None,
                        categories=parse_wos_categories(row["WC"]),
                    ),
                    year=int(row["PY"].strip()),
                    volume=row["VL"].strip(),
                    issue=row["IS"].strip().upper(),
                    pages=(
                        parse_pages(bp, row["EP"], row["PG"])
                        if (bp := row.get("BP"))
                        else Pages(row.get("AN", ""), None, None)
                    ),
                    dtype=DOCUMENT_TYPE.get(dtypes[0], DocumentType.Other),
                    doi=parse_doi(row.get("DI", "")),
                    isbn=parse_isbn(row.get("BN", "")),
                    identifier=row["UT"],
                    cited_by_count=int(row["TC"]),
                    cited_by=(),
                    citations=(
                        parse_wos_citations(row.get("CR", ""))
                        if include_citations
                        else {}
                    ),
                )
            except Exception as exc:
                log.error("Failed to parse entry on row %d.", i, exc_info=exc)
                continue

            result.append(pub)

    return tuple(result)


# }}}


# {{{ import BibTeX


def parse_bib_pages(pages: str) -> Pages:
    if "-" not in pages:
        return Pages(pages.strip().upper(), None, None)

    start, end = [p.strip() for p in pages.split("-") if p]
    if start.isdigit() and end.isdigit():  # ruff:ignore[if-else-block-instead-of-if-exp]
        count = int(end) - int(start) + 1
    else:
        count = None

    return Pages(start, end, count)


def read_from_bib(
    filename: pathlib.Path,
    *,
    encoding: str = "utf-8",
    include_citations: bool = False,
) -> tuple[Publication, ...]:
    """Read publications from a Web of Science exported BibTeX file.

    In the Web of Science export list, this is called a *BibTeX*.
    When exporting, it is recommended to use the **Full Record** option to ensure
    that all the required fields are available. However, this function only
    uses the fields required to fill out a [uvt_scholarly.publication.Publication][].

    The optional ``UVT-CS-Category`` field can be used to override the forum
    category for a publication. Accepted values are ``A*``, ``AA``, ``A``,
    ``B``, ``C`` and ``D``.

    !!! info

        This function requires the `bibtexparser` library to read the BibTeX file.

    Parameters:
        include_citations: If *True*, we also look for the `Cited-References`
            entry for each publication and attempt to parse all the citations.

    Returns:
        A list of all the publications in the given *file*. Note that entries
            that fail to parse for whatever reason (e.g. invalid DOI) are ignored.
    """
    if not filename.exists():
        raise FileNotFoundError(filename)

    import bibtexparser.middlewares as m
    from bibtexparser import parse_file
    from titlecase import titlecase

    # TODO: using this new middlewares system, we can actually do all the
    # transformations we need at parsing time instead of cleaning up later
    ms = [
        m.NormalizeFieldKeys(),
    ]
    library = parse_file(str(filename), append_middleware=ms, encoding=encoding)

    from uvt_scholarly.publication import Journal

    def clean(text: str) -> str:
        return text.replace("\\", "").replace("\n", " ").strip()

    def get(fields: dict[str, Field], key: str, default: str = "") -> str:
        field = fields.get(key)
        value = field.value if field is not None else default
        if isinstance(value, str):
            value = value.strip()

        return value

    result = []
    for entry in library.entries:
        fields = entry.fields_dict

        authors = parse_wos_authors(
            clean(get(fields, "author")),
            researcherid=get(fields, "researcherid-numbers"),
            orcid=get(fields, "orcid-numbers"),
            author_separator=" and ",
            id_separator="\n",
        )
        issue = get(fields, "number", get(fields, "issue"))
        journal = clean(get(fields, "journal", get(fields, "booktitle")))

        quartile = {}
        category = get(fields, "uvt-cs-category")
        if category:
            try:
                quartile[ScoreType.AIS] = Category.from_string(category)
            except ValueError:
                log.warning(
                    "Entry '%s' has an unknown category: '%s'.",
                    entry.key,
                    category,
                )

        try:
            pub = Publication(
                authors=authors,
                title=titlecase(clean(get(fields, "title"))),
                journal=Journal(
                    name=clean(journal),
                    issn=parse_issn(get(fields, "issn")),
                    eissn=parse_issn(get(fields, "eissn")),
                    publisher=None,
                    quartile=quartile,
                    categories=parse_wos_categories(
                        clean(get(fields, "web-of-science-categories"))
                    ),
                ),
                year=int(get(fields, "year", "0")),
                volume=get(fields, "volume"),
                issue=issue,
                pages=(
                    parse_bib_pages(pages)
                    if (pages := get(fields, "pages"))
                    else Pages(get(fields, "article-number", ""), None, None)
                ),
                dtype=DOCUMENT_TYPE.get(get(fields, "type"), DocumentType.Other),
                doi=parse_doi(get(fields, "doi")),
                isbn=parse_isbn(get(fields, "isbn", get(fields, "isbn-13"))),
                identifier=entry.key,
                cited_by_count=int(get(fields, "times-cited", "0")),
                cited_by=(),
                citations=(
                    parse_wos_citations(get(fields, "cited-references"), sep="\n")
                    if include_citations
                    else {}
                ),
            )
        except Exception as exc:
            log.error("Failed to parse entry with ID '%s'.", entry["ID"], exc_info=exc)
            continue

        result.append(pub)

    return tuple(result)


# }}}

# {{{ read_pubs


def read_pubs(
    filename: pathlib.Path,
    *,
    encoding: str = "utf-8",
    include_citations: bool = False,
) -> tuple[Publication, ...]:
    """Read a list of publications from a Web of Science exported file.

    This function calls to [read_from_csv][], [read_from_bib][], etc. as
    appropriate to read all the entries to the file. The format is determined by
    the extension of the file.
    """

    if filename.suffix.lower() in {".txt", ".csv", ".tsv"}:
        return read_from_csv(
            filename, encoding=encoding, include_citations=include_citations
        )
    elif filename.suffix.lower() in {".bib"}:
        return read_from_bib(
            filename, encoding=encoding, include_citations=include_citations
        )
    else:
        raise ValueError(
            f"unknown file format: '{filename}' (expected .csv, .tsv, .bib)"
        )


# }}}


# {{{ merge_csv_files


def merge_csv_files(
    filenames: Sequence[pathlib.Path],
    outfile: pathlib.Path,
    *,
    overwrite: bool = False,
) -> None:
    """Merge publications from multiple files into a single file.

    This function supports duplicate entries between the files and will remove
    and such entries. The deduplication is based on the Web of Science ID (UT
    column).

    Parameters:
        filenames: a list of files to merge.
        outfile: the file to which the merged entries are written.
        overwrite: If *True* and *outfile* exists, it will be overwritten.

    Raises:
        FileExistsError: if *outfile* exists and *overwrite* is *False*.
        ValueError: if the filenames cannot be merged for whatever reason, e.g.
            columns do not match.
    """
    if not filenames:
        return

    if len(filenames) == 1:
        import shutil

        shutil.copy2(outfile, filenames[0])
        return

    if not overwrite and outfile.exists():
        raise FileExistsError(outfile)

    import csv

    # {{{ gather

    rows = []
    seen = set()
    fieldnames = None

    for filename in filenames:
        if not filename.exists():
            raise FileNotFoundError(filename)

        with open(filename, encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter="\t")

            if reader.fieldnames is None:
                raise ValueError("csv files does not have column names")

            if fieldnames is None:
                fieldnames = tuple(reader.fieldnames)

            if "UT" not in fieldnames:
                raise ValueError("merging requires the WoS identifier (UT column)")

            if set(fieldnames) - set(reader.fieldnames):
                raise ValueError(f"mismatch in column names in file '{filename}'")

            for row in reader:
                wos = row["UT"]
                if wos in seen:
                    continue

                seen.add(wos)
                rows.append({key: row[key] for key in fieldnames})

    assert fieldnames is not None

    # }}}

    with open(outfile, "w", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


# }}}


# {{{ merge_bib_files

# }}}


# {{{ filter_csv_publications


def filter_csv_publications(
    filename: pathlib.Path,
    outfile: pathlib.Path,
    *,
    dbfile: pathlib.Path | None = None,
    score: ScoreType = ScoreType.RIS,
    overwrite: bool = False,
) -> None:
    """Filter out publications from *filename*.

    This function removes publications from *filename* and writes the result to
    *outfile*. Publications are removed if they do not satisfy the following
    criteria:

    1. Both the ISSN and eISSN need to be valid (or *None*).
    2. The DOI should be valid.
    3. If *dbfile* is given, the journals for each publication are searched
       in an UEFISCDI [Database][uvt_scholarly.uefiscdi.Database] for
       the chosen *score*. If it is not in the database, the publication will be
       removed.

    Parameters:
        filename: An inputs CSV file to filter publications from.
        outfile: The output CSV file to write the results to.
        dbfile: If given, the path to an `sqlite3` database for UEFISCDI
            journal scores (e.g. see
            [store_article_influence_score][uvt_scholarly.uefiscdi.ais.store_article_influence_score]).

    Raises:
        ValueError: if the database for *score* does not exist.
    """
    if not filename.exists():
        raise FileNotFoundError(filename)

    if not overwrite and outfile.exists():
        raise FileExistsError(outfile)

    db = None
    if dbfile is not None and dbfile.exists():
        if score == ScoreType.RIS:
            from uvt_scholarly.uefiscdi.ris import (
                RelativeInfluenceScoreDatabase as Database,
            )
        elif score == ScoreType.RIF:
            from uvt_scholarly.uefiscdi.rif import (
                RelativeImpactFactorDatabase as Database,
            )
        elif score == ScoreType.AIS:
            from uvt_scholarly.uefiscdi.ais import (
                ArticleInfluenceScoreDatabase as Database,
            )
        else:
            raise ValueError(f"unsupported database: {score}")

        db = Database(dbfile)
        db.init()

    import csv

    with open(filename, encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if reader.fieldnames is None:
            raise ValueError("csv files does not have column names")

        rows = []
        fieldnames = reader.fieldnames

        for row in reader:
            title = row["TI"].strip()
            journal = row["SO"].strip()

            issn = parse_issn(row.get("SN", ""))
            eissn = parse_issn(row.get("EI", ""))
            if issn is None and eissn is None:
                log.warning("Entry has no ISSN:\n\t'%s'\n\t%s.", title, journal)
                continue

            if issn is not None and not issn.is_valid:
                log.warning(
                    "Entry has an invalid ISSN '%s':\n\t'%s'\n\t%s.",
                    issn,
                    title,
                    journal,
                )
                continue

            if eissn is not None and not eissn.is_valid:
                log.warning(
                    "Entry has an invalid eISSN '%s':\n\t'%s'\n\t%s.",
                    eissn,
                    title,
                    journal,
                )
                continue

            doi = parse_doi(row.get("DI", ""))
            if doi is None:
                log.warning("Entry has no DOI:\n\t'%s'\n\t%s.", title, journal)
                continue

            if not doi.is_valid:
                log.warning(
                    "Entry has an invalid DOI '%s':\n\t'%s'\n\t%s.", doi, title, journal
                )
                continue

            if db is not None:
                issn = issn or eissn
                assert issn is not None

                ris = db.max_score_by_issn(issn)
                if ris is None:
                    log.warning(
                        "Entry does not appear in the RIS database:\n\t'%s'\n\t%s",
                        title,
                        journal,
                    )
                    continue

            rows.append(row)

    with open(outfile, "w", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


# }}}
