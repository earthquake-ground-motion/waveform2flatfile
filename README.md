<p align="center">
  <img src="docs/assets/logo.png" alt="waveform2flatfile" width="360"/>
</p>

<p align="center">
  <a href="https://github.com/earthquake-ground-motion/waveform2flatfile/actions/workflows/tests.yml"><img src="https://github.com/earthquake-ground-motion/waveform2flatfile/actions/workflows/tests.yml/badge.svg" alt="tests"/></a>
  <a href="https://github.com/earthquake-ground-motion/waveform2flatfile/actions/workflows/docs.yml"><img src="https://github.com/earthquake-ground-motion/waveform2flatfile/actions/workflows/docs.yml/badge.svg" alt="docs"/></a>
</p>

# waveform2flatfile
<!-- --8<-- [start:docs] -->
Python tools for downloading and processing seismic waveform data to prepare ground motion flatfiles.

Documentation: <https://earthquake-ground-motion.github.io/waveform2flatfile/>
(once the repository is public; see [Development](#development) to build it
locally).

> **Status: pre-alpha.** FDSN download (event-first and station-first), the
> flatfile metadata columns, station Vs30, the CSV writer and the intensity
> measures (RotD50 PGA, PGV and Sd(T); EAS with optional Konno-Ohmachi
> smoothing), the record processing chain and the ingestion of processed
> local miniSEED records work.

## What it does

1. **Collect records** into a [stream2segment](https://github.com/rizac/stream2segment)
   database from FDSN web services (EIDA, IRIS, ...), and/or read records
   that are already processed from local miniSEED files (e.g. private
   networks).
2. **Process** each 3-component station record: saturation check,
   instrument correction to acceleration, rotation to Z/N/E, and an acausal
   Butterworth bandpass whose corners are picked per component from the
   smoothed signal-to-noise ratio (noise and signal windows by distance or by
   energy, set in `[processing]`).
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

stream2segment is installed from GitHub, following its `dev2` branch (see
`[tool.uv.sources]` in `pyproject.toml`;
`uv lock --upgrade-package stream2segment` picks up new commits). To develop
against a local clone instead, change that entry to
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
* `local_mseed`: records that are already processed, as miniSEED files (one
  per record, acceleration in cm/s² by default, `units = "m/s^2"` otherwise)
  listed in a CSV with the flatfile's metadata columns plus a
  `processed_waveform` column (the miniSEED path relative to the CSV). No
  database or download is used: the records are checked and only the
  intensity measures are computed. A flatfile written with
  `processed_waveforms_dir` set has exactly this layout, so it can be read
  back as a `local_mseed` source.
  Give `usable_fmin` and `usable_fmax` (or the horizontal corners
  `lowcut_EW`, `lowcut_NS`, `highcut_EW`, `highcut_NS`, from which they are
  derived) so the flatfile records each record's usable band.

The flatfile is CSV. Re-running merges new records into it, keeping one row
per `wfid` (`<event_id>_<network>.<station>.<location>.<instrument>`), so
sensors at different depths of one station, and co-located sensors (e.g. HH
and HN), are separate rows. Records are skipped, with the reason in
`process.log`, when a horizontal component is missing, has gaps, is
saturated or has no band with SNR above `snr_threshold`. A record whose
vertical alone fails the SNR test is kept, with `vertical_snr_ok = False`.
The corner frequencies are written to the flatfile (`lowcut_*`, `highcut_*`);
`usable_fmin` and `usable_fmax` give the band where both horizontals are
reliable. Sd and EAS are written at every period and frequency: filter them
with that band downstream.

The processed records are not stored in the database, which keeps only the
raw data: every run processes them again. To keep them, set
`[flatfile] processed_waveforms_dir`; each record is then written there as
`<wfid>.mseed` (filtered acceleration in cm/s², 64-bit floats). See
`examples/notebooks/process_one_record.py` for processing a single record
and comparing it with the unprocessed one.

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
uv run ruff check .           # lint
uv run ruff format .          # format
```

The workflow `.github/workflows/tests.yml` runs the same checks on every pull
request and push to `main`: `ruff check` and `ruff format --check`, then the
tests (with coverage) on Python 3.12, 3.13 and 3.14 on Linux and on Python
3.12 on macOS. Dependencies are installed from `uv.lock` with `--locked`, so
after changing `pyproject.toml` run `uv lock` and commit `uv.lock` too.

The documentation is built with [MkDocs](https://www.mkdocs.org) (default
theme, dark mode) and [mkdocstrings](https://mkdocstrings.github.io):

```console
uv sync --group docs          # once: MkDocs, mkdocstrings, pymdown-extensions
uv run mkdocs serve           # live preview at http://127.0.0.1:8000
uv run mkdocs build --strict  # static site in site/
```

The guide pages are Markdown files in `docs/guide/`; the API reference pages
in `docs/reference/` are generated from the docstrings. This README is the
front page (`docs/index.md` includes it). The workflow
`.github/workflows/docs.yml` builds the documentation on every pull request
and publishes it to GitHub Pages from `main` once the repository is public
(Settings > Pages > Source: GitHub Actions).

<!-- --8<-- [end:docs] -->

## Licence

GPL-3.0-or-later, see [LICENSE](https://github.com/earthquake-ground-motion/waveform2flatfile/blob/main/LICENSE).
