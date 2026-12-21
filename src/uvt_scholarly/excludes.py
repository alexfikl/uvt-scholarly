# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
from typing import TYPE_CHECKING

import httpx2

from uvt_scholarly.identifiers import ISSN
from uvt_scholarly.logging import make_logger
from uvt_scholarly.utils import (
    UVT_SCHOLARLY_CACHE_DIR,
    UVT_SCHOLARLY_CONFIG_DIR,
    json_dump,
)

if TYPE_CHECKING:
    import pathlib

    from uvt_scholarly.publication import Publication

log = make_logger(__name__)

EXCLUDES_DB_FILE = UVT_SCHOLARLY_CACHE_DIR / "excludes.json"
EXCLUDES_CACHE_DIRNAME = "excludes-cache"
USER_EXCLUDES_DB_FILE = UVT_SCHOLARLY_CONFIG_DIR / "user-excludes.json"
"""Optional, user-maintained list of journals and publishers to exclude."""

EXCLUDES_SCHEMA_VERSION = 1
"""Version of the JSON schema used by [EXCLUDES_DB_FILE][]."""

BEALL_PUBLISHER_URL = "https://beallslist.net/"
"""URL for Beall's list of publishers."""
BEALL_JOURNAL_URL = "https://beallslist.net/standalone-journals/"
"""URL for Beall's list of standalone journals."""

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
    url: str | None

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
    url: str | None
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


# {{{ store_excludes


def store_excludes(filename: pathlib.Path, *, force: bool = False) -> None:
    dirname = filename.parent / EXCLUDES_CACHE_DIRNAME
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
        "schema": EXCLUDES_SCHEMA_VERSION,
        "source": {
            "beall": {"journals": BEALL_JOURNAL_URL, "publishers": BEALL_PUBLISHER_URL},
            "mdpi": {"url": MDPI_JOURNAL_LIST_URL, "version": MDPI_LATEST_VERSION},
        },
        "journals": journals,
        "publishers": publishers,
    }

    json_dump(payload, filename)


# }}}


# {{{ load_excludes


def _load_excludes(
    filename: pathlib.Path,
    *,
    check_schema: bool = True,
) -> tuple[list[Journal], list[Publisher]]:
    import json

    with open(filename, encoding="utf-8") as f:
        payload = json.load(f)

    if not isinstance(payload, dict):
        raise ValueError(f"invalid excludes in '{filename}': expected a JSON object")

    if check_schema:
        schema = payload.get("schema") if isinstance(payload, dict) else None
        if schema != EXCLUDES_SCHEMA_VERSION:
            raise ValueError(
                f"unsupported excludes database in '{filename}': "
                f"schema {schema!r} (expected: v{EXCLUDES_SCHEMA_VERSION})"
            )

    journals = []
    for record in payload.get("journals", []):
        journals.append(
            Journal(
                name=record["name"],
                url=record.get("url"),
                issn=ISSN.from_string(issn) if (issn := record.get("issn")) else None,
            )
        )

    publishers = []
    for record in payload.get("publishers", []):
        publishers.append(
            Publisher(
                name=record["name"],
                url=record.get("url"),
            )
        )

    return journals, publishers


def load_excludes(
    filename: pathlib.Path,
    *,
    user_filename: pathlib.Path | None = USER_EXCLUDES_DB_FILE,
) -> tuple[tuple[Journal, ...], tuple[Publisher, ...]]:
    """Load the excluded journals and publishers from *filename*.

    If *user_filename* is given and exists, its entries are merged with the
    generated ones. The user file uses a simple format:

    ```json
    {
        "journals": [{"name": "Journal Name", "url": "", "issn": ""}],
        "publishers": [{"name": "Publisher Name", "url": ""}]
    }
    ```

    where the URL and ISSN are optional. If you know the ISSN, it is highly
    recommended to include it, since it provides better matching.
    """

    if not filename.exists():
        raise FileNotFoundError(filename)

    journals, publishers = _load_excludes(filename)

    if user_filename is not None and user_filename.exists():
        user_journals, user_publishers = _load_excludes(
            user_filename, check_schema=False
        )
        journals.extend(user_journals)
        publishers.extend(user_publishers)

        log.info(
            "Loaded %d journals and %d publishers from user excludes: '%s'.",
            len(user_journals),
            len(user_publishers),
            user_filename,
        )

    return tuple(journals), tuple(publishers)


# }}}


# {{{ exclude_publications


def exclude_publications(
    pubs: tuple[Publication, ...],
    journals: tuple[Journal, ...],
    publishers: tuple[Publisher, ...],
) -> tuple[Publication, ...]:
    known_journals = {journal.name.upper() for journal in journals}
    known_issns = {journal.issn for journal in journals if journal.issn}
    known_publishers = {publisher.name.upper() for publisher in publishers}

    result = []
    for pub in pubs:
        journal = pub.journal
        if journal.name.upper() in known_journals:
            log.warning("Excluding '%s' from journal '%s'.", pub.title, journal)
            continue

        if journal.issn in known_issns or journal.eissn in known_issns:
            log.warning(
                "Excluding '%s' from journal '%s' (ISSN:%s).",
                pub.title,
                journal,
                journal.issn or journal.eissn,
            )
            continue

        publisher = journal.publisher
        if publisher is not None and publisher.upper() in known_publishers:
            log.warning("Excluding '%s' from publisher '%s'.", pub.title, publisher)
            continue

        result.append(pub)

    log.info(
        "Excluded %d/%d publications from listed journals and publishers.",
        len(pubs) - len(result),
        len(pubs),
    )

    return tuple(result)


# }}}
