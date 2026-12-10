"""Write and update the flatfile (CSV)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import pandas as pd


def write_flatfile(
    rows: Iterable[dict[str, Any]],
    columns: Sequence[str],
    path: str | Path,
    merge: bool = True,
) -> pd.DataFrame:
    """Write `rows` to a CSV flatfile with exactly `columns`, in order.

    With `merge=True` and an existing file, new rows are merged into it and
    duplicates on `wfid` keep the newest row, so re-runs never duplicate
    records. Rows are sorted by event time, then `wfid`.
    """
    path = Path(path)
    new = pd.DataFrame(list(rows))
    new = new.reindex(columns=list(columns))
    if merge and path.exists():
        old = pd.read_csv(path, dtype={"location": str})
        frame = pd.concat([old.reindex(columns=list(columns)), new], ignore_index=True)
    else:
        frame = new
    frame = frame.drop_duplicates(subset="wfid", keep="last")
    frame = frame.sort_values(["event_time", "wfid"], kind="stable").reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)
    return frame
