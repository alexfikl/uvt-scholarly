# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from uvt_scholarly.logging import make_logger

if TYPE_CHECKING:
    from collections.abc import Callable

    import jinja2

log = make_logger(__name__)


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
