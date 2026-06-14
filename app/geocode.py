"""
Address geocoding — Issue #13 (out-of-state validation) and Issue #17
(lat/lon → GEOID resolution for non-Census providers).

Provider hierarchy:
  1. US Census Geocoder (primary) — free, no key, returns tract GEOID directly.
  2. Nominatim / OSM (fallback)  — free, 1 req/sec, lat/lon only;
     GEOID resolved via point_to_geoid() against the tract GeoDataFrame.

Google Geocoding API intentionally omitted (ToS / non-Google basemap
conflict — Issue #16).  Enable by setting GOOGLE_GEOCODER_KEY in
.streamlit/secrets.toml and adding a provider here.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import geopandas as gpd
import requests
from geopy.geocoders import Nominatim
from shapely.geometry import Point

from config import OK_BBOX, SOURCES

# Nominatim requires a descriptive User-Agent (policy requirement)
_NOMINATIM = Nominatim(user_agent="oklahoma-overlap-app/1.0 (contact: see README)")

_CENSUS_BENCHMARK = "Public_AR_Current"
_CENSUS_VINTAGE   = "Census2020_Current"

# Type alias for geocode results
GeoResult = dict  # keys: lat, lon, geoid, source, confidence, matched_address, error


# ── helpers ────────────────────────────────────────────────────────────────

def _in_oklahoma(lat: float, lon: float) -> bool:
    """Return True if the point is within the rough Oklahoma bounding box."""
    min_lon, min_lat, max_lon, max_lat = OK_BBOX
    return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon


# ── provider implementations ───────────────────────────────────────────────

def _geocode_census(address: str) -> GeoResult | None:
    """
    Call the US Census Geocoder geography endpoint.
    Returns a GeoResult on success or partial match, None on network error.
    """
    try:
        resp = requests.get(
            SOURCES["census_geocoder"],
            params={
                "address":   address,
                "benchmark": _CENSUS_BENCHMARK,
                "vintage":   _CENSUS_VINTAGE,
                "format":    "json",
            },
            timeout=15,
        )
        resp.raise_for_status()
        matches = resp.json().get("result", {}).get("addressMatches", [])

        if not matches:
            return {
                "lat": None, "lon": None, "geoid": None,
                "source": "census", "confidence": "no_match",
                "matched_address": "", "error": "no_match",
            }

        m = matches[0]
        lon = float(m["coordinates"]["x"])
        lat = float(m["coordinates"]["y"])

        # Census Geocoder returns the 11-char GEOID directly in the
        # geographies block — no concatenation needed in most cases.
        geoid = None
        tracts = m.get("geographies", {}).get("Census Tracts", [])
        if tracts:
            t = tracts[0]
            geoid = t.get("GEOID") or (
                t.get("STATE", "") + t.get("COUNTY", "") + t.get("TRACT", "")
            )
            if geoid:
                geoid = str(geoid).zfill(11)

        return {
            "lat":             lat,
            "lon":             lon,
            "geoid":           geoid,
            "source":          "census",
            "confidence":      "match",
            "matched_address": m.get("matchedAddress", address),
            "error":           None,
        }

    except Exception:
        return None  # caller falls through to Nominatim


def _geocode_nominatim(address: str) -> GeoResult:
    """
    Fall back to Nominatim.  Returns lat/lon only — no GEOID.
    Caller resolves GEOID via point_to_geoid() if coordinates are valid.
    Nominatim policy: 1 req/sec; no bulk usage.
    """
    try:
        loc = _NOMINATIM.geocode(address, country_codes="us", timeout=10)
        if loc is None:
            return {
                "lat": None, "lon": None, "geoid": None,
                "source": "nominatim", "confidence": "no_match",
                "matched_address": "", "error": "no_match",
            }
        return {
            "lat":             loc.latitude,
            "lon":             loc.longitude,
            "geoid":           None,  # resolved by caller via point_to_geoid()
            "source":          "nominatim",
            "confidence":      "match",
            "matched_address": loc.address,
            "error":           None,
        }
    except Exception as exc:
        return {
            "lat": None, "lon": None, "geoid": None,
            "source": "nominatim", "confidence": "error",
            "matched_address": "", "error": str(exc),
        }


# ── public API ─────────────────────────────────────────────────────────────

def geocode_address(address: str) -> GeoResult:
    """
    Geocode an address string.

    Tries the US Census Geocoder first, then Nominatim.
    Validates that the result falls inside Oklahoma (Issue #13).

    Returned dict keys
    ------------------
    lat, lon            float | None
    geoid               11-char string | None  (None for Nominatim results;
                        pass to point_to_geoid() to resolve)
    source              "census" | "nominatim"
    confidence          provider match-quality string
    matched_address     address string the provider matched
    error               None on success, or one of:
                          "empty_address" | "no_match" | "out_of_state" | <exc>
    """
    address = address.strip()
    if not address:
        return {
            "lat": None, "lon": None, "geoid": None,
            "source": None, "confidence": None,
            "matched_address": "", "error": "empty_address",
        }

    # Primary: Census geocoder
    result = _geocode_census(address)

    # Fallback: Nominatim
    if result is None or result.get("error"):
        result = _geocode_nominatim(address)

    # Validate coordinates
    if result.get("error") or result.get("lat") is None:
        return result

    if not _in_oklahoma(result["lat"], result["lon"]):
        result["error"] = "out_of_state"
        result["geoid"] = None

    return result


def point_to_geoid(lat: float, lon: float, tract_gdf: gpd.GeoDataFrame) -> str | None:
    """
    Resolve a lat/lon coordinate to the containing census tract GEOID
    via a point-in-polygon lookup (Issue #17).

    Used when the geocoder returns coordinates without a GEOID (Nominatim).
    Tries 'within' first, then 'intersects' to handle boundary points.
    """
    pt = gpd.GeoDataFrame({"geometry": [Point(lon, lat)]}, crs=4326)

    for predicate in ("within", "intersects"):
        joined = gpd.sjoin(
            pt, tract_gdf[["geoid", "geometry"]],
            how="left", predicate=predicate,
        )
        valid = joined[joined["geoid"].notna()]
        if not valid.empty:
            return str(valid["geoid"].iloc[0])

    return None
