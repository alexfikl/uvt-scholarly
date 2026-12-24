# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import TYPE_CHECKING

from uvt_scholarly.logging import make_logger
from uvt_scholarly.utils import UVT_SCHOLARLY_CACHE_DIR, OrderedEnum, json_dump

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Sequence

    from uvt_scholarly.identifiers import ISBN13

log = make_logger(__name__)

SENSE_URL = "https://sense.nl/wp-content/uploads/2021/03/WASS-SENSE_book_publishers_list_2020.xlsx"

SENSE_DB_FILE = UVT_SCHOLARLY_CACHE_DIR / "sense.json"
SENSE_CACHE_DIRNAME = "sense-cache"
SENSE_SCHEMA_VERSION = 1
"""Version of the JSON schema used by [SENSE_DB_FILE][]."""


# {{{ parse_sense_classification


@enum.unique
class PublisherCategory(OrderedEnum):
    """SENSE category of a book publisher."""

    A = enum.auto()
    B = enum.auto()
    C = enum.auto()
    D = enum.auto()
    E = enum.auto()
    Z = enum.auto()
    Unlisted = enum.auto()


@dataclass(frozen=True, slots=True)
class Publisher:
    code: str
    name: str | None
    location: str | None
    year: int
    category: PublisherCategory

    def matches(self, isbn: ISBN13) -> bool:
        return str(isbn).startswith(self.code)


def _fix_windows_encoding(text: str) -> str:
    bs = bytearray()
    for c in text:
        try:
            bs += c.encode("cp1252")
        except UnicodeEncodeError:
            if ord(c) < 256:
                bs.append(ord(c))
            else:
                return text

    try:
        return bs.decode("utf-8")
    except UnicodeDecodeError:
        return text


def parse_sense_classification(filename: pathlib.Path) -> Sequence[Publisher]:
    import openpyxl

    wb = openpyxl.load_workbook(filename, read_only=True)
    if wb is None:
        raise ValueError(f"could not load workbook from file: '{filename}'")

    sheetname = "WASS-SENSE publishers"  # spell: disable
    if sheetname not in wb.sheetnames:
        raise ValueError(f"expected a sheet called '{sheetname}' in file: '{filename}'")
    ws = wb[sheetname]

    # NOTE: the format of these things seems to be something like
    #
    # XX | prefixMetCode | Code | Name | Location | Year | Category
    #    | 978...        | XXX  | ...  | ...      | ...  | A
    #
    # so we just iterate through them

    result: dict[str, Publisher] = {}
    for row in ws.iter_rows(min_row=7, max_col=7, values_only=True):
        if not row[0]:
            break

        code = str(row[1]).replace("-", "").strip()
        year = int(row[5])

        # if we already have a more recent entry, leave it
        entry = result.get(code)
        if entry is not None and entry.year > year:
            continue

        # if the entry is Z, leave it so other code knows this is unlisted
        category = row[6].strip().upper()
        if category == "Z":
            continue

        # we have new entry
        name = name.strip() if (name := row[3]) else None
        if name is not None:
            name = _fix_windows_encoding(name)
        location = location.strip() if (location := row[4]) else None

        if entry is not None:
            if name is None:
                name = entry.name
            if location is None:
                location = entry.location

        result[code] = Publisher(
            code=code,
            name=name,
            location=location,
            year=year,
            category=PublisherCategory[category],
        )

    return tuple(sorted(result.values(), key=lambda v: v.category))


# }}}


# {{{ store_sense_classification


def store_sense_classification(
    filename: pathlib.Path,
    *,
    force: bool = False,
) -> None:
    from uvt_scholarly.utils import download_file

    dirname = filename.parent / SENSE_CACHE_DIRNAME
    if not dirname.exists():
        dirname.mkdir(parents=True)

    xlsxfile = dirname / "sense.xlsx"
    download_file(SENSE_URL, xlsxfile, force=force)

    log.info("Processing SENSE publisher classifications: %s.", xlsxfile)
    publishers = parse_sense_classification(xlsxfile)

    payload = {
        "schema": SENSE_SCHEMA_VERSION,
        "source": {"url": SENSE_URL},
        "publishers": [
            {
                "code": publisher.code,
                "name": publisher.name,
                "location": publisher.location,
                "year": publisher.year,
                "category": publisher.category.name,
            }
            for publisher in publishers
        ],
    }

    json_dump(payload, filename)


def load_sense_classification(filename: pathlib.Path) -> tuple[Publisher, ...]:
    """Load the SENSE publisher classifications written by
    [store_sense_classification][].
    """
    if not filename.exists():
        raise FileNotFoundError(filename)

    import json

    with open(filename, encoding="utf-8") as f:
        payload = json.load(f)

    schema = payload.get("schema") if isinstance(payload, dict) else None
    if schema != SENSE_SCHEMA_VERSION:
        raise ValueError(
            f"unsupported SENSE publisher database in '{filename}': "
            f"schema {schema!r} (expected: v{SENSE_SCHEMA_VERSION})"
        )

    result = []
    for record in payload["publishers"]:
        result.append(
            Publisher(
                code=record["code"],
                name=record["name"],
                location=record["location"],
                year=record["year"],
                category=PublisherCategory[record["category"]],
            )
        )

    return tuple(result)


# }}}
