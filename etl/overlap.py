"""
Phase 3 — Overlap engine.

Produces data/processed/combined.parquet — one row per Oklahoma census tract.

Join strategy:
  QCT / OZ1 / OZ2  ->  table join on geoid (exact match after Phase 2 normalisation)
  DDA              ->  spatial join (ZIP-based, no GEOID; intersects predicate)
  NRHP             ->  spatial join (points + polygons; intersects predicate)

All spatial operations run in CRS_AREA (EPSG:5070 NAD83 Conus Albers) per the
plan; results are stored back in CRS_DISPLAY (EPSG:4326).

Output schema (plan §9):
  geoid, tract_name, is_qct, is_dda, is_oz1, is_oz2_eligible,
  has_historic, historic_count, designation_count, geometry, data_vintage
"""
from __future__ import annotations

import geopandas as gpd
import pandas as pd

from config import COMBINED_PARQUET, CRS_AREA, CRS_DISPLAY, PROCESSED_DIR, RAW_DIR

DATA_VINTAGE = (
    "TIGER2024 / QCT2026 / DDA2026 / OZ1.0-2018 / OZ2.0-eligible-2026 / NRHP-current"
)

FLAG_COLS = ["is_qct", "is_dda", "is_oz1", "is_oz2_eligible", "has_historic"]


# ── loaders ────────────────────────────────────────────────────────────────

def _load(fname: str) -> gpd.GeoDataFrame:
    return gpd.read_parquet(RAW_DIR / fname)


# ── join helpers ───────────────────────────────────────────────────────────

def _table_flag(base: gpd.GeoDataFrame, other: gpd.GeoDataFrame, col: str = "geoid") -> pd.Series:
    """Return a boolean Series: True where base[col] appears in other[col]."""
    return base[col].isin(set(other[col]))


def _spatial_flag(
    base_ea: gpd.GeoDataFrame,
    other_ea: gpd.GeoDataFrame,
) -> tuple[pd.Series, pd.Series]:
    """
    Left-spatial-join base_ea against other_ea (intersects).
    Returns (has_flag, count) as pd.Series aligned to base_ea's index.
    Both inputs must already be in the equal-area CRS.
    """
    joined = gpd.sjoin(
        base_ea[["geometry"]],
        other_ea[["geometry"]],
        how="left",
        predicate="intersects",
    )
    matched = joined[joined["index_right"].notna()]

    # Count distinct right-side features per tract (nunique avoids
    # double-counting when a point sits exactly on a tract boundary)
    counts = matched.groupby(level=0)["index_right"].nunique()

    # Build a Series with every base row present (unmatched rows -> 0)
    count_series = pd.Series(0, index=base_ea.index, dtype=int)
    count_series.update(counts)
    flag_series = count_series > 0
    return flag_series, count_series


# ── main build function ────────────────────────────────────────────────────

