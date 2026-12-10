"""Local miniSEED source: ingest a folder of records into the stream2segment DB.

Phase 5. stream2segment has no ingestion path, so this module will insert
rows directly into its schema (`stream2segment.io.db.models`):

* one `WebService` row with a pseudo URL such as ``file:///<folder>``
  (`Channel.data_webservice_id` is NOT NULL);
* `Event` (+ `QuakeML` when given) rows from an event file in either QuakeML
  or CSV format (both supported);
* `StationXML` and `Channel` rows from StationXML when it is supplied.
  StationXML is optional: records may instead be pre-corrected (already in
  physical units). Then station coordinates and Vs30 come from a station
  table in flatfile column names (`network`, `station`, `station_longitude`,
  `station_latitude`, `vs30`, `vs30_measured`, and optionally
  `station_elevation` (default 0 m) and `vs30_source` (default "")), read
  with `waveform2flatfile.metadata.site.read_station_table`. Its Vs30 values
  take precedence over the ESM station list for those stations. The
  `StationXML.data` column (nullable) stays empty, and the record is flagged
  so processing skips instrument correction;
* `Segment` + `MiniSeed` rows, one per channel and event, with the noise and
  signal windows computed from a P arrival (picked or travel-time based).

Records already present (same event and channel) are skipped.
"""

from __future__ import annotations

from waveform2flatfile.config.schema import Config, SourceConfig
from waveform2flatfile.sources.base import SOURCES


@SOURCES.register("local_mseed")
class LocalMseedSource:
    def __init__(self, source: SourceConfig, config: Config) -> None:
        self.source = source
        self.config = config

    def populate(self) -> int:
        raise NotImplementedError("local miniSEED ingestion is planned for phase 5")
