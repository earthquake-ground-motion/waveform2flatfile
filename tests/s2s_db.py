"""Build a small stream2segment database (current schema) for offline tests."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import Path

import numpy as np
from obspy import Stream, Trace, UTCDateTime
from sqlalchemy import insert
from stream2segment.io.db import create_engine, models

EVENT_TIME = datetime(2020, 1, 1, 12, 0, 0)


NOISE_S, SIGNAL_S = 60.0, 120.0  # record before / after the P arrival
SAMPLING_RATE = 100.0


def synthetic_record(
    seed: int, noise_s: float = NOISE_S, signal_s: float = SIGNAL_S
) -> np.ndarray:
    """Low background noise, then a broadband burst starting at P (sample noise_s * rate)."""
    rng = np.random.default_rng(seed)
    n_noise = int(noise_s * SAMPLING_RATE)
    n = n_noise + int(signal_s * SAMPLING_RATE)
    data = 10.0 * rng.normal(size=n)
    t = np.arange(n - n_noise) / SAMPLING_RATE
    data[n_noise:] += 1e4 * rng.normal(size=n - n_noise) * (t / 3.0) * np.exp(1.0 - t / 3.0)
    return data


def _mseed(net: str, sta: str, loc: str, cha: str, start: UTCDateTime) -> bytes:
    seed = sum(map(ord, sta + cha))
    tr = Trace(
        data=synthetic_record(seed).astype(np.int32),
        header=dict(
            network=net,
            station=sta,
            location=loc,
            channel=cha,
            sampling_rate=SAMPLING_RATE,
            starttime=start,
        ),
    )
    buf = BytesIO()
    Stream([tr]).write(buf, format="MSEED")
    return buf.getvalue()


def build_db(path: Path) -> str:
    """Two stations x 3 components (HN) + one extra HH station, one event."""
    url = f"sqlite:///{path}"
    engine = create_engine(url, check_db_existence=False)
    models.Base.metadata.create_all(engine)
    stations = [
        # net, sta, lat, lon, elev, instrument
        ("FR", "STR", 48.58, 7.76, 140.0, "HN"),
        ("RA", "OGSM", 48.80, 7.90, 200.0, "HN"),
        ("XX", "FAR", 52.00, 13.00, 50.0, "HH"),
    ]
    with engine.begin() as conn:
        conn.execute(
            insert(models.WebService),
            [
                dict(id=1, url="https://example.org/fdsnws/event/1/query"),
                dict(id=2, url="https://example.org/fdsnws/dataselect/1/query"),
            ],
        )
        conn.execute(
            insert(models.Event),
            [
                dict(
                    id=1,
                    webservice_id=1,
                    eventid="evt20200101",
                    time=EVENT_TIME,
                    latitude=48.669,
                    longitude=7.797,
                    depth_km=5.0,
                    magnitude=3.1,
                    mag_type="ML",
                )
            ],
        )
        cha_id = seg_id = 0
        for st_id, (net, sta, lat, lon, elev, inst) in enumerate(stations, start=1):
            conn.execute(insert(models.StationXML), [dict(id=st_id, data=None)])
            for comp in "ZNE":
                cha_id += 1
                seg_id += 1
                conn.execute(
                    insert(models.Channel),
                    [
                        dict(
                            id=cha_id,
                            data_webservice_id=2,
                            station_id=st_id,
                            network_code=net,
                            station_code=sta,
                            location_code="00",
                            band_code=inst[0],
                            instrument_code=inst[1],
                            orientation_code=comp,
                            latitude=lat,
                            longitude=lon,
                            elevation=elev,
                            depth=0.0,
                            start_time=datetime(2010, 1, 1),
                            sample_rate=100.0,
                        )
                    ],
                )
                conn.execute(
                    insert(models.Segment),
                    [
                        dict(
                            id=seg_id,
                            event_id=1,
                            channel_id=cha_id,
                            station_id=st_id,
                            event_distance_km=10,
                            noise_window_s=NOISE_S,
                            signal_window_s=SIGNAL_S,
                            gap_score_percent=0,
                        )
                    ],
                )
                conn.execute(
                    insert(models.MiniSeed),
                    [
                        dict(
                            id=seg_id,
                            data=_mseed(
                                net, sta, "00", inst + comp, UTCDateTime(EVENT_TIME) - NOISE_S
                            ),
                        )
                    ],
                )
    engine.dispose()
    return url
