# SPDX-FileCopyrightText: 2026 Alexandru Fikl <alexfikl@gmail.com>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import os
import pathlib
from dataclasses import replace
from datetime import datetime
from importlib import metadata

import click

from uvt_scholarly.logging import make_logger
from uvt_scholarly.utils import PROJECT_NAME

log = make_logger(__name__)

SUPPORTED_SOURCES = {"wos"}

# {{{ main


@click.group(
    context_settings={"show_default": True, "max_content_width": 100},
    invoke_without_command=False,
)
@click.help_option("-h", "--help")
@click.version_option(metadata.version(PROJECT_NAME), "-v", "--version")
@click.option(
    "-q",
    "--quiet",
    is_flag=True,
    default=False,
    help="Only show error messages",
)
@click.pass_context
def main(
    ctx: click.Context,
    quiet: bool,  # ruff:ignore[boolean-annotated-positional-parameter]
) -> None:
    if quiet:
        import logging

        # NOTE: set logging level on root logger only since it propagates
        root = logging.getLogger("uvt_scholarly")
        root.setLevel(logging.ERROR)


# }}}


# {{{ download


@main.command("download")
@click.help_option("-h", "--help")
@click.option(
    "-f",
    "--force",
    is_flag=True,
    default=False,
    help="Re-download and re-create all the databases",
)
@click.pass_context
def download(
    ctx: click.Context,
    force: bool,  # ruff:ignore[boolean-annotated-positional-parameter]
) -> None:
    """Download required scores and rankings to generate documents."""
    # {{{ UEFISCDI

    from uvt_scholarly.uefiscdi import UEFISCDI_DB_FILE
    from uvt_scholarly.utils import ScholarlyError

    if UEFISCDI_DB_FILE.is_file():
        if force:
            log.info("Clearing database: '%s'.", UEFISCDI_DB_FILE)
            UEFISCDI_DB_FILE.unlink()
        else:
            log.warning("Database already exists: '%s'", UEFISCDI_DB_FILE)

    if not UEFISCDI_DB_FILE.is_file():
        from uvt_scholarly.uefiscdi.ris import store_relative_influence_score

        try:
            store_relative_influence_score(UEFISCDI_DB_FILE, force=force)
        except ScholarlyError as exc:
            log.error("Failed to download RIS scores.", exc_info=exc)

            UEFISCDI_DB_FILE.unlink()
            ctx.exit(1)

        from uvt_scholarly.uefiscdi.rif import store_relative_impact_factor

        try:
            store_relative_impact_factor(UEFISCDI_DB_FILE, force=force)
        except ScholarlyError as exc:
            log.error("Failed to download RIF scores.", exc_info=exc)

            UEFISCDI_DB_FILE.unlink()
            ctx.exit(1)

        from uvt_scholarly.uefiscdi.ais import store_article_influence_score

        try:
            store_article_influence_score(
                UEFISCDI_DB_FILE, a_star_percentage=20, force=force
            )
        except ScholarlyError as exc:
            log.error("Failed to download AIS scores.", exc_info=exc)

            UEFISCDI_DB_FILE.unlink()
            ctx.exit(1)

    # }}}

    # {{{ excludes

    from uvt_scholarly.excludes import EXCLUDES_DB_FILE, store_excludes

    if EXCLUDES_DB_FILE.is_file():
        if force:
            log.info("Clearing database: '%s'.", EXCLUDES_DB_FILE)
            EXCLUDES_DB_FILE.unlink()
        else:
            log.warning("Database already exists: '%s'", EXCLUDES_DB_FILE)

    if not EXCLUDES_DB_FILE.is_file():
        try:
            store_excludes(EXCLUDES_DB_FILE, force=force)
        except ScholarlyError as exc:
            log.error("Failed to download exclusion lists.", exc_info=exc)

            EXCLUDES_DB_FILE.unlink()
            ctx.exit(1)

    # }}}

    # {{{ SENSE

    from uvt_scholarly.sense import SENSE_DB_FILE, store_sense_classification

    if SENSE_DB_FILE.is_file():
        if force:
            log.info("Clearing database: '%s'.", SENSE_DB_FILE)
            SENSE_DB_FILE.unlink()
        else:
            log.warning("Database already exists: '%s'", SENSE_DB_FILE)

    if not SENSE_DB_FILE.is_file():
        try:
            store_sense_classification(SENSE_DB_FILE, force=force)
        except ScholarlyError as exc:
            log.error("Failed to download SENSE classifications.", exc_info=exc)
            ctx.exit(1)

    # }}}

    # {{{ QS

    qs_xlsx = os.environ.get("UVT_SCHOLARLY_QS_XLSX")
    if qs_xlsx is not None:
        qs_file = pathlib.Path(qs_xlsx)
        if qs_file.is_file():
            from uvt_scholarly.qs import QS_DB_FILE, store_qs_ranking

            if QS_DB_FILE.is_file():
                if force:
                    log.info("Clearing database: '%s'.", QS_DB_FILE)
                    QS_DB_FILE.unlink()
                else:
                    log.warning("Database already exists: '%s'", QS_DB_FILE)

            if not QS_DB_FILE.is_file():
                try:
                    store_qs_ranking(qs_file, QS_DB_FILE, force=force)
                except (ScholarlyError, ValueError) as exc:
                    log.error("Failed to process QS rankings.", exc_info=exc)
                    ctx.exit(1)
        else:
            log.warning(
                "'UVT_SCHOLARLY_QS_XLSX' does not point to a file: '%s'.", qs_xlsx
            )

    # }}}


