"""Event metadata not stored in stream2segment's `event` table."""

from __future__ import annotations

from typing import Any


def magnitude_agency(event: Any) -> str:
    """Agency of the preferred magnitude from QuakeML, or "" if unknown.

    `event` is what stream2segment passes to processing functions: an obspy
    `Catalog` (read from the stored QuakeML, when `quakeml: true`) or None.
    """
    if event is None:
        return ""
    try:
        ev = event[0] if hasattr(event, "events") else event
        mag = ev.preferred_magnitude() or (ev.magnitudes[0] if ev.magnitudes else None)
        if mag is not None and mag.creation_info and mag.creation_info.agency_id:
            return str(mag.creation_info.agency_id)
        origin = ev.preferred_origin() or (ev.origins[0] if ev.origins else None)
        if origin is not None and origin.creation_info and origin.creation_info.agency_id:
            return str(origin.creation_info.agency_id)
    except (IndexError, AttributeError):
        pass
    return ""
