# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
from typing import TYPE_CHECKING

import httpx2

from uvt_scholarly.identifiers import ISSN
from uvt_scholarly.logging import make_logger
from uvt_scholarly.utils import UVT_SCHOLARLY_CACHE_DIR, json_dump

if TYPE_CHECKING:
    import pathlib

    from uvt_scholarly.publication import Publication

log = make_logger(__name__)

PREDATORY_DB_FILE = UVT_SCHOLARLY_CACHE_DIR / "predatory.json"
PREDATORY_CACHE_DIRNAME = "predatory-cache"

PREDATORY_SCHEMA_VERSION = 1
"""Version of the JSON schema used by [PREDATORY_DB_FILE][]."""

BEALL_PUBLISHER_URL = "https://beallslist.net/"
"""URL for a list of potential predatory publishers from Beall's list."""
BEALL_JOURNAL_URL = "https://beallslist.net/standalone-journals/"
"""URL for a list of potential predatory standalone journals from Beall's list."""

MDPI_LATEST_VERSION = 2026
"""Version of the MDPI journals."""
MDPI_JOURNAL_LIST_URL = "https://consortium.ch/mdpi_titlelist_publish"
"""Official URL for a list of all MDPI journals."""


# {{{ parse_beall_publishers

# NOTE: this is only here to avoid a dependency on beautifulsoup (or other nicer APIs)


class BeallParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()

        self.in_target_ul = False
        self.in_target_li = False
        self.current_href = None
        self.results = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "ul" and not attrs:
            self.in_target_ul = True

        if self.in_target_ul and tag == "li":
            self.in_target_li = True

        if self.in_target_li and tag == "a":
            for attr, value in attrs:
                if attr == "href" and value:
                    self.current_href = value
                    break

    def handle_data(self, data: str) -> None:
        if self.current_href:
            if "(" in data:
                data, _ = data.split("(", maxsplit=1)

            # FIXME: there's an extra remark at the end with mdpi that we want
            # to skip. There's probably a smarter way to do that..
            if "mdpi" not in self.current_href:
                self.results.append((data.strip(), self.current_href))

            # NOTE: we only want to parse one href from each list item
            self.in_target_li = False
            self.current_href = None

    def handle_endtag(self, tag: str) -> None:
        if self.in_target_ul and tag == "li":
            self.in_target_li = False

        if tag == "ul":
            self.in_target_ul = False


@dataclass(frozen=True)
class Publisher:
    name: str
    url: str

    def __str__(self) -> str:
        return f"{self.name} ({self.url})"


def parse_beall_publishers(
    client: httpx2.Client | None = None,
) -> tuple[Publisher, ...]:
    if client:
        response = client.get(BEALL_PUBLISHER_URL)
    else:
        with httpx2.Client(timeout=5) as c:
            response = c.get(BEALL_PUBLISHER_URL)

    response.raise_for_status()
    text = response.text

    parser = BeallParser()
    parser.feed(text)

    return tuple(Publisher(name, url) for name, url in parser.results)


# }}}


# {{{ parse_beall_journals


@dataclass(frozen=True)
class Journal:
    name: str
    url: str
    issn: ISSN | None

    def __str__(self) -> str:
        return f"{self.name} ({self.url})"


def parse_beall_journals(client: httpx2.Client | None = None) -> tuple[Journal, ...]:
    if client:
        response = client.get(BEALL_JOURNAL_URL)
    else:
        with httpx2.Client(timeout=5) as c:
            response = c.get(BEALL_JOURNAL_URL)

    response.raise_for_status()
    text = response.text

    parser = BeallParser()
    parser.feed(text)

    return tuple(Journal(name, url, issn=None) for name, url in parser.results)


# }}}


# {{{ parse_mdpi_journals