# }}}


# {{{ math


@main.group("math")
@click.help_option("-h", "--help")
@click.pass_context
def math(ctx: click.Context) -> None:
    """Generate documents based on citation data for the Mathematics Department."""


@math.command("generate")
@click.help_option("-h", "--help")
@click.argument(
    "filename",
    type=click.Path(exists=True, dir_okay=False, path_type=pathlib.Path),
)
@click.option(
    "--outfile",
    type=click.Path(dir_okay=False, path_type=pathlib.Path),
    default=None,
    help="The file name for the generated documents",
)
@click.option(
    "--force-exclude",
    is_flag=True,
    default=False,
    help="Exclude publications from journals and publishers on the exclusion lists",
)
@click.option(
    "-f",
    "--force",
    is_flag=True,
    default=False,
    help="Overwrite generated file if it exists",
)
@click.pass_context
def math_generate(
    ctx: click.Context,
    filename: pathlib.Path,
    outfile: pathlib.Path | None,
    force_exclude: bool,  # ruff:ignore[boolean-annotated-positional-parameter]
    force: bool,  # ruff:ignore[boolean-annotated-positional-parameter]
) -> None:
    """Generate citation data for the Mathematics Department."""

    from uvt_scholarly.export.math import PAST_YEAR_CUTOFF
    from uvt_scholarly.uefiscdi import UEFISCDI_DATABASE_URL, UEFISCDI_DB_FILE

    if not UEFISCDI_DB_FILE.exists():
        log.error("UEFISCDI database file does not exist: '%s'.", UEFISCDI_DB_FILE)
        log.info("Run 'uvtscholarly download' to generate the database.")
        ctx.exit(1)

    submission_year = datetime.now().year
    window = (submission_year - PAST_YEAR_CUTOFF, submission_year)
    required_years = set(range(*window))
    if missing := required_years - set(UEFISCDI_DATABASE_URL):
        log.error(
            "UEFISCDI database URL is missing required years: %s.",
            ", ".join(str(year) for year in sorted(missing)),
        )
        ctx.exit(1)

    from uvt_scholarly.metadata import POSITION_TO_ID, read_candidate

    candidate = read_candidate(filename)

    if outfile is None:
        basename = f"math-{candidate.last_name}-{POSITION_TO_ID[candidate.target]}.tex"
        outfile = pathlib.Path(basename.lower().replace(" ", "-"))

    if not force and outfile.exists():
        log.error("File already exists (use --force to overwrite): '%s'.", outfile)
        ctx.exit(1)

    from uvt_scholarly.citations import add_cited_by
    from uvt_scholarly.excludes import (
        EXCLUDES_DB_FILE,
        exclude_publications,
        load_excludes,
        store_excludes,
    )

    if force_exclude and not EXCLUDES_DB_FILE.exists():
        store_excludes(EXCLUDES_DB_FILE)

    if force_exclude:
        excluded_journals, excluded_publishers = load_excludes(EXCLUDES_DB_FILE)

    from uvt_scholarly.scores import add_journal_quartiles, add_journal_scores
    from uvt_scholarly.uefiscdi.ais import ArticleInfluenceScoreDatabase

    # clean up publications
    with ArticleInfluenceScoreDatabase(UEFISCDI_DB_FILE) as db:
        if missing := required_years - db.available_years():
            log.error(
                "UEFISCDI database is missing required years: %s.",
                ", ".join(str(year) for year in sorted(missing)),
            )
            log.info("Run 'uvtscholarly download --force' to regenerate the database.")
            ctx.exit(1)

        pubs = candidate.publications
        if force_exclude:
            pubs = exclude_publications(pubs, excluded_journals, excluded_publishers)

        pubs = add_journal_scores(pubs, db, window=window)
        pubs = add_journal_quartiles(pubs, db, window=window)

        # add citations
        cites = candidate.citations
        if cites:
            if force_exclude:
                cites = exclude_publications(
                    cites, excluded_journals, excluded_publishers
                )

            cites = add_journal_scores(cites, db, window=window)
            cites = add_journal_quartiles(cites, db, window=window)

            pubs = add_cited_by(pubs, cites)

    candidate = replace(candidate, publications=pubs, citations=cites)

    log.info(
        "Candidate '%s': Imported %d publications.",
        candidate.last_name,
        len(candidate.publications),
    )
    log.info(
        "Candidate '%s': Imported %d citations.",
        candidate.last_name,
        len(candidate.citations),
    )
    log.info(
        "Candidate '%s': Imported %d grants.",
        candidate.last_name,
        len(candidate.grants),
    )

    # export
    if outfile.suffix == ".tex":
        from uvt_scholarly.export.math import export_publications_latex

        export_publications_latex(outfile, candidate, overwrite=force)
    elif outfile.suffix == ".csv":
        from uvt_scholarly.export.math import export_publications_csv

        export_publications_csv(outfile, candidate, overwrite=force)
    else:
        log.error("Unsupported file format '%s'.", outfile)
        ctx.exit(1)

    log.info("Generated file: '%s'.", outfile)


