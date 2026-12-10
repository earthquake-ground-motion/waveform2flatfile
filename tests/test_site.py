import math

import pytest

from waveform2flatfile.metadata.site import (
    ESM_CACHE_NAME,
    VS30_TABLE_COLUMNS,
    convert_esm_station_list,
    read_vs30_table,
    resolve_vs30_sites,
    vs30_sites,
)

ESM_SAMPLE = """\
"Lat","Lon","Code","Vel","Network","Description"
40.49131,16.15689,ACC7,826,1V,Vs30 inferred from slope
48.58,7.76,STR,620,FR,"Vs30 measured (MASW, 2019)"
48.58,7.76,STR,999,FR,duplicate entry
43.0,0.5,NOV,,RA,
"""


def test_convert_esm_station_list():
    table = convert_esm_station_list(ESM_SAMPLE)
    assert tuple(table.columns) == VS30_TABLE_COLUMNS
    assert len(table) == 3  # duplicate FR.STR dropped, first kept
    rows = table.set_index(["network", "station"])
    assert rows.loc[("FR", "STR"), "vs30"] == 620
    assert rows.loc[("FR", "STR"), "vs30_source"] == "Vs30 measured (MASW, 2019)"
    assert bool(rows.loc[("FR", "STR"), "vs30_measured"]) is True
    assert bool(rows.loc[("1V", "ACC7"), "vs30_measured"]) is False
    assert rows.loc[("1V", "ACC7"), "station_latitude"] == pytest.approx(40.49131)
    assert math.isnan(rows.loc[("RA", "NOV"), "vs30"])
    assert bool(rows.loc[("RA", "NOV"), "vs30_measured"]) is False


def test_convert_rejects_unexpected_columns():
    with pytest.raises(ValueError, match="Description"):
        convert_esm_station_list('"Lat","Lon","Code","Vel","Network"\n1,2,A,3,B\n')


def test_read_vs30_table_converted_round_trip(tmp_path):
    path = tmp_path / "vs30.csv"
    convert_esm_station_list(ESM_SAMPLE).to_csv(path, index=False)
    sites = vs30_sites(read_vs30_table(path))
    assert sites[("FR", "STR")].vs30 == 620
    assert sites[("FR", "STR")].vs30_measured is True
    assert sites[("1V", "ACC7")].vs30_measured is False
    assert sites[("RA", "NOV")].vs30_source == ""
    assert math.isnan(sites[("RA", "NOV")].vs30)


def test_read_vs30_table_accepts_esm_format(tmp_path):
    path = tmp_path / "masterstationlist.txt"
    path.write_text(ESM_SAMPLE)
    table = read_vs30_table(path)
    assert tuple(table.columns) == VS30_TABLE_COLUMNS
    assert len(table) == 3


def test_read_vs30_table_minimal_columns(tmp_path):
    path = tmp_path / "mine.csv"
    path.write_text("network,station,vs30,vs30_measured\nFR,STR,700,yes\nFR,ECK,,no\n")
    sites = vs30_sites(read_vs30_table(path))
    assert sites[("FR", "STR")].vs30 == 700
    assert sites[("FR", "STR")].vs30_measured is True
    assert sites[("FR", "STR")].vs30_source == ""
    assert math.isnan(sites[("FR", "STR")].latitude)
    assert math.isnan(sites[("FR", "ECK")].vs30)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("network,station,vs30\nFR,A,3\n", "vs30_measured"),
        ("network,station,vs30,vs30_measured\nFR,A,fast,true\n", "'vs30'"),
        ("network,station,vs30,vs30_measured\nFR,A,3,maybe\n", "true/false"),
        ("network,station,vs30,vs30_measured\nFR,A,3,true\nFR,A,4,true\n", "duplicate"),
    ],
)
def test_read_vs30_table_errors(tmp_path, text, message):
    path = tmp_path / "bad.csv"
    path.write_text(text)
    with pytest.raises(ValueError, match=message):
        read_vs30_table(path)


class _Response:
    def __init__(self, text, status=200):
        self.text = text
        self.status = status

    def raise_for_status(self):
        if self.status != 200:
            import requests

            raise requests.HTTPError(f"HTTP {self.status}")


def test_resolve_downloads_esm_and_saves_copy(monkeypatch, tmp_path):
    import requests

    monkeypatch.setattr(requests, "get", lambda url, timeout: _Response(ESM_SAMPLE))
    sites = resolve_vs30_sites(None, tmp_path / "run")
    assert sites[("FR", "STR")].vs30 == 620
    assert (tmp_path / "run" / ESM_CACHE_NAME).is_file()


