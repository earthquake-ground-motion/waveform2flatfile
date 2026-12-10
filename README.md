# waveform2flatfile
Python tools for downloading and processing seismic waveform data to prepare ground motion flatfiles

> **Status: pre-alpha.** FDSN download (event-first and station-first), the
> flatfile metadata columns, station Vs30, the CSV writer and the intensity
> measures (RotD50 PGA, PGV and Sd(T); EAS with optional Konno-Ohmachi
> smoothing) work. Records are only minimally corrected (demean, taper,
> instrument response) until the full processing chain is added; local
> miniSEED ingestion is not implemented yet (see the development plan).

## What it does

1. **Collect records** into a [stream2segment](https://github.com/rizac/stream2segment)
   database, from FDSN web services (EIDA, IRIS, ...) and/or from local folders
   of miniSEED files (e.g. private networks).
2. **Process** each 3-component station record (instrument correction,
   rotation, SNR-based bandpass filtering).
3. **Compute intensity measures**: PGA, PGV and Sd(T) (RotD50), Fourier
   amplitude spectra of the two horizontals and their effective amplitude
   spectrum (EAS).
4. **Write a flatfile**: one row per record with event, station, site and
   distance metadata plus all intensity measures.

## Installation (development)

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12, 3.13 or 3.14.

```console
uv sync                       # creates .venv with runtime + dev dependencies
uv sync --group explore       # adds geopandas, jupyter, contextily
uv sync --extra postgres      # only if you use a Postgres database
```

stream2segment is installed from GitHub at a pinned commit of its `dev2`
branch (see `[tool.uv.sources]` in `pyproject.toml`). To develop against a local
clone instead, change that entry to
`stream2segment = { path = "../stream2segment", editable = true }`.

stream2segment declares `psycopg2`, which has to be compiled against Postgres
and fails on a clean machine; `pyproject.toml` drops it via
`override-dependencies`. Use the `postgres` extra if you need Postgres.

## Usage

```console
uv run wv2ff init my_run            # writes a documented my_run/config.toml
uv run wv2ff validate my_run/config.toml
uv run wv2ff run my_run/config.toml
uv run wv2ff run my_run/config.toml --no-download   # only rebuild the flatfile
uv run wv2ff download-vs30 vs30.csv # save the ESM station list as a Vs30 CSV
```

Station Vs30 (`vs30`, `vs30_source`, `vs30_measured`) comes from the
[ESM master station list](https://esm-db.eu/esmws/shakemap/1/masterstationlist.txt),
downloaded at each run (a copy is kept in the run directory and reused if a
later download fails). Your own Vs30 file can be used instead with
`[flatfile] vs30_table`. Stations not in the list get NaN.

Source types:

* `fdsn`: event-first download (stream2segment's own model), configured by a
  `[sources.download]` table of stream2segment overrides.
* `fdsn_site`: station-first download for site studies: stations within
  `station_radius_km` of a site, then every event within `event_radius_km` of
  any of those stations. See `examples/vendenheim/` and `examples/lacq/`
  (`config_trial.toml` is a three-month Vendenheim run for a quick check).

The flatfile is CSV. Re-running merges new records into it, keeping one row
per `wfid` (`<event_id>_<network>.<station>.<location>.<instrument>`), so
sensors at different depths of one station, and co-located sensors (e.g. HH
and HN), are separate rows. Records without both horizontal components, or
with gaps, are skipped and logged in `process.log`.

The run is configured with one TOML file. The `[sources.download]` table of an
`fdsn` source is merged over stream2segment's own `download.yaml` template;
the merged YAML is written to the run directory for reproducibility.

## Package layout

```
src/waveform2flatfile/
  cli.py          `wv2ff` command line
  pipeline.py     sources -> database -> processing -> flatfile
  registry.py     name -> plugin registry for sources and IMs
  config/         TOML loading/validation, stream2segment YAML merge
  sources/        pluggable data sources: fdsn, local_mseed
  processing/     record processing steps and filtering
  ims/            pluggable intensity measures (PGA/PGV, FAS/EAS, Sd)
  metadata/       distances, event and site (Vs30) metadata
  flatfile/       column layout, row construction, writer
  templates/      example config.toml
```

## Development

```console
uv run pytest                 # tests
uv run ruff check src tests   # lint
uv run ruff format src tests  # format
uv run pdoc waveform2flatfile -o docs/   # API documentation
```

## Licence

GPL-3.0-or-later, see [LICENSE](LICENSE).