# }}}


# {{{ cs


@main.group("cs")
@click.help_option("-h", "--help")
@click.pass_context
def cs(ctx: click.Context) -> None:
    """Generate documents based on citation data for the Computer Science Department."""


@cs.command("generate")
@click.help_option("-h", "--help")
@click.argument(
    "filename",
    type=click.Path(exists=True, dir_okay=False, path_type=pathlib.Path),
)
@click.option(
    "--outfile",
    type=click.Path(dir_okay=False, path_type=pathlib.Path),
    default=None,
    help="The file name for the generated documents",
)
@click.option(
    "--force-exclude",
    is_flag=True,
    default=False,
    help="Exclude publications from journals and publishers on the exclusion lists",
)
@click.option(
    "-f",
    "--force",
    is_flag=True,
    default=False,
    help="Overwrite generated file if it exists",
)
@click.pass_context
def cs_generate(
    ctx: click.Context,
    filename: pathlib.Path,
    outfile: pathlib.Path | None,
    force_exclude: bool,  # ruff:ignore[boolean-annotated-positional-parameter]
    force: bool,  # ruff:ignore[boolean-annotated-positional-parameter]
) -> None:
    """Generate citation data for the Computer Science Department."""

    from uvt_scholarly.uefiscdi import UEFISCDI_DB_FILE

    if not UEFISCDI_DB_FILE.exists():
        log.error("UEFISCDI database file does not exist: '%s'.", UEFISCDI_DB_FILE)
        log.info("Run 'uvtscholarly download' to generate the database.")
        ctx.exit(1)

    from uvt_scholarly.metadata import POSITION_TO_ID, read_candidate

    candidate = read_candidate(filename)

    if outfile is None:
        basename = f"cs-{candidate.last_name}-{POSITION_TO_ID[candidate.target]}.tex"
        outfile = pathlib.Path(f"cs-{basename}.csv")

    if not force and outfile.exists():
        log.error("File already exists (use --force to overwrite): '%s'.", outfile)
        ctx.exit(1)

    from uvt_scholarly.citations import add_cited_by
    from uvt_scholarly.excludes import (
        EXCLUDES_DB_FILE,
        exclude_publications,
        load_excludes,
        store_excludes,
    )
    from uvt_scholarly.scores import add_journal_category

    if force_exclude and not EXCLUDES_DB_FILE.exists():
        store_excludes(EXCLUDES_DB_FILE)

    if force_exclude:
        excluded_journals, excluded_publishers = load_excludes(EXCLUDES_DB_FILE)

    from uvt_scholarly.uefiscdi.ais import ArticleInfluenceScoreDatabase

    with ArticleInfluenceScoreDatabase(UEFISCDI_DB_FILE) as db:
        if not db.available_years():
            log.error(
                "UEFISCDI database does not contain any years: '%s'.",
                UEFISCDI_DB_FILE,
            )
            log.info("Run 'uvtscholarly download --force' to regenerate the database.")
            ctx.exit(1)

        # clean up publications
        pubs = candidate.publications
        if force_exclude:
            pubs = exclude_publications(pubs, excluded_journals, excluded_publishers)

        pubs = add_journal_category(pubs, db)

        # add citations
        cites = candidate.citations
        if cites:
            if force_exclude:
                cites = exclude_publications(
                    cites, excluded_journals, excluded_publishers
                )

            cites = add_journal_category(cites, db)

            pubs = add_cited_by(pubs, cites)

    candidate = replace(candidate, publications=pubs, citations=cites)

    if outfile.suffix == ".csv":
        from uvt_scholarly.export.cs import export_publications_csv

        export_publications_csv(outfile, candidate, overwrite=force)
    elif outfile.suffix == ".tex":
        from uvt_scholarly.export.cs import export_publications_latex

        export_publications_latex(outfile, candidate, overwrite=force)
    else:
        log.error("Unsupported file format '%s'.", outfile)
        ctx.exit(1)

    log.info("Generated file: '%s'.", outfile)


