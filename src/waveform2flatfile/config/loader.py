"""Read a TOML configuration file into a validated `Config`."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from waveform2flatfile.config.schema import (
    Config,
    ConfigError,
    FlatfileConfig,
    Grid,
    IntensityMeasureConfig,
    ProcessingConfig,
    RunConfig,
    SourceConfig,
)

_SQLITE_PREFIX = "sqlite:///"


def load_config(path: str | Path) -> Config:
    """Load and validate a TOML configuration file.

    Relative paths in the file are resolved against the file's directory.
    """
    path = Path(path).resolve()
    with path.open("rb") as fh:
        try:
            raw = tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{path}: {exc}") from exc
    return parse_config(raw, base_dir=path.parent, source_file=path)


def parse_config(
    raw: dict[str, Any], base_dir: Path | None = None, source_file: Path | None = None
) -> Config:
    """Build a `Config` from an already-parsed TOML dict.

    Parameters:

    - `raw`: the TOML content, e.g. from `tomllib.load`.
    - `base_dir`: folder against which relative paths are resolved
      (default: the current directory).
    - `source_file`: the file `raw` came from, kept in `Config.source_file`.

    Raises `ConfigError` for missing or invalid values.
    """
    base_dir = Path(base_dir or Path.cwd())

    run_raw = _table(raw, "run")
    workdir = _resolve(base_dir, run_raw.get("workdir", "./wv2ff_run"))

    sources_raw = raw.get("sources", [])
    if not isinstance(sources_raw, list) or not sources_raw:
        raise ConfigError("at least one [[sources]] entry is required")
    sources = []
    for i, src in enumerate(sources_raw):
        src = dict(src)
        stype = _require(src, "type", f"sources[{i}]")
        name = src.pop("name", f"{stype}_{i}")
        src.pop("type")
        if stype in FILE_SOURCES and "records" in src:
            src["records"] = _resolve(base_dir, Path(src["records"]).expanduser())
        sources.append(SourceConfig(type=stype, name=name, options=src))
    names = [s.name for s in sources]
    if len(set(names)) != len(names):
        raise ConfigError(f"source names must be unique, got {names}")

    # a database is needed unless every source reads its records from files
    if "db" in run_raw or any(s.type not in FILE_SOURCES for s in sources):
        db = resolve_db_url(_require(run_raw, "db", "run"), base_dir)
    else:
        db = None
    run = RunConfig(workdir=workdir, db=db)

    processing = ProcessingConfig.from_dict(_table(raw, "processing", required=False))

    im_raw = _table(raw, "intensity_measures", required=False)
    unknown = set(im_raw) - {"fas_frequencies", "sd_periods", *IM_SCALARS}
    if unknown:
        raise ConfigError(f"[intensity_measures]: unknown key(s) {sorted(unknown)}")
    im_kwargs: dict[str, Any] = {}
    for key in ("fas_frequencies", "sd_periods"):
        if key in im_raw:  # otherwise the defaults in `schema` apply
            im_kwargs[key] = Grid.from_toml(im_raw[key], f"intensity_measures.{key}")
    for key, convert in IM_SCALARS.items():
        if key in im_raw:  # otherwise the defaults in `schema` apply
            im_kwargs[key] = convert(im_raw[key], f"intensity_measures.{key}")
    ims = IntensityMeasureConfig(**im_kwargs)

    ff_raw = _table(raw, "flatfile")
    flatfile = FlatfileConfig(
        path=_resolve(base_dir, _require(ff_raw, "path", "flatfile")),
        format=ff_raw.get("format", "csv"),
        include_quality_columns=bool(ff_raw.get("include_quality_columns", True)),
        vs30_table=(_resolve(base_dir, ff_raw["vs30_table"]) if "vs30_table" in ff_raw else None),
        processed_waveforms_dir=(
            _resolve(base_dir, ff_raw["processed_waveforms_dir"])
            if ff_raw.get("processed_waveforms_dir")
            else None
        ),
    )

    return Config(
        source_file=source_file,
        run=run,
        sources=tuple(sources),
        processing=processing,
        intensity_measures=ims,
        flatfile=flatfile,
    )


FILE_SOURCES = frozenset({"local_mseed"})
"""Source types that read records from files, without the database."""


def _as_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{name} must be a number, got {value!r}")
    return float(value)


def _as_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{name} must be true or false, got {value!r}")
    return value


IM_SCALARS = {
    "damping": _as_float,
    "bandwidth": _as_float,
    "normalize": _as_bool,
    "simplified": _as_bool,
    "sdrot_percentile": _as_float,
}
"""Scalar `[intensity_measures]` settings and how each is read."""


def resolve_db_url(db: str, base_dir: Path) -> str:
    """Make a relative SQLite URL absolute with respect to `base_dir`.

    Other database URLs (e.g. Postgres) are returned unchanged.
    """
    if db.startswith(_SQLITE_PREFIX):
        db_path = Path(db[len(_SQLITE_PREFIX) :])
        if not db_path.is_absolute():
            db_path = (base_dir / db_path).resolve()
        return f"{_SQLITE_PREFIX}{db_path}"
    return db


def _resolve(base_dir: Path, value: str | Path) -> Path:
    p = Path(value).expanduser()
    return p if p.is_absolute() else (base_dir / p).resolve()


def _table(raw: dict[str, Any], key: str, required: bool = True) -> dict[str, Any]:
    if key not in raw:
        if required:
            raise ConfigError(f"missing [{key}] table")
        return {}
    value = raw[key]
    if not isinstance(value, dict):
        raise ConfigError(f"[{key}] must be a table")
    return dict(value)


def _require(table: dict[str, Any], key: str, where: str) -> Any:
    if key not in table:
        raise ConfigError(f"missing required key '{key}' in [{where}]")
    return table[key]
