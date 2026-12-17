"""Run orchestration: sources -> database -> processing -> flatfile."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from waveform2flatfile.config.schema import Config
from waveform2flatfile.flatfile.columns import build_columns
from waveform2flatfile.ims import INTENSITY_MEASURES
from waveform2flatfile.metadata.site import resolve_vs30_sites
from waveform2flatfile.sources import SOURCES

logger = logging.getLogger(__name__)


def flatfile_columns(config: Config) -> list[str]:
    """All flatfile columns for this configuration, in order."""
    from waveform2flatfile.flatfile.row import IM_NAMES

    im_cols: list[str] = []
    for name in IM_NAMES:
        im_cols += INTENSITY_MEASURES.get(name).columns(config.intensity_measures)
    return build_columns(im_cols, config.flatfile.include_quality_columns)


def check_sources(config: Config) -> None:
    """Fail early if a configured source type is not registered."""
    for src in config.sources:
        SOURCES.get(src.type)


def build_sources(config: Config) -> list[Any]:
    return [SOURCES.get(src.type)(src, config) for src in config.sources]


def load_event_ids(db_url: str) -> dict[int, str]:
    """Map stream2segment event row id -> catalogue event ID."""
    from sqlalchemy import select
    from stream2segment.io.db import create_engine, models

    engine = create_engine(db_url, check_db_existence=True)
    try:
        with engine.connect() as conn:
            rows = conn.execute(select(models.Event.id, models.Event.eventid)).all()
    finally:
        engine.dispose()
    return {int(i): str(e) for i, e in rows if e}


def allowed_stations(sources: list[Any]) -> set[tuple[str, str]] | None:
    """Union of the station lists of station-first sources; None = no filter."""
    from waveform2flatfile.sources.fdsn import read_stations

    paths = [s.stations_path for s in sources if getattr(s, "stations_path", None)]
    if len(paths) != len(sources):  # some source keeps all its stations
        return None
    stations: set[tuple[str, str]] = set()
    for p in paths:
        if not Path(p).exists():
            raise FileNotFoundError(f"{p} not found: run the download first")
        stations |= read_stations(p)
    return stations


def row_config(config: Config, sources: list[Any]) -> dict[str, Any]:
    """The plain (picklable) dict passed to `flatfile.row.make_row`."""
    ims = config.intensity_measures
    return {
        "instruments": tuple(config.processing.instruments),
        "stations": allowed_stations(sources),
        "event_ids": load_event_ids(config.run.db),
        "include_quality_columns": config.flatfile.include_quality_columns,
        "processed_waveforms_dir": (
            str(config.flatfile.processed_waveforms_dir)
            if config.flatfile.processed_waveforms_dir
            else None
        ),
        "processing": asdict(config.processing),
        "vs30": {
            f"{net}.{sta}": asdict(info)
            for (net, sta), info in resolve_vs30_sites(
                config.flatfile.vs30_table, config.run.workdir
            ).items()
        },
        "intensity_measures": {
            "fas_frequencies": list(ims.fas_frequencies.values),
            "sd_periods": list(ims.sd_periods.values),
            "damping": ims.damping,
            "bandwidth": ims.bandwidth,
            "normalize": ims.normalize,
            "simplified": ims.simplified,
            "sdrot_percentile": ims.sdrot_percentile,
        },
    }


@dataclass
class RunSummary:
    rows_written: int
    flatfile_rows: int
    flatfile: Path


def download(config: Config) -> None:
    """Fill the database from every configured source."""
    config.run.workdir.mkdir(parents=True, exist_ok=True)
    for source in build_sources(config):
        logger.info("source %s: populating database", source.source.name)
        source.populate()


def process(config: Config, verbose: bool = True) -> RunSummary:
    """Build the flatfile from the database."""
    from stream2segment.process import map_segments

    from waveform2flatfile.flatfile.row import make_row
    from waveform2flatfile.flatfile.writer import write_flatfile

    config.run.workdir.mkdir(parents=True, exist_ok=True)
    if config.flatfile.processed_waveforms_dir:
        config.flatfile.processed_waveforms_dir.mkdir(parents=True, exist_ok=True)
    sources = build_sources(config)
    rows = list(
        map_segments(
            make_row,
            config.run.db,
            segments_selection={},
            group_components=True,
            config=row_config(config, sources),
            logfile=str(config.run.workdir / "process.log"),
            verbose=verbose,
            multi_process=config.processing.multi_process,
        )
    )
    frame = write_flatfile(rows, flatfile_columns(config), config.flatfile.path)
    return RunSummary(len(rows), len(frame), config.flatfile.path)


def run(config: Config, download_data: bool = True, verbose: bool = True) -> RunSummary:
    """Populate the database from every source, then build the flatfile."""
    if download_data:
        download(config)
    return process(config, verbose=verbose)
