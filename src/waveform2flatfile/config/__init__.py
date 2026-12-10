"""Configuration: TOML loading, validation and stream2segment YAML generation."""

from waveform2flatfile.config.loader import load_config, parse_config
from waveform2flatfile.config.schema import Config, ConfigError

__all__ = ["Config", "ConfigError", "load_config", "parse_config"]
