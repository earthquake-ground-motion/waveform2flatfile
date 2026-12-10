"""Source-to-site distances.

Computed from coordinates rather than taken from stream2segment's
`Segment.event_distance_km`, which is stored rounded to whole kilometres.
"""

from __future__ import annotations

import math

from obspy.geodetics import gps2dist_azimuth


def epicentral_distance_km(
    event_lat: float, event_lon: float, station_lat: float, station_lon: float
) -> float:
    """Great-circle (WGS84) epicentral distance in km."""
    dist_m, _, _ = gps2dist_azimuth(event_lat, event_lon, station_lat, station_lon)
    return dist_m / 1000.0


def hypocentral_distance_km(repi_km: float, depth_km: float) -> float:
    """Hypocentral distance in km, measured to the station location at sea
    level (station elevation is ignored). `depth_km` is positive down."""
    return math.hypot(repi_km, depth_km)
