"""Source protocol and registry."""

from __future__ import annotations

from typing import Protocol

from waveform2flatfile.config.schema import Config, SourceConfig
from waveform2flatfile.registry import Registry


class Source(Protocol):
    """A data source writes records into the stream2segment database.

    Implementations are classes constructed with `(source_config, config)` and
    exposing `populate()`. After `populate()` every new record must be readable
    by `stream2segment.process` like a downloaded one.
    """

    def __init__(self, source: SourceConfig, config: Config) -> None: ...

    def populate(self) -> int:
        """Fill the database; return the number of new segments added."""
        ...


SOURCES: Registry[type[Source]] = Registry("source")
