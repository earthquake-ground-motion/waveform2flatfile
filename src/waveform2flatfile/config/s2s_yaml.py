"""Build a stream2segment download YAML from a template plus TOML overrides.

stream2segment is configured through YAML. waveform2flatfile users write TOML;
the `[sources.download]` table of an `fdsn` source is merged on top of a
stream2segment `download.yaml` template, and the merged file is written to the
run directory so every download can be reproduced.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml


def default_template_path() -> Path:
    """Return the `download.yaml` template shipped with stream2segment."""
    from stream2segment.resources import get_templates_fpath  # lazy: heavy import

    return Path(get_templates_fpath("download.yaml"))


def load_template(path: str | Path | None = None) -> dict[str, Any]:
    """Load a stream2segment download YAML template (default: the packaged one)."""
    path = Path(path) if path is not None else default_template_path()
    with path.open() as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: template must be a YAML mapping")
    return data


def merge(base: Mapping[str, Any], overrides: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively merge `overrides` into a copy of `base`.

    Nested mappings are merged key by key (as stream2segment itself does for
    command-line overrides); any other value replaces the base value.
    """
    out = copy.deepcopy(dict(base))
    for key, value in overrides.items():
        if isinstance(value, Mapping) and isinstance(out.get(key), Mapping):
            out[key] = merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def build_download_config(
    overrides: Mapping[str, Any],
    db_url: str,
    template: str | Path | None = None,
) -> dict[str, Any]:
    """Return the merged stream2segment download config as a dict.

    `db_url` always wins over any `db` key in the template or overrides so the
    whole run uses one database.
    """
    merged = merge(load_template(template), overrides)
    merged["db"] = db_url
    return _yaml_safe(merged)


def write_download_yaml(config: Mapping[str, Any], path: str | Path) -> Path:
    """Write a merged download config to `path` and return the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        yaml.safe_dump(dict(config), fh, sort_keys=False, default_flow_style=False)
    return path


def _yaml_safe(value: Any) -> Any:
    """Convert TOML-native values YAML/stream2segment may not accept as-is."""
    if isinstance(value, Mapping):
        return {k: _yaml_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_yaml_safe(v) for v in value]
    if isinstance(value, datetime):
        # stream2segment parses naive ISO strings as UTC
        if value.tzinfo is not None:
            value = value.astimezone(UTC).replace(tzinfo=None)
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value
