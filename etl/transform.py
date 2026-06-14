"""
Phase 2 — Cleaning and normalization.

For each raw layer:
  1. CRS:   assert or reproject to EPSG:4326 (CRS_DISPLAY).
  2. GEOID: zero-pad to 11-char string; rename any variant (GEOID10) to 'geoid';
            assert all values start with '40' (Oklahoma FIPS).
  3. Geom:  make_valid(), drop null/empty, assert is_valid.all().

Saves cleaned files back to data/raw/ (overwrites).
Run standalone: python -m etl.transform
"""
from __future__ import annotations

import geopandas as gpd
from shapely import make_valid

from config import CRS_DISPLAY, OK_FIPS, RAW_DIR


# ── primitive transforms ────────────────────────────────────────────────────

def normalize_crs(gdf: gpd.GeoDataFrame, name: str) -> gpd.GeoDataFrame:
    """Assert EPSG:4326; reproject if not."""
    if gdf.crs is None:
        raise ValueError(f"[{name}] CRS is not set")
    epsg = gdf.crs.to_epsg()
    if epsg != CRS_DISPLAY:
        print(f"  [{name}] reprojecting EPSG:{epsg} -> EPSG:{CRS_DISPLAY}")
        gdf = gdf.to_crs(CRS_DISPLAY)
    return gdf


def validate_geometries(gdf: gpd.GeoDataFrame, name: str) -> gpd.GeoDataFrame:
    """
    Run make_valid() on any invalid geometry (Shapely 2.x vectorised call),
    then drop rows that are still null or empty.
    Raises if any geometry remains invalid after repair.
    """
    gdf = gdf.copy()

    # Vectorised make_valid — much faster than .apply() in Shapely 2.x
    n_invalid_before = int((~gdf.geometry.is_valid).sum())
    if n_invalid_before:
        gdf["geometry"] = make_valid(gdf.geometry.values)
        n_invalid_after = int((~gdf.geometry.is_valid).sum())
        n_fixed = n_invalid_before - n_invalid_after
        print(f"  [{name}] make_valid: fixed {n_fixed}/{n_invalid_before} invalid geometries")

    # Drop null / empty
    bad = gdf.geometry.isna() | gdf.geometry.is_empty
    n_drop = int(bad.sum())
    if n_drop:
        gdf = gdf[~bad].copy()
        print(f"  [{name}] dropped {n_drop} null/empty geometries")

    # Hard assertion
    n_still_bad = int((~gdf.geometry.is_valid).sum())
    if n_still_bad:
        raise RuntimeError(f"[{name}] {n_still_bad} geometries still invalid after make_valid()")

    return gdf


def normalize_geoid(gdf: gpd.GeoDataFrame, col: str, name: str) -> gpd.GeoDataFrame:
    """
    Coerce `col` to a zero-padded 11-character string and rename it to 'geoid'.
    Asserts:
      - all values are exactly 11 chars
      - all values start with OK_FIPS ('40')
    Issue #4: never let GEOID become an int (strips leading zeros).
    """
    if col not in gdf.columns:
        raise KeyError(f"[{name}] GEOID column '{col}' not found. Available: {list(gdf.columns)}")

    gdf = gdf.copy()
    gdf[col] = gdf[col].astype(str).str.strip().str.zfill(11)

    bad_len = int((gdf[col].str.len() != 11).sum())
    if bad_len:
        sample = gdf.loc[gdf[col].str.len() != 11, col].head(3).tolist()
        raise ValueError(f"[{name}] {bad_len} GEOIDs not 11 chars after zfill. Sample: {sample}")

    bad_prefix = int((~gdf[col].str.startswith(OK_FIPS)).sum())
    if bad_prefix:
        sample = gdf.loc[~gdf[col].str.startswith(OK_FIPS), col].head(3).tolist()
        raise ValueError(f"[{name}] {bad_prefix} GEOIDs don't start with '{OK_FIPS}'. Sample: {sample}")

    if col != "geoid":
        gdf = gdf.rename(columns={col: "geoid"})

    return gdf