def parse_mdpi_journals(
    filename: pathlib.Path,
    *,
    version: int = 2026,
) -> tuple[Journal, ...]:
    if not filename.exists():
        raise FileNotFoundError(filename)

    import openpyxl

    wb = openpyxl.load_workbook(filename, read_only=True)
    if wb is None:
        raise ValueError(f"could not load workbook from file: '{filename}'")

    result = []
    if version == 2023:
        for row in wb.active.iter_rows(min_row=13, max_col=3, values_only=True):
            if row[0] is None:
                break

            issn = ISSN.from_string(row[1])
            if not issn.is_valid:
                log.warning(
                    "Journal '%s' does not have a valid ISSN: '%s'", row[0], issn
                )
                continue

            result.append(Journal(row[0], row[2], issn))
    elif version == 2026:
        for row in wb.active.iter_rows(min_row=12, max_col=4, values_only=True):
            if row[0] is None:
                break

            issn = ISSN.from_string(row[2])
            if not issn.is_valid:
                log.warning(
                    "Journal '%s' does not have a valid ISSN: '%s'", row[0], issn
                )
                continue

            result.append(Journal(row[1], row[3], issn))
    else:
        raise ValueError(f"unknown version: {version}")

    return tuple(result)


# }}}


# {{{ store_predatory_journals


def store_predatory_journals(filename: pathlib.Path, *, force: bool = False) -> None:
    dirname = filename.parent / PREDATORY_CACHE_DIRNAME
    if not dirname.exists():
        dirname.mkdir(parents=True)

    from uvt_scholarly.utils import download_file

    xlsxfile = dirname / "mpdi.xlsx"
    download_file(MDPI_JOURNAL_LIST_URL, xlsxfile, follow_redirects=True, force=force)

    log.info("Processing journals: %s.", xlsxfile)
    journals = [
        {
            "name": journal.name,
            "url": journal.url,
            "issn": str(journal.issn) if journal.issn else None,
        }
        for journal in parse_mdpi_journals(xlsxfile, version=MDPI_LATEST_VERSION)
    ]
    journals.extend([
        {
            "name": journal.name,
            "url": journal.url,
            "issn": str(journal.issn) if journal.issn else None,
        }
        for journal in parse_beall_journals()
    ])

    log.info("Processing publishers: %s.", xlsxfile)
    publishers = [
        {
            "name": publisher.name,
            "url": publisher.url,
        }
        for publisher in parse_beall_publishers()
    ]

    payload = {
        "schema": PREDATORY_SCHEMA_VERSION,
        "source": {
            "beall": {"journals": BEALL_JOURNAL_URL, "publishers": BEALL_PUBLISHER_URL},
            "mdpi": {"url": MDPI_JOURNAL_LIST_URL, "version": MDPI_LATEST_VERSION},
        },
        "journals": journals,
        "publishers": publishers,
    }

    json_dump(payload, filename)


# }}}


# {{{ load_predatory_journals


def load_predatory_journals(
    filename: pathlib.Path,
) -> tuple[tuple[Journal, ...], tuple[Publisher, ...]]:
    """Load the journals from a file written by [store_predatory_journals][]."""

    if not filename.exists():
        raise FileNotFoundError(filename)

    import json

    with open(filename, encoding="utf-8") as f:
        payload = json.load(f)

    schema = payload.get("schema") if isinstance(payload, dict) else None
    if schema != PREDATORY_SCHEMA_VERSION:
        raise ValueError(
            f"unsupported predatory database in '{filename}': "
            f"schema {schema!r} (expected: v{PREDATORY_SCHEMA_VERSION})"
        )

    journals = []
    for record in payload["journals"]:
        issn = record["issn"]
        journals.append(
            Journal(
                name=record["name"],
                url=record["url"],
                issn=ISSN.from_string(issn) if issn else None,
            )
        )

    publishers = []
    for record in payload["publishers"]:
        publishers.append(
            Publisher(
                name=record["name"],
                url=record["url"],
            )
        )

    return tuple(journals), tuple(publishers)


# }}}


# {{{ remove_mdpi_publications


def remove_predatory_publications(
    pubs: tuple[Publication, ...],
    journals: tuple[Journal, ...],
    publishers: tuple[Publisher, ...],
) -> tuple[Publication, ...]:
    known_journals = {journal.name.upper() for journal in journals}
    known_publishers = {publisher.name.upper() for publisher in publishers}

    result = []
    for pub in pubs:
        if pub.journal.name.upper() in known_journals:
            continue

        if pub.journal.publisher in known_publishers:
            continue

        result.append(pub)

    log.info(
        "Removed %d/%d publications from predatory journals.",
        len(pubs) - len(result),
        len(pubs),
    )

    return tuple(result)


# }}}
