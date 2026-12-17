"""Command line interface: `wv2ff <command>`.

Commands: `init`, `validate`, `run`, `download` and `download-vs30`; see the
Command line page of the user guide, or `wv2ff --help`.
"""

from __future__ import annotations

import shutil
from importlib.resources import files
from pathlib import Path

import click

from waveform2flatfile import __version__
from waveform2flatfile.config import ConfigError, load_config


@click.group()
@click.version_option(__version__, prog_name="waveform2flatfile")
def cli() -> None:
    """waveform2flatfile: seismic waveforms to a ground motion flatfile."""


@cli.command()
@click.argument("directory", type=click.Path(file_okay=False, path_type=Path))
@click.option("--force", is_flag=True, help="Overwrite an existing config.toml")
def init(directory: Path, force: bool) -> None:
    """Write a documented example config.toml into DIRECTORY."""
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / "config.toml"
    if dest.exists() and not force:
        raise click.ClickException(f"{dest} exists (use --force to overwrite)")
    src = files("waveform2flatfile").joinpath("templates", "config.toml")
    with src.open("rb") as fin, dest.open("wb") as fout:
        shutil.copyfileobj(fin, fout)
    click.echo(f"Wrote {dest}")


@cli.command()
@click.argument("config", type=click.Path(exists=True, dir_okay=False, path_type=Path))
def validate(config: Path) -> None:
    """Check CONFIG and print a summary of the run it describes."""
    from waveform2flatfile.pipeline import check_sources, flatfile_columns

    try:
        cfg = load_config(config)
        check_sources(cfg)
        columns = flatfile_columns(cfg)
    except (ConfigError, KeyError) as exc:
        raise click.ClickException(str(exc)) from None

    click.echo(f"Config:    {cfg.source_file}")
    click.echo(f"Workdir:   {cfg.run.workdir}")
    click.echo(f"Database:  {cfg.run.db or '(none: file sources only)'}")
    for src in cfg.sources:
        click.echo(f"Source:    {src.name} ({src.type})")
    ims = cfg.intensity_measures
    click.echo(
        f"Grids:     {len(ims.fas_frequencies)} FAS frequencies, "
        f"{len(ims.sd_periods)} Sd periods, damping {ims.damping:g}"
    )
    click.echo(f"Flatfile:  {cfg.flatfile.path} ({cfg.flatfile.format}, {len(columns)} columns)")


def _load(config: Path):
    try:
        return load_config(config)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from None


def _setup_logging() -> None:
    import logging

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@cli.command()
@click.argument("config", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--no-download", is_flag=True, help="Skip the sources; only rebuild the flatfile")
def run(config: Path, no_download: bool) -> None:
    """Download/ingest, process and write the flatfile described by CONFIG."""
    from waveform2flatfile.pipeline import run as run_pipeline

    _setup_logging()
    summary = run_pipeline(_load(config), download_data=not no_download)
    click.echo(
        f"{summary.rows_written} record(s) processed; "
        f"{summary.flatfile} now has {summary.flatfile_rows} row(s)"
    )


@cli.command()
@click.argument("config", type=click.Path(exists=True, dir_okay=False, path_type=Path))
def download(config: Path) -> None:
    """Only fill the database from the sources in CONFIG."""
    from waveform2flatfile.pipeline import download as download_all

    _setup_logging()
    download_all(_load(config))


@cli.command("download-vs30")
@click.argument("output", type=click.Path(dir_okay=False, path_type=Path))
@click.option("--url", default=None, help="Station list URL (default: ESM master station list)")
def download_vs30(output: Path, url: str | None) -> None:
    """Save the ESM station list as a Vs30 CSV, e.g. to edit and use as `vs30_table`."""
    from waveform2flatfile.metadata.site import ESM_STATION_LIST_URL, fetch_esm_station_list

    _setup_logging()
    table = fetch_esm_station_list(url or ESM_STATION_LIST_URL)
    output.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(output, index=False)
    n_measured = int(table["vs30_measured"].sum())
    click.echo(f"{len(table)} station(s), {n_measured} with measured Vs30, written to {output}")


if __name__ == "__main__":
    cli()