def build_combined() -> gpd.GeoDataFrame:
    """
    Load all cleaned raw layers, join them onto the TIGER tract base,
    and write data/processed/combined.parquet.
    Returns the combined GeoDataFrame.
    """
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    # ── 1. Base: TIGER tracts ───────────────────────────────────────────────
    print("Loading TIGER tracts (base) ...")
    tiger = _load("tiger_tracts.parquet")

    # Keep only the columns we need for the output schema
    combined = tiger[["geoid", "NAMELSAD", "geometry"]].copy()
    combined = combined.rename(columns={"NAMELSAD": "tract_name"})

    assert combined["geoid"].is_unique, "TIGER geoid is not unique — check source data"
    assert combined.crs.to_epsg() == CRS_DISPLAY
    print(f"  Base: {len(combined):,} tracts  CRS=EPSG:{combined.crs.to_epsg()}")

    # ── 2. Table joins (QCT / OZ1 / OZ2) ───────────────────────────────────
    print("Table-joining QCT, OZ1, OZ2 by geoid ...")
    qct = _load("qct.parquet")
    oz1 = _load("oz1.parquet")
    oz2 = _load("oz2_eligible.parquet")

    combined["is_qct"]          = _table_flag(combined, qct)
    combined["is_oz1"]          = _table_flag(combined, oz1)
    combined["is_oz2_eligible"] = _table_flag(combined, oz2)

    print(f"  is_qct:         {combined['is_qct'].sum():>4} tracts")
    print(f"  is_oz1:         {combined['is_oz1'].sum():>4} tracts")
    print(f"  is_oz2_eligible:{combined['is_oz2_eligible'].sum():>4} tracts")

    # ── 3. DDA spatial join ─────────────────────────────────────────────────
    # DDA is ZIP-based — no GEOID to join on; use spatial intersection.
    # Issue #9: documented attribution rule = any spatial overlap.
    print("Spatial-joining DDA (ZIP polygons -> tracts) in EPSG:5070 ...")
    dda = _load("dda.parquet")

    tracts_ea = combined[["geoid", "geometry"]].to_crs(CRS_AREA)
    dda_ea    = dda[["geometry"]].to_crs(CRS_AREA)

    is_dda, _ = _spatial_flag(tracts_ea, dda_ea)
    combined["is_dda"] = is_dda.values  # numpy array — avoids index-alignment surprises
    print(f"  is_dda:         {combined['is_dda'].sum():>4} tracts")

    # ── 4. Historic spatial join ────────────────────────────────────────────
    print("Spatial-joining NRHP (points + polygons -> tracts) in EPSG:5070 ...")
    hist_pts  = _load("historic_points.parquet")
    hist_poly = _load("historic_polygons.parquet")

    historic_all = gpd.GeoDataFrame(
        pd.concat(
            [hist_pts[["geometry"]], hist_poly[["geometry"]]],
            ignore_index=True,
        ),
        crs=CRS_DISPLAY,
    )
    historic_ea = historic_all.to_crs(CRS_AREA)

    has_historic, historic_count = _spatial_flag(tracts_ea, historic_ea)
    combined["has_historic"]   = has_historic.values
    combined["historic_count"] = historic_count.values
    print(f"  has_historic:   {combined['has_historic'].sum():>4} tracts")

    # ── 5. Designation count ────────────────────────────────────────────────
    combined["designation_count"] = (
        combined[FLAG_COLS].astype(int).sum(axis=1).astype(int)
    )

    # ── 6. Data vintage ─────────────────────────────────────────────────────
    combined["data_vintage"] = DATA_VINTAGE

    # ── 7. Pre-simplified geometry for map rendering (Issue #7) ─────────────
    # Stored alongside full-precision geometry so map_view.py never calls
    # .simplify() at render time (every rerun).
    combined["geometry_simplified"] = combined.geometry.simplify(
        0.001, preserve_topology=True
    )

    # ── 8. Final column order ───────────────────────────────────────────────
    col_order = [
        "geoid", "tract_name",
        "is_qct", "is_dda", "is_oz1", "is_oz2_eligible",
        "has_historic", "historic_count", "designation_count",
        "data_vintage", "geometry", "geometry_simplified",
    ]
    combined = combined[col_order]

    # ── 9. Save ─────────────────────────────────────────────────────────────
    combined.to_parquet(COMBINED_PARQUET, engine="pyarrow")
    print(f"\nWrote {COMBINED_PARQUET}  ({len(combined):,} rows)")

    return combined


# ── verification / crosstab ────────────────────────────────────────────────

def print_crosstab(combined: gpd.GeoDataFrame) -> None:
    print("\n-- Designation-count crosstab ----------------------------------")
    ct = combined["designation_count"].value_counts().sort_index()
    for count, n in ct.items():
        bar = "#" * min(n // 5, 60)
        print(f"  {count} designations: {n:>5} tracts  {bar}")

    print("\n-- Per-flag totals ---------------------------------------------")
    for col in FLAG_COLS + ["designation_count"]:
        if combined[col].dtype == bool:
            print(f"  {col:<22} True={combined[col].sum():>5}  False={( ~combined[col]).sum():>5}")
        else:
            print(f"  {col:<22} min={combined[col].min()}  max={combined[col].max()}  mean={combined[col].mean():.2f}")


def main() -> None:
    combined = build_combined()
    print_crosstab(combined)

    # Quick DoD checks (full assertions live in tests/test_overlap.py)
    assert combined["geoid"].is_unique,              "geoid not unique"
    assert (combined["designation_count"] >= 0).all(),"designation_count < 0"
    assert (combined["designation_count"] <= 5).all(),"designation_count > 5"
    assert (combined["designation_count"] >= 2).any(),"no tract has >= 2 designations"
    print("\n[PASS] All quick DoD checks passed.")


if __name__ == "__main__":
    main()
