# Flatfile columns

The flatfile is a CSV
file with one row per record (`wfid`): one event recorded by one sensor of
one station. Re-running merges new rows into an existing flatfile; a record
processed again replaces its old row. Rows are sorted by event time.

## Columns

Metadata ([`columns.METADATA_COLUMNS`][waveform2flatfile.flatfile.columns.METADATA_COLUMNS]):

| Column | Units | Description |
|--------|-------|-------------|
| `wfid` | | Record ID: `<event_id>_<network>.<station>.<location>.<instrument>` |
| `event_id` | | Event ID from the FDSN event catalogue |
| `event_time` | UTC | Origin time, ISO 8601 |
| `event_longitude`, `event_latitude` | ° | Epicentre |
| `hypocentral_depth` | km | Depth, positive down |
| `preferred_magnitude` | | Preferred magnitude of the catalogue |
| `magnitude_type` | | e.g. ML, Mw |
| `magnitude_agency` | | Agency of the preferred magnitude (QuakeML), "" if unknown |
| `site_id` | | `<network>.<station>.<location>.<instrument>`: one sensor position |
| `network`, `station`, `location` | | FDSN codes (`location` may be empty) |
| `channel` | | Band and instrument code, e.g. HN, HH |
| `station_longitude`, `station_latitude` | ° | Station coordinates |
| `station_elevation` | m | Station elevation above sea level |
| `sensor_depth` | m | Sensor depth below the surface (StationXML channel depth) |
| `vs30` | m/s | Vs30 from the ESM station list or your `vs30_table` |
| `vs30_source` | | How the Vs30 was obtained |
| `vs30_measured` | | True if measured, False if inferred, empty if unknown |
| `repi` | km | Epicentral distance (WGS84) |
| `rhypo` | km | Hypocentral distance, to the station at sea level |

Intensity measures (see [Intensity measures](intensity-measures.md)), all from the processed
horizontal components:

| Column | Units | Description |
|--------|-------|-------------|
| `PGA` | cm/s² | Peak ground acceleration, RotD50 |
| `PGV` | cm/s | Peak ground velocity, RotD50 |
| `EAS(<f>)` | cm/s | Effective amplitude spectrum at frequency `<f>` Hz |
| `Sd(<T>)` | cm | Displacement response spectrum at period `<T>` s, RotD50, 5 % damping |

The frequencies and periods in the column names have four significant digits
([`columns.format_value`][waveform2flatfile.flatfile.columns.format_value]), e.g. `Sd(0.01)`, `EAS(1.0)`.

Processing ([`columns.QUALITY_COLUMNS`][waveform2flatfile.flatfile.columns.QUALITY_COLUMNS], unless
`[flatfile] include_quality_columns = false`; see
[Processing workflow](processing.md)):

| Column | Units | Description |
|--------|-------|-------------|
| `n_components` | | Components used: 3, or 2 if the vertical was dropped or missing |
| `lowcut_EW`, `highcut_EW` | Hz | Bandpass corners of the east component |
| `lowcut_NS`, `highcut_NS` | Hz | Bandpass corners of the north component |
| `lowcut_Z`, `highcut_Z` | Hz | Bandpass corners of the vertical; empty if dropped |
| `vertical_snr_ok` | | False if the vertical failed the SNR test (and was dropped) |
| `usable_fmin` | Hz | Lowest usable frequency: max(`lowcut_EW`, `lowcut_NS`) |
| `usable_fmax` | Hz | Highest usable frequency: min(`highcut_EW`, `highcut_NS`) |
| `snr_window` | | Noise/signal window method: "distance" or "energy" |

`EAS` and `Sd` are written at every frequency and period: use only those
inside [`usable_fmin`, `usable_fmax`] (for Sd, $1/T$ inside the band).

Last, only when `[flatfile] processed_waveforms_dir` is set:

| Column | Description |
|--------|-------------|
| `processed_waveform` | Path of the record's processed miniSEED file, relative to the flatfile's folder |

## Modules

- [`columns`][waveform2flatfile.flatfile.columns]: the column names and their order;
- [`row`][waveform2flatfile.flatfile.row]: [`row.make_row`][waveform2flatfile.flatfile.row.make_row], the stream2segment processing function that turns
  one record into one row;
- [`waveforms`][waveform2flatfile.flatfile.waveforms]: export of the processed records to miniSEED;
- [`writer`][waveform2flatfile.flatfile.writer]: writing and merging the CSV.
