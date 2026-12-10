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


def _mseed(net: str, sta: str, loc: str, cha: str, start: UTCDateTime) -> bytes:
    rng = np.random.default_rng(abs(hash((sta, cha))) % 2**32)
    tr = Trace(
        data=rng.normal(size=6000).astype(np.int32),
        header=dict(
            network=net,
            station=sta,
            location=loc,
            channel=cha,
            sampling_rate=100.0,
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
                            noise_window_s=10,
                            signal_window_s=50,
                            gap_score_percent=0,
                        )
                    ],
                )
                conn.execute(
                    insert(models.MiniSeed),
                    [
                        dict(
                            id=seg_id,
                            data=_mseed(net, sta, "00", inst + comp, UTCDateTime(EVENT_TIME) - 10),
                        )
                    ],
                )
    engine.dispose()
    return url
