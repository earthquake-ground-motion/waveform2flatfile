import math

import pytest

from waveform2flatfile.metadata.distances import (
    epicentral_distance_km,
    hypocentral_distance_km,
)


def test_epicentral_distance_one_degree_of_latitude():
    # one degree of latitude near the equator on WGS84 is ~110.57 km
    assert epicentral_distance_km(0.0, 10.0, 1.0, 10.0) == pytest.approx(110.57, abs=0.05)


def test_zero_distance():
    assert epicentral_distance_km(45.0, 7.0, 45.0, 7.0) == 0.0


def test_hypocentral_distance():
    assert hypocentral_distance_km(30.0, 40.0) == pytest.approx(50.0)
    assert hypocentral_distance_km(0.0, 10.0) == pytest.approx(10.0)  # sea level
    assert math.isclose(hypocentral_distance_km(3.0, 4.0), 5.0)