# ── per-layer pipeline ──────────────────────────────────────────────────────

def _run(name: str, fname: str, geoid_col: str | None = None) -> gpd.GeoDataFrame:
    """Load, clean, save a single raw layer. Returns the cleaned GeoDataFrame."""
    path = RAW_DIR / fname
    gdf = gpd.read_parquet(path)
    n_in = len(gdf)

    gdf = normalize_crs(gdf, name)
    gdf = validate_geometries(gdf, name)
    if geoid_col:
        gdf = normalize_geoid(gdf, geoid_col, name)

    gdf.to_parquet(path, engine="pyarrow")

    geoid_ok = ""
    if geoid_col or "geoid" in gdf.columns:
        col = "geoid" if "geoid" in gdf.columns else geoid_col
        geoid_ok = f"  geoid len={gdf['geoid'].str.len().unique().tolist()}  prefix_ok={gdf['geoid'].str.startswith(OK_FIPS).all()}"

    print(
        f"  {name:<22} rows={len(gdf):>5} (in={n_in})  "
        f"crs=EPSG:{gdf.crs.to_epsg()}  "
        f"valid={gdf.geometry.is_valid.all()}"
        f"{geoid_ok}"
    )
    return gdf


# ── main ───────────────────────────────────────────────────────────────────

def main() -> None:
    print("=" * 70)
    print("Oklahoma Overlap App — Phase 2: Cleaning & Normalization")
    print("=" * 70)
    print()

    # (name, filename, geoid_col or None)
    layers = [
        ("TIGER tracts",      "tiger_tracts.parquet",    "GEOID"),
        ("QCT 2026",          "qct.parquet",             "GEOID"),
        ("DDA 2026",          "dda.parquet",             None),       # ZIP-based, no GEOID
        ("OZ 1.0",            "oz1.parquet",             "GEOID10"),  # renamed -> geoid
        ("OZ 2.0 eligible",   "oz2_eligible.parquet",    "GEOID"),
        ("NRHP points",       "historic_points.parquet", None),
        ("NRHP polygons",     "historic_polygons.parquet", None),
    ]

    results = {}
    all_pass = True

    for name, fname, geoid_col in layers:
        try:
            gdf = _run(name, fname, geoid_col)
            results[name] = gdf
        except Exception as exc:
            print(f"  [ERROR] {name}: {exc}")
            all_pass = False

    # ── Definition of Done verification ────────────────────────────────────
    print()
    print("=" * 70)
    print("PHASE 2 DEFINITION OF DONE")
    print("=" * 70)

    checks = []
    for name, gdf in results.items():
        crs_ok    = gdf.crs is not None and gdf.crs.to_epsg() == CRS_DISPLAY
        valid_ok  = bool(gdf.geometry.is_valid.all())
        geoid_ok  = True
        geoid_msg = "n/a (no GEOID)"
        if "geoid" in gdf.columns:
            geoid_ok  = (
                (gdf["geoid"].str.len() == 11).all()
                and gdf["geoid"].str.startswith(OK_FIPS).all()
            )
            geoid_msg = f"11-char={( gdf['geoid'].str.len()==11).all()}  prefix_40={gdf['geoid'].str.startswith(OK_FIPS).all()}"

        passed = crs_ok and valid_ok and geoid_ok
        flag = "PASS" if passed else "FAIL"
        if not passed:
            all_pass = False
        checks.append((flag, name, crs_ok, valid_ok, geoid_msg))
        print(f"  [{flag}] {name:<22}  crs={crs_ok}  is_valid={valid_ok}  geoid={geoid_msg}")

    print()
    print("Phase 2 complete." if all_pass else "Phase 2 FAILED — see errors above.")


if __name__ == "__main__":
    main()
