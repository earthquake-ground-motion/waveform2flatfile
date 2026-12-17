"""Data sources of the records.

Importing this package registers the built-in sources in `SOURCES`:

- `fdsn`: event-first download through stream2segment;
- `fdsn_site`: station-first download around a site;
- `local_mseed`: processed records from miniSEED files listed in a CSV.

The Data sources page of the user guide describes their options.
"""

from waveform2flatfile.sources import fdsn, local_mseed  # noqa: F401  (registration)
from waveform2flatfile.sources.base import SOURCES, Source

__all__ = ["SOURCES", "Source"]
