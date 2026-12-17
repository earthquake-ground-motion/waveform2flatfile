"""The stream2segment processing function producing one flatfile row.

`make_row` has the signature stream2segment's `map_segments(...,
group_components=True)` expects: `(stream, inventory, event, config) -> dict`.
Each `Stream` holds the components of one station record (one instrument);
`trace.stats.segment_metadata` carries event and station metadata. Records
that cannot be used raise `SkipSegment`, so they are logged and skipped.

`config` is a plain dict (it is pickled for multiprocessing), built by
`waveform2flatfile.pipeline.row_config`.
"""

from __future__ import annotations

import math
import os
from typing import Any

from stream2segment.process import SkipSegment

from waveform2flatfile.config.schema import Grid, IntensityMeasureConfig, ProcessingConfig
from waveform2flatfile.flatfile.columns import WAVEFORM_PATH_COLUMN
from waveform2flatfile.flatfile.waveforms import write_processed_waveforms
from waveform2flatfile.ims import INTENSITY_MEASURES
from waveform2flatfile.metadata.distances import (
    epicentral_distance_km,
    hypocentral_distance_km,
)
from waveform2flatfile.metadata.event import magnitude_agency
from waveform2flatfile.processing.chain import ProcessedRecord, process_record
from waveform2flatfile.processing.quality import RecordRejected

IM_NAMES = ("peak_rotd50", "fourier", "sd_rotd50")
"""Registered intensity measures computed for every row, in column order."""


def make_site_id(net: str, sta: str, loc: str, instrument: str) -> str:
    """`network.station.location.instrument`, e.g. "FR.STR.10.HH" or "CH.BERGE..HH".

    One recording position and sensor: co-located sensors at different depths
    (location codes) or of different types (HH, HN) are separate observations.
    `location` is "" when not specified; `instrument` is the band and
    instrument code (first two letters of the channel code).
    """
    return f"{net}.{sta}.{loc}.{instrument}"


def make_wfid(event_id: str, net: str, sta: str, loc: str, instrument: str) -> str:
    """`<event_id>_<site_id>`: one record of one event."""
    return f"{event_id}_{make_site_id(net, sta, loc, instrument)}"


def _coord(value: Any, fallback: Any) -> float:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return math.nan if fallback is None else fallback
    return value


def _ims_config(config: dict[str, Any]) -> IntensityMeasureConfig:
    ims = dict(config["intensity_measures"])
    return IntensityMeasureConfig(
        fas_frequencies=Grid(tuple(ims.pop("fas_frequencies"))),
        sd_periods=Grid(tuple(ims.pop("sd_periods"))),
        **ims,
    )


def _processing_config(config: dict[str, Any]) -> ProcessingConfig:
    return ProcessingConfig.from_dict(config["processing"])


def make_row(stream: Any, inventory: Any, event: Any, config: dict[str, Any]) -> dict[str, Any]:
    """One flatfile row from one stream2segment record.

    Parameters:

    - `stream`: the record's components (obspy `Stream`, raw counts), with
      `trace.stats.segment_metadata`.
    - `inventory`: the station's StationXML.
    - `event`: the event's QuakeML (obspy `Catalog`), or None.
    - `config`: the dict from `waveform2flatfile.pipeline.row_config`.

    Selects the record (instrument, station list), computes the distances,
    runs `waveform2flatfile.processing.chain.process_record`, optionally
    exports the processed record, and computes the intensity measures.

    Returns a dict with one entry per flatfile column. Raises
    `stream2segment.process.SkipSegment` for records that are not selected
    or cannot be processed; stream2segment logs the reason in `process.log`.
    """
    meta = stream[0].stats.segment_metadata
    net, sta, loc = meta.network_code, meta.station_code, meta.location_code
    instrument = meta.channel_code[:2]

    if instrument not in config["instruments"]:
        raise SkipSegment(f"instrument {instrument} not selected")
    allowed = config.get("stations")
    if allowed is not None and (net, sta) not in allowed:
        raise SkipSegment(f"{net}.{sta} outside the site's station radius")

    event_id = config["event_ids"].get(meta.event_id) or str(meta.event_id)

    # Vs30 table entry (a plain dict, see `pipeline.row_config`). Its
    # coordinates are used only when the record itself has none.
    site = config.get("vs30", {}).get(f"{net}.{sta}")
    station_lat = _coord(meta.latitude, site and site["latitude"])
    station_lon = _coord(meta.longitude, site and site["longitude"])

    repi = epicentral_distance_km(
        meta.event_latitude, meta.event_longitude, station_lat, station_lon
    )
    rhypo = hypocentral_distance_km(repi, meta.event_depth_km)

    # Processed, equal-length N + E (+ Z) acceleration in cm/s^2; otherwise no row.
    try:
        record = process_record(
            stream,
            inventory,
            meta.arrival_time,
            rhypo,
            meta.event_magnitude,
            _processing_config(config),
        )
    except RecordRejected as exc:
        raise SkipSegment(f"{make_site_id(net, sta, loc, instrument)}: {exc}") from exc
    row: dict[str, Any] = {
        "wfid": make_wfid(event_id, net, sta, loc, instrument),
        "event_id": event_id,
        "event_time": meta.event_time.isoformat(),
        "event_longitude": meta.event_longitude,
        "event_latitude": meta.event_latitude,
        "hypocentral_depth": meta.event_depth_km,
        "preferred_magnitude": meta.event_magnitude,
        "magnitude_type": meta.event_magnitude_type,
        "magnitude_agency": magnitude_agency(event),
        "site_id": make_site_id(net, sta, loc, instrument),
        "network": net,
        "station": sta,
        "location": loc,
        "channel": instrument,
        "station_longitude": station_lon,
        "station_latitude": station_lat,
        "station_elevation": meta.elevation,
        "sensor_depth": meta.depth,  # m below the surface (StationXML channel depth)
        "vs30": site["vs30"] if site else math.nan,
        "vs30_source": site["vs30_source"] if site else "",
        "vs30_measured": site["vs30_measured"] if site else None,
        "repi": repi,
        "rhypo": rhypo,
    }

    if config.get("processed_waveforms_dir"):
        path = write_processed_waveforms(
            record.stream, config["processed_waveforms_dir"], row["wfid"]
        )
        row[WAVEFORM_PATH_COLUMN] = os.path.relpath(path, config["flatfile_dir"])

    ims_cfg = _ims_config(config)
    for name in IM_NAMES:
        row.update(INTENSITY_MEASURES.get(name).compute(record.stream, ims_cfg))

    if config.get("include_quality_columns", True):
        row.update(quality_columns(record))
    return row


def quality_columns(record: ProcessedRecord) -> dict[str, Any]:
    """Corner frequencies and flags of a processed record (`QUALITY_COLUMNS`)."""
    nan = (math.nan, math.nan)
    fmin, fmax = record.usable_band
    return {
        "n_components": len(record.stream),
        "lowcut_EW": record.corners["E"][0],
        "highcut_EW": record.corners["E"][1],
        "lowcut_NS": record.corners["N"][0],
        "highcut_NS": record.corners["N"][1],
        "lowcut_Z": record.corners.get("Z", nan)[0],
        "highcut_Z": record.corners.get("Z", nan)[1],
        "vertical_snr_ok": record.vertical_snr_ok,
        "usable_fmin": fmin,
        "usable_fmax": fmax,
        "snr_window": record.window_method,
    }
