"""
Tests for app/geocode.py

Unit tests mock the network providers.
Integration tests (marked @pytest.mark.slow) hit the live Census Geocoder.
Run unit tests only:  pytest tests/test_geocode.py -m "not slow"
Run all (with network): pytest tests/test_geocode.py
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import geopandas as gpd
import pytest
from shapely.geometry import Polygon

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.geocode import _in_oklahoma, geocode_address, point_to_geoid


# ── _in_oklahoma() ─────────────────────────────────────────────────────────

def test_in_oklahoma_okc():
    assert _in_oklahoma(35.47, -97.52)          # downtown Oklahoma City

def test_in_oklahoma_tulsa():
    assert _in_oklahoma(36.15, -95.99)          # downtown Tulsa

def test_in_oklahoma_panhandle():
    assert _in_oklahoma(36.60, -102.80)         # Oklahoma panhandle

def test_in_oklahoma_rejects_texas():
    assert not _in_oklahoma(32.78, -96.80)      # Dallas

def test_in_oklahoma_rejects_kansas():
    assert not _in_oklahoma(39.05, -95.68)      # Topeka

def test_in_oklahoma_rejects_new_york():
    assert not _in_oklahoma(40.71, -74.01)      # New York City

def test_in_oklahoma_rejects_null_island():
    assert not _in_oklahoma(0.0, 0.0)


# ── geocode_address() — mocked (no network) ────────────────────────────────

def test_geocode_empty_string():
    result = geocode_address("")
    assert result["error"] == "empty_address"
    assert result["lat"] is None
    assert result["geoid"] is None

def test_geocode_whitespace_only():
    result = geocode_address("   \t  ")
    assert result["error"] == "empty_address"

def test_geocode_census_success_okc():
    """Census returns a valid Oklahoma match — geoid is used directly."""
    fake = {
        "lat": 35.471076, "lon": -97.521226,
        "geoid": "40109103200", "source": "census",
        "confidence": "match",
        "matched_address": "400 N WALKER AVE, OKLAHOMA CITY, OK, 73102",
        "error": None,
    }
    with patch("app.geocode._geocode_census", return_value=fake):
        result = geocode_address("400 N Walker Ave, Oklahoma City, OK 73102")

    assert result["error"] is None
    assert result["geoid"] == "40109103200"
    assert result["source"] == "census"
    assert _in_oklahoma(result["lat"], result["lon"])

def test_geocode_out_of_state_rejected():
    """Census returns coordinates in Texas → error=out_of_state, geoid cleared."""
    fake_texas = {
        "lat": 32.78, "lon": -96.80,
        "geoid": "48113010300", "source": "census",
        "confidence": "match",
        "matched_address": "1 MAIN ST, DALLAS, TX, 75201",
        "error": None,
    }
    with patch("app.geocode._geocode_census", return_value=fake_texas):
        result = geocode_address("1 Main St, Dallas, TX 75201")

    assert result["error"] == "out_of_state"
    assert result["geoid"] is None

def test_geocode_no_match_tries_nominatim():
    """Census no_match → falls through to Nominatim."""
    census_no_match = {
        "lat": None, "lon": None, "geoid": None,
        "source": "census", "confidence": "no_match",
        "matched_address": "", "error": "no_match",
    }
    nominatim_ok = {
        "lat": 35.47, "lon": -97.52,
        "geoid": None, "source": "nominatim",
        "confidence": "match",
        "matched_address": "400 N Walker Ave, Oklahoma City",
        "error": None,
    }
    with patch("app.geocode._geocode_census", return_value=census_no_match), \
         patch("app.geocode._geocode_nominatim", return_value=nominatim_ok):
        result = geocode_address("400 N Walker Ave, Oklahoma City, OK")

    assert result["error"] is None
    assert result["source"] == "nominatim"
    assert result["geoid"] is None  # Nominatim doesn't return a GEOID

def test_geocode_census_network_error_falls_through():
    """Census returns None (network/parse error) → Nominatim takes over."""
    nominatim_ok = {
        "lat": 35.47, "lon": -97.52,
        "geoid": None, "source": "nominatim",
        "confidence": "match",
        "matched_address": "Some Oklahoma address",
        "error": None,
    }
    with patch("app.geocode._geocode_census", return_value=None), \
         patch("app.geocode._geocode_nominatim", return_value=nominatim_ok):
        result = geocode_address("400 N Walker Ave, Oklahoma City, OK")

    assert result["error"] is None
    assert result["source"] == "nominatim"

def test_geocode_both_providers_fail():
    """Both providers fail → no_match error propagated."""
    census_fail = {
        "lat": None, "lon": None, "geoid": None,
        "source": "census", "confidence": "no_match",
        "matched_address": "", "error": "no_match",
    }
    nominatim_fail = {
        "lat": None, "lon": None, "geoid": None,
        "source": "nominatim", "confidence": "no_match",
        "matched_address": "", "error": "no_match",
    }
    with patch("app.geocode._geocode_census", return_value=census_fail), \
         patch("app.geocode._geocode_nominatim", return_value=nominatim_fail):
        result = geocode_address("zzz totally fake address 99999 zz")

    assert result["error"] == "no_match"
    assert result["lat"] is None


# ── point_to_geoid() ───────────────────────────────────────────────────────

def _tiny_gdf(geoid: str, poly: Polygon) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({"geoid": [geoid]}, geometry=[poly], crs=4326)


def test_point_to_geoid_hit():
    """Point clearly inside a tract polygon → returns that GEOID."""
    poly = Polygon([
        (-97.53, 35.46), (-97.51, 35.46),
        (-97.51, 35.48), (-97.53, 35.48),
    ])
    gdf = _tiny_gdf("40109103200", poly)
    assert point_to_geoid(35.47, -97.52, gdf) == "40109103200"


def test_point_to_geoid_miss():
    """Point far from the polygon → returns None."""
    poly = Polygon([
        (-97.53, 35.46), (-97.51, 35.46),
        (-97.51, 35.48), (-97.53, 35.48),
    ])
    gdf = _tiny_gdf("40109103200", poly)
    assert point_to_geoid(36.15, -95.99, gdf) is None   # Tulsa coordinates


def test_point_to_geoid_boundary():
    """Point on the polygon boundary → resolves via the 'intersects' fallback."""
    poly = Polygon([
        (-97.53, 35.46), (-97.51, 35.46),
        (-97.51, 35.48), (-97.53, 35.48),
    ])
    gdf = _tiny_gdf("40109103200", poly)
    assert point_to_geoid(35.47, -97.53, gdf) == "40109103200"


def test_point_to_geoid_multi_tract():
    """When multiple tracts are present, returns the one containing the point."""
    poly_a = Polygon([(-97.53, 35.46), (-97.51, 35.46), (-97.51, 35.48), (-97.53, 35.48)])
    poly_b = Polygon([(-97.51, 35.46), (-97.49, 35.46), (-97.49, 35.48), (-97.51, 35.48)])
    gdf = gpd.GeoDataFrame(
        {"geoid": ["40109103200", "40109103300"]},
        geometry=[poly_a, poly_b],
        crs=4326,
    )
    assert point_to_geoid(35.47, -97.52, gdf) == "40109103200"  # left polygon
    assert point_to_geoid(35.47, -97.50, gdf) == "40109103300"  # right polygon


# ── integration tests (live US Census Geocoder — require network) ───────────

@pytest.mark.slow
def test_live_geocode_okc_lincoln():
    """2300 N Lincoln Blvd, OKC → GEOID 40109101500 (State Capitol area)."""
    result = geocode_address("2300 N Lincoln Blvd, Oklahoma City, OK 73105")
    assert result["error"] is None, f"Unexpected error: {result['error']}"
    assert result["source"] == "census"
    assert result["geoid"] == "40109101500", (
        f"Expected 40109101500, got {result['geoid']}"
    )


@pytest.mark.slow
def test_live_geocode_okc_walker():
    """400 N Walker Ave, OKC → GEOID 40109103200."""
    result = geocode_address("400 N Walker Ave, Oklahoma City, OK 73102")
    assert result["error"] is None, f"Unexpected error: {result['error']}"
    assert result["geoid"] == "40109103200", (
        f"Expected 40109103200, got {result['geoid']}"
    )


@pytest.mark.slow
def test_live_geocode_tulsa_civic():
    """600 Civic Center Dr, Tulsa → GEOID 40143002500."""
    result = geocode_address("600 Civic Center Dr, Tulsa, OK 74103")
    assert result["error"] is None, f"Unexpected error: {result['error']}"
    assert result["geoid"] == "40143002500", (
        f"Expected 40143002500, got {result['geoid']}"
    )


@pytest.mark.slow
def test_live_geocode_rejects_dallas():
    """A Dallas, TX address should be rejected as out_of_state."""
    result = geocode_address("1600 Pacific Ave, Dallas, TX 75201")
    assert result["error"] == "out_of_state", (
        f"Expected out_of_state, got error={result['error']}, "
        f"lat={result.get('lat')}, lon={result.get('lon')}"
    )
