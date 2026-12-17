"""Configuration: TOML loading, validation and stream2segment YAML generation.

- `loader`: `load_config` and `parse_config`, re-exported here;
- `schema`: the dataclasses of the configuration, their defaults and
  validation;
- `s2s_yaml`: merging `[sources.download]` over stream2segment's
  `download.yaml` template.

The Configuration page of the user guide lists every TOML table and shows
the documented example written by `wv2ff init`.
"""

from waveform2flatfile.config.loader import load_config, parse_config
from waveform2flatfile.config.schema import Config, ConfigError

__all__ = [
    "Config",
    "ConfigError",
    "load_config",
    "parse_config",
]