# }}}


# {{{ wos


@main.group("wos")
@click.help_option("-h", "--help")
@click.pass_context
def wos(ctx: click.Context) -> None:
    """Utilities for pre-processing Web of Science data."""


@wos.command("merge")
@click.help_option("-h", "--help")
@click.argument(
    "paths",
    nargs=-1,
    type=click.Path(exists=True, path_type=pathlib.Path),
)
@click.option(
    "--outfile",
    type=click.Path(dir_okay=False, path_type=pathlib.Path),
    default=None,
    help="The file name for the generated documents",
)
@click.option(
    "-f",
    "--force",
    is_flag=True,
    default=False,
    help="Overwrite generated file if it exists",
)
@click.pass_context
def wos_merge(
    ctx: click.Context,
    paths: tuple[pathlib.Path, ...],
    outfile: pathlib.Path | None,
    force: bool,  # ruff:ignore[boolean-annotated-positional-parameter]
) -> None:
    """Merge multiple Web of Science exports."""

    if not paths:
        log.error("Must give files or directories containing files to merge.")
        ctx.exit(1)

    filenames = []
    for path in paths:
        if path.is_dir():
            filenames.extend(f for f in path.iterdir() if f.is_file())
        else:
            filenames.append(path)

    if not filenames:
        log.error("No files found in given paths: %s", paths)
        ctx.exit(1)

    ext = filenames[0].suffix
    if any(f.suffix != ext for f in filenames):
        log.error("Expected all files to have the same extension '%s'.", ext)
        for i, f in enumerate(filenames):
            log.info("    %d. %s", i, f)

        ctx.exit(1)

    if outfile is None:
        outfile = pathlib.Path(f"{filenames[0].stem}.merge{ext}")

    if not force and outfile.exists():
        log.error("File already exists (use --force to overwrite): '%s'.", outfile)
        ctx.exit(1)

    from uvt_scholarly.wos import merge_csv_files

    if ext in {".txt", ".csv"}:
        merge_csv_files(filenames, outfile, overwrite=force)
    else:
        log.error("Unsupported extension '%s'.", ext)
        ctx.exit(1)

    log.info("Merged file into '%s'.", outfile)


@wos.command("filter")
@click.help_option("-h", "--help")
@click.argument(
    "filename",
    type=click.Path(exists=True, dir_okay=False, path_type=pathlib.Path),
)
@click.option(
    "--outfile",
    type=click.Path(dir_okay=False, path_type=pathlib.Path),
    default=None,
    help="The file name for the generated documents",
)
@click.option(
    "-f",
    "--force",
    is_flag=True,
    default=False,
    help="Overwrite generated file if it exists",
)
@click.pass_context
def wos_filter(
    ctx: click.Context,
    filename: pathlib.Path,
    outfile: pathlib.Path | None,
    force: bool,  # ruff:ignore[boolean-annotated-positional-parameter]
) -> None:
    """Remove publications that have invalid metadata."""

    if outfile is None:
        outfile = filename

    if not force and outfile.exists():
        log.error("File already exists (use --force to overwrite): '%s'.", outfile)
        ctx.exit(1)

    from uvt_scholarly.uefiscdi import UEFISCDI_DB_FILE

    if filename.suffix in {".txt", ".csv"}:
        from uvt_scholarly.uefiscdi.ais import ArticleInfluenceScoreDatabase
        from uvt_scholarly.wos import filter_csv_publications

        submission_year = datetime.now().year
        window = (submission_year - 5, submission_year)
        with ArticleInfluenceScoreDatabase(UEFISCDI_DB_FILE) as db:
            filter_csv_publications(
                filename,
                outfile,
                db=db,
                window=window,
                overwrite=force,
            )
    else:
        log.error("Unsupported file format: '%s'.", filename)
        ctx.exit(1)


# }}}


if __name__ == "__main__":
    import sys

    sys.exit(main())
