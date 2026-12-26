# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypedDict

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
SENSE_SCHEMA_VERSION = 2
"""Version of the JSON schema used by [SENSE_DB_FILE][]."""


# {{{ Publisher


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
    name: str
    location: str | None
    year: int
    category: PublisherCategory

    def matches(self, isbn: ISBN13) -> bool:
        return str(isbn).startswith(self.code)


# }}}


# {{{ parse_sense_classification


# NOTE: these were found by manually looking them up (fun!) using
#   https://grp.isbn-international.org/search/piid_solr?keys=<ISBN_PREFIX>
# ruff: ignore[line-too-long]
# fmt: off
_SENSE_MISSING_PUBLISHERS = {
    # NOTE: this entry does not seem to be valid. Not quite sure if it's a typo or
    # what, but it's not a valid ISBN-13 prefix and does not match any publisher
    # "7971093476": (None, None),
    "97809547130": ("IALE", "UK"),
    "97809629598": ("International Plant Nutrition Institute (IPNI)", "United States"),
    "97809669770": ("North Carolina State University, College of Agriculture & Life Sciences", "United States"),
    "97809763432": ("International Institute of Fisheries Economics & Trade", "United States"),
    "97809765087": ("The New Media Consortium", "United States"),
    "97829509752": ("Parc naturel régional d'Armorique", "France"),
    "97829558518": ("Samuel Feret", "France"),
    "97839801686": ("Deutsches Institut für tropische und subtropische Landwirtschaft GmbH", "Germany"),
    "97839812345": ("Rheinische Friedrich-Wilhelms-Universität Bonn. Institut für Tierwissenschaften", "Germany"),
    "97880969603": ("Slovenské združenie pre trvalo udržateľné poľnohospodárstvo SASA", "Slovakia"),
    "97883929140": ("Instytut Biologii Ssaków Polskiej Akademii Nauk", "Poland"),
    "9788793379": ("River Publishers", "Denmark"),
    "9789078240": ("Welfare Quality project", "Netherlands"),
    "9789079418": ("Johannes van Kessel Advising", "Netherlands"),
    "97890804925": ("Stichting EuroResidue / c/o ARO-RIVM", "Netherlands"),  # spell: disable
    "97890805470": ("Hago Nederland B.V.", "Netherlands"),
    "97890808545": ("Stichting Planologische Discussiedagen", "Netherlands"),  # spell: disable
    "97890809159": ("Semico N.V.", "Belgium"),
    "97890809789": ("EWRS", "Netherlands"),
    "97890811007": ("Instituut Landbouw- en Visserij ILVO", "Belgium"),
    "97890812015": ("Onderzoeksinstituut OTB", "Netherlands"),
    "97890813811": ("TU Delft Mediamatica", "Netherlands"),
    # NOTE: there seem to be multiple publishers with this prefix on GRP (possibly
    # independents?). They're all in Netherlands though.
    # "97890902222": (None, None),
    # "97890902258": (None, None),
    # "97890902354": (None, None),
    # "97890902467": (None, None),
    # "97890902980": (None, None),
    # "97890902986": (None, None),
    "97891975872": ("Stockholm International Water Institute", "Sweden"),
    "97892990038": ("International Farm Management Association (IFMA)", "UK"),
    "9789606806": ("Geoponiko Panepistimio Athinon", "Greece"),
    "97896089028": ("Ethniko Metsovio Polytechneio - Scholi Ilektrologon Michanikon kai Michanikon Ypologiston", "Greece"),
    "97896089313": ("Geoponiko Panepistimio Athinon", "Greece"),
    "97897997700": ("Universitas Negeri Papua (UNIPA)", "Indonesia"),
    # NOTE: there's two publishers with this prefix
    # "9789814299": (None, None),
    "97898898671": ("Newswood Limited", "China"),
    "97898995636": ("Universidade do Algarve. Faculdade de Ciências do Mar e do Ambiente. Centro de Investigação Marinha e Ambiental", "Portugal"),
}
# fmt: on


class _Publisher(TypedDict):
    code: str
    name: str | None
    location: str | None
    year: int
    category: PublisherCategory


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

    publishers: dict[str, _Publisher] = {}
    for row in ws.iter_rows(min_row=7, max_col=7, values_only=True):
        if not row[0]:
            break

        code = str(row[1]).replace("-", "").strip()
        year = int(row[5])

        # if we already have a more recent entry, leave it
        entry = publishers.get(code)
        if entry is not None and entry["year"] > year:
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
                name = entry["name"]
            if location is None:
                location = entry["location"]

        publishers[code] = _Publisher(
            code=code,
            name=name,
            location=location,
            year=year,
            category=PublisherCategory[category],
        )

    # NOTE: clean up the results: mostly update or remove publishers with no names
    result: dict[str, Publisher] = {}
    for code, entry in publishers.items():
        value = _SENSE_MISSING_PUBLISHERS.get(code)
        name = entry["name"]
        location = entry["location"]

        if name is not None:
            if value is not None:
                log.warning("SENSE publisher '%s' is not missing: '%s'.", code, name)
        else:
            if value is None:
                log.warning("Publisher with prefix '%s' has no name.", code)
                continue

            name, location = value
            if name is None:
                raise RuntimeError(f"publisher with prefix '{code}' has no name")

        result[code] = Publisher(
            code=code,
            name=name,
            location=location,
            year=entry["year"],
            category=entry["category"],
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
