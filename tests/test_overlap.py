"""
Phase 3 tests — join-key and flag sanity checks for combined.parquet.
Run with:  python -m pytest tests/test_overlap.py -v
"""
import pytest
import geopandas as gpd

from config import COMBINED_PARQUET, OK_FIPS

FLAG_COLS = ["is_qct", "is_dda", "is_oz1", "is_oz2_eligible", "has_historic"]


@pytest.fixture(scope="module")
def combined() -> gpd.GeoDataFrame:
    if not COMBINED_PARQUET.exists():
        pytest.skip("combined.parquet not found — run etl/build_dataset.py first")
    return gpd.read_parquet(COMBINED_PARQUET)


def test_one_row_per_tract(combined):
    """geoid must be the unique primary key."""
    assert combined["geoid"].is_unique, "Duplicate geoids found"


def test_geoid_format(combined):
    """Every geoid is an 11-character string starting with OK FIPS '40'."""
    assert (combined["geoid"].str.len() == 11).all(), "Some geoids are not 11 chars"
    assert combined["geoid"].str.startswith(OK_FIPS).all(), "Some geoids don't start with '40'"


def test_flags_are_boolean(combined):
    """All designation flag columns must be bool dtype."""
    for col in FLAG_COLS:
        assert combined[col].dtype == bool, f"{col} is not bool dtype (got {combined[col].dtype})"


def test_designation_count_range(combined):
    """designation_count must be in [0, len(FLAG_COLS)]."""
    assert (combined["designation_count"] >= 0).all(), "designation_count < 0"
    assert (combined["designation_count"] <= len(FLAG_COLS)).all(), (
        f"designation_count > {len(FLAG_COLS)}"
    )


def test_designation_count_matches_flags(combined):
    """designation_count must equal the sum of the boolean flags."""
    expected = combined[FLAG_COLS].astype(int).sum(axis=1)
    assert (combined["designation_count"] == expected).all(), (
        "designation_count does not match sum of flag columns"
    )


def test_overlap_exists(combined):
    """At least one tract must carry >= 2 designations (real overlap exists)."""
    n_overlap = (combined["designation_count"] >= 2).sum()
    assert n_overlap > 0, "No tract has >= 2 designations — overlap engine may be broken"


def test_qct_plausible(combined):
    """QCT should have at least 100 OK tracts."""
    n = combined["is_qct"].sum()
    assert n >= 100, f"Only {n} QCT tracts — expected 100+"


def test_oz1_plausible(combined):
    """OZ 1.0 should have at least 50 OK tracts."""
    n = combined["is_oz1"].sum()
    assert n >= 50, f"Only {n} OZ1 tracts — expected 50+"


def test_geometry_valid(combined):
    """All geometries must be valid (EPSG:4326)."""
    assert combined.crs.to_epsg() == 4326, "CRS is not EPSG:4326"
    assert combined.geometry.is_valid.all(), "Some geometries are invalid"


def test_required_columns(combined):
    """Output schema columns must all be present."""
    required = {
        "geoid", "tract_name", "is_qct", "is_dda", "is_oz1",
        "is_oz2_eligible", "has_historic", "historic_count",
        "designation_count", "data_vintage", "geometry",
    }
    missing = required - set(combined.columns)
    assert not missing, f"Missing columns: {missing}"
