# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from uvt_scholarly.logging import make_logger

if TYPE_CHECKING:
    from collections.abc import Callable

    import jinja2

log = make_logger(__name__)

# NOTE: pylatexenc does not know the Romanian comma-below letters (U+0218-021B)
# and silently drops them with 'unknown_char_policy="ignore"'.
COMMA_BELOW_TO_LATEX = {
    "\u0218": r"\textcommabelow{S}",
    "\u0219": r"\textcommabelow{s}",
    "\u021a": r"\textcommabelow{T}",
    "\u021b": r"\textcommabelow{t}",
}

COMMA_BELOW_RE = re.compile("([\u0218\u0219\u021a\u021b])")  # ruff: ignore[unraw-re-pattern]


def unicode_to_latex(text: str) -> str:
    """Encode unicode text to LaTeX, including Romanian comma-below letters."""
    from pylatexenc.latexencode import UnicodeToLatexEncoder

    encoder = UnicodeToLatexEncoder(
        unknown_char_policy="ignore",
        unknown_char_warning=False,
    )

    parts = []
    for part in COMMA_BELOW_RE.split(text):
        if part in COMMA_BELOW_TO_LATEX:
            parts.append(COMMA_BELOW_TO_LATEX[part])
        elif part:
            parts.append(encoder.unicode_to_latex(part))

    return "".join(parts)


def format_number_ro(value: float, decimals: int = 0) -> str:
    """Format a number using Romanian separators (``.`` grouping, ``,`` decimal)."""
    formatted = f"{value:,.{decimals}f}"
    return formatted.replace(",", "\0").replace(".", ",").replace("\0", ".")


def get_jinja2_environment(
    filters: dict[str, Callable[[Any], str]] | None = None,
) -> jinja2.Environment:
    import jinja2

    if filters is None:
        filters = {}

    env = jinja2.Environment(  # ruff:ignore[jinja2-autoescape-false]
        block_start_string=r"\TplBlock{",
        block_end_string="}",
        variable_start_string=r"\TplVar{",
        variable_end_string="}",
        comment_start_string="((=",
        comment_end_string="=))",
    )

    for name, func in filters.items():
        env.filters[name] = func

    return env
