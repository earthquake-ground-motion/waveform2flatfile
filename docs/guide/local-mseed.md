# Processed miniSEED records

Records that are already processed (filtered acceleration) can be added to a
flatfile without the database: each one is read, checked and passed straight
to the intensity measures. No P arrival or instrument response is needed.

```toml
[[sources]]
type = "local_mseed"
name = "private_network"
records = "./private_records/records.csv"   # relative to the config file
# units = "cm/s^2"   # or "m/s^2"
```

When every source is `local_mseed`, `[run] db` can be left out. See
[`LocalMseedSource`][waveform2flatfile.sources.local_mseed.LocalMseedSource].

## The records CSV

One row per record, with the [flatfile's metadata columns](flatfile.md) plus
`processed_waveform`, the path of the record's miniSEED file relative to the
CSV's folder. A flatfile written by `wv2ff run` with
`[flatfile] processed_waveforms_dir` set is such a CSV, so records can be
exported and ingested again ("roundtrip").

| Column | Required | If blank or missing |
|--------|----------|---------------------|
| `event_id`, `event_time`, `event_longitude`, `event_latitude`, `hypocentral_depth`, `preferred_magnitude` | yes | |
| `network`, `station`, `location`, `channel` | yes | (`location` may be empty; `channel` is the band + instrument code, e.g. HN) |
| `station_longitude`, `station_latitude` | yes | |
| `processed_waveform` | yes | |
| `wfid`, `site_id` | no | Built from the identifiers |
| `repi`, `rhypo` | no | Computed from the coordinates |
| `vs30`, `vs30_source`, `vs30_measured` | no | Taken from the Vs30 table (`[flatfile] vs30_table` or the ESM list) |
| `magnitude_type`, `magnitude_agency`, `station_elevation`, `sensor_depth` | no | Left empty |
| `lowcut_EW`, `highcut_EW`, `lowcut_NS`, `highcut_NS`, `lowcut_Z`, `highcut_Z`, `vertical_snr_ok`, `snr_window` | no | Left empty |
| `usable_fmin`, `usable_fmax` | no | From the horizontal corners: max(`lowcut_EW`, `lowcut_NS`) and min(`highcut_EW`, `highcut_NS`) |

`n_components` is counted from the miniSEED file. Give the usable band, or
the corner frequencies of the filter you applied, so that downstream users
know which Sd and EAS values to trust.

Example:

```text
event_id,event_time,event_longitude,event_latitude,hypocentral_depth,preferred_magnitude,network,station,location,channel,station_longitude,station_latitude,usable_fmin,usable_fmax,processed_waveform
ev001,2021-06-26T03:00:09,7.80,48.67,5.0,3.9,XX,ST01,00,HN,7.71,48.60,0.4,25.0,waveforms/ev001_XX.ST01.00.HN.mseed
```

## The miniSEED files

One file per record with the N and E components (Z optional) as acceleration
in `units` (default cm/s², as exported), with the same sampling rate. The
components are trimmed to their common time span. Records with a missing
horizontal component, gaps or no common span, and missing files, are skipped
with a warning.
