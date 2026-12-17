# Data sources

Each `[[sources]]` entry of the configuration has a `type`, a unique `name`
and the options of its type. The sources are run in the order given, and one
run can combine several (e.g. public FDSN data and a private network).

| `type` | Records | Database | Processing chain |
|--------|---------|----------|------------------|
| `fdsn` | Downloaded event by event (stream2segment's own model) | yes | yes |
| `fdsn_site` | Downloaded station-first around a site | yes | yes |
| `local_mseed` | Processed miniSEED files listed in a CSV | no | no: intensity measures only |

```mermaid
flowchart LR
    T[config.toml] --> S1[fdsn / fdsn_site sources]
    S1 -->|download| DB[(stream2segment database)]
    DB -->|one record at a time| P[processing chain + IMs]
    T --> S2[local_mseed sources]
    S2 -->|IMs only| F[flatfile.csv]
    P --> F
    P -.->|optional| M[processed miniSEED]
```

## `fdsn`: event-first download

```toml
[[sources]]
type = "fdsn"
name = "public"
# template = "./my_download_template.yaml"   # default: stream2segment's own

[sources.download]       # any key of the stream2segment download YAML
starttime = 2024-01-01T00:00:00
endtime = 2024-12-31T23:59:59
events_url = "https://seismicportal.eu/fdsnws/event/1/query"
minmagnitude = 3.0
channel = ["HH?", "HN?"]
data_url = ["eida", "iris"]
time_window = [-2.0, 3.0]   # minutes around P; the noise window needs time before P
```

The `[sources.download]` table is merged over the template and written to
`<workdir>/<name>.download.yaml`; see `s2s init` for every stream2segment
option, and [`FDSNSource`][waveform2flatfile.sources.fdsn.FDSNSource].

## `fdsn_site`: station-first download for a site

Finds the stations within `station_radius_km` of the site, then downloads
every event within `event_radius_km` of any of them. The station list is
saved to `<workdir>/<name>.stations.csv` and processing keeps only those
stations.

| Option | Default | Description |
|--------|---------|-------------|
| `latitude`, `longitude` | required | The site (°) |
| `starttime`, `endtime` | required | Time span of the events and stations |
| `station_radius_km` | 100 | Station search radius around the site |
| `event_radius_km` | 150 | Event search radius around each station |
| `minmagnitude`, `maxmagnitude`, `mindepth`, `maxdepth` | none | Event limits |
| `channels` | `[processing] instruments` + "?" | Channels to download |
| `data_url` | `["eida", "iris"]` | Station and waveform services |
| `events_url` | template's | FDSN event service |
| `template` | stream2segment's | Download YAML template |
| `[sources.download]` | | Further stream2segment overrides |

See `examples/vendenheim/config.toml` and
[`FDSNSiteSource`][waveform2flatfile.sources.fdsn.FDSNSiteSource].

## `local_mseed`: processed records from miniSEED

Records that are already processed skip the database and the processing
chain; only the intensity measures are computed. See
[Processed miniSEED records](local-mseed.md).

## Adding a source type

A source is a class registered in
[`SOURCES`][waveform2flatfile.sources.base.SOURCES] (see
[`Source`][waveform2flatfile.sources.base.Source]):

```python
from waveform2flatfile.sources.base import SOURCES


@SOURCES.register("my_source")
class MySource:
    uses_database = True

    def __init__(self, source, config):
        self.source, self.config = source, config

    def populate(self) -> int:
        # write raw records into the stream2segment database
        return n_written
```