def test_resolve_falls_back_to_saved_copy(monkeypatch, tmp_path):
    import requests

    monkeypatch.setattr(requests, "get", lambda url, timeout: _Response(ESM_SAMPLE))
    resolve_vs30_sites(None, tmp_path)
    monkeypatch.setattr(requests, "get", lambda url, timeout: _Response("", status=503))
    assert resolve_vs30_sites(None, tmp_path)[("FR", "STR")].vs30 == 620


def test_resolve_without_download_or_copy_is_empty(monkeypatch, tmp_path):
    import requests

    def offline(url, timeout):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(requests, "get", offline)
    assert resolve_vs30_sites(None, tmp_path) == {}


def test_resolve_prefers_user_table(monkeypatch, tmp_path):
    import requests

    def must_not_download(url, timeout):
        raise AssertionError("downloaded although a user table was given")

    monkeypatch.setattr(requests, "get", must_not_download)
    path = tmp_path / "mine.csv"
    path.write_text("network,station,vs30,vs30_measured\nFR,STR,700,true\n")
    assert resolve_vs30_sites(path, tmp_path)[("FR", "STR")].vs30 == 700


def test_download_vs30_cli(monkeypatch, tmp_path):
    import requests
    from click.testing import CliRunner

    from waveform2flatfile.cli import cli

    monkeypatch.setattr(requests, "get", lambda url, timeout: _Response(ESM_SAMPLE))
    out = tmp_path / "vs30.csv"
    result = CliRunner().invoke(cli, ["download-vs30", str(out)])
    assert result.exit_code == 0, result.output
    assert "3 station(s), 1 with measured Vs30" in result.output
    assert vs30_sites(read_vs30_table(out))[("FR", "STR")].vs30 == 620


def _write(tmp_path, text):
    path = tmp_path / "stations.csv"
    path.write_text(text)
    return path


def test_read_station_table_with_defaults(tmp_path):
    from waveform2flatfile.metadata.site import read_station_table, station_table_sites

    path = _write(
        tmp_path,
        "network,station,station_longitude,station_latitude,vs30,vs30_measured,extra\n"
        "FR,STR,7.76,48.58,620,True,x\n"
        "XX,ABC,7.8,48.6,,false,y\n",
    )
    table = read_station_table(path)
    assert list(table["station_elevation"]) == [0.0, 0.0]
    assert list(table["vs30_source"]) == ["", ""]
    assert "extra" not in table.columns
    sites = station_table_sites(table)
    assert sites[("FR", "STR")].vs30_measured is True
    assert sites[("FR", "STR")].elevation == 0.0
    assert sites[("XX", "ABC")].vs30_measured is False
    assert math.isnan(sites[("XX", "ABC")].vs30)


def test_read_station_table_optional_columns_given(tmp_path):
    from waveform2flatfile.metadata.site import read_station_table

    path = _write(
        tmp_path,
        "network,station,station_longitude,station_latitude,station_elevation,"
        "vs30,vs30_source,vs30_measured\n"
        "FR,STR,7.76,48.58,142.5,620,Vs30 measured (MASW),1\n"
        "FR,ECK,7.9,48.7,,400,,0\n",
    )
    table = read_station_table(path).set_index("station")
    assert table.loc["STR", "station_elevation"] == 142.5
    assert table.loc["ECK", "station_elevation"] == 0.0
    assert table.loc["STR", "vs30_source"] == "Vs30 measured (MASW)"
    assert bool(table.loc["STR", "vs30_measured"]) is True


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("network,station,station_longitude,station_latitude,vs30\nFR,A,1,2,3\n", "vs30_measured"),
        (
            "network,station,station_longitude,station_latitude,vs30,vs30_measured\n"
            "FR,A,,2,3,true\n",
            "station_longitude",
        ),
        (
            "network,station,station_longitude,station_latitude,vs30,vs30_measured\n"
            "FR,A,1,2,3,maybe\n",
            "true/false",
        ),
        (
            "network,station,station_longitude,station_latitude,vs30,vs30_measured\n"
            "FR,A,1,2,3,true\nFR,A,1,2,4,false\n",
            "duplicate",
        ),
        (
            "network,station,station_longitude,station_latitude,vs30,vs30_measured\n"
            "FR,A,1,2,fast,true\n",
            "'vs30'",
        ),
    ],
)
def test_read_station_table_errors(tmp_path, text, message):
    from waveform2flatfile.metadata.site import read_station_table

    with pytest.raises(ValueError, match=message):
        read_station_table(_write(tmp_path, text))
