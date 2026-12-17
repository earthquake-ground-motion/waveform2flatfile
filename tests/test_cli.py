from click.testing import CliRunner

from waveform2flatfile.cli import cli


def test_init_and_validate(tmp_path):
    runner = CliRunner()
    result = runner.invoke(cli, ["init", str(tmp_path)])
    assert result.exit_code == 0, result.output
    cfg = tmp_path / "config.toml"
    assert cfg.exists()

    again = runner.invoke(cli, ["init", str(tmp_path)])
    assert again.exit_code != 0

    result = runner.invoke(cli, ["validate", str(cfg)])
    assert result.exit_code == 0, result.output
    assert "public (fdsn)" in result.output
    assert "301 FAS frequencies" in result.output


def test_validate_reports_config_errors(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text("[run]\nworkdir = '.'\n\n[[sources]]\ntype = 'fdsn'\n")
    result = CliRunner().invoke(cli, ["validate", str(bad)])
    assert result.exit_code != 0
    assert "db" in result.output


def test_unknown_source_type(tmp_path, example_config_text):
    path = tmp_path / "c.toml"
    path.write_text(example_config_text.replace('type = "fdsn"', 'type = "ftp"', 1))
    result = CliRunner().invoke(cli, ["validate", str(path)])
    assert result.exit_code != 0
    assert "unknown source 'ftp'" in result.output
