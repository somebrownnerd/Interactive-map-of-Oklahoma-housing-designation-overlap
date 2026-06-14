"""Download each source layer for Oklahoma -> data/raw/ as GeoParquet.

Field names were discovered by inspecting each service at <url>/<layer_id>?f=json
before writing this module — none are assumed.

Layer catalogue (confirmed):
  QCT 2026    FeatureServer layer 0   STATE='40' (FIPS)    GEOID (11-char)
  DDA 2026    FeatureServer layer 0   no state field        ZCTA5 (ZIP-based)
  OZ 1.0      FeatureServer layer 13  STATE='40' (FIPS)    GEOID10 (11-char)
  OZ 2.0      FeatureServer layer 0   STATE='40' (FIPS)    GEOID (11-char)
  NRHP pts    MapServer layer 0       State='OK' (abbrev)
  NRHP polys  MapServer layer 1       State='OK' (abbrev)
"""
from __future__ import annotations

import io
import shutil
import zipfile

import geopandas as gpd
import requests

from config import CRS_DISPLAY, OK_FIPS, RAW_DIR, SOURCES
from etl.arcgis import fetch_all


# ── helpers ────────────────────────────────────────────────────────────────

def _ensure_dirs() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)


def _summary(name: str, gdf: gpd.GeoDataFrame, state_field: str | None = None) -> None:
    """Print verification row-counts, CRS, geometry types, and join-key sample."""
    sep = "=" * 60
    print(f"\n{sep}")
    print(f"  Layer:    {name}")
    print(f"  Rows:     {len(gdf):,}")
    print(f"  CRS:      {gdf.crs}")
    if not gdf.empty and "geometry" in gdf.columns:
        gt = gdf.geometry.geom_type.value_counts().to_dict()
        print(f"  Geometry: {gt}")
    if state_field and state_field in gdf.columns:
        sample = sorted(gdf[state_field].dropna().unique())[:8]
        print(f"  {state_field} (sample): {sample}")
    geoid_col = next(
        (c for c in gdf.columns if c.upper() in ("GEOID", "GEOID10")),
        None,
    )
    if geoid_col:
        sample = gdf[geoid_col].dropna().head(3).tolist()
        print(f"  {geoid_col} (sample): {sample}")
    print(f"  Columns:  {list(gdf.columns)}")
    print(sep)


# ── per-source downloaders ──────────────────────────────────────────────────

def download_tiger_tracts() -> gpd.GeoDataFrame:
    """Download TIGER/Line 2024 census tracts for Oklahoma (ZIP already state-filtered)."""
    print("\n[1/6] TIGER/Line 2024 tracts (OK) ...")
    resp = requests.get(SOURCES["tiger_tracts"], timeout=180)
    resp.raise_for_status()

    tmp = RAW_DIR / "_tiger_tmp"
    with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
        z.extractall(tmp)

    shp_files = sorted(tmp.glob("*.shp"))
    if not shp_files:
        raise FileNotFoundError("No .shp found in TIGER zip")

    gdf = gpd.read_file(shp_files[0], engine="pyogrio")
    shutil.rmtree(tmp, ignore_errors=True)

    if gdf.crs and gdf.crs.to_epsg() != CRS_DISPLAY:
        gdf = gdf.to_crs(CRS_DISPLAY)

    _summary("TIGER Tracts (OK)", gdf, "STATEFP")

    out = RAW_DIR / "tiger_tracts.parquet"
    gdf.to_parquet(out, engine="pyarrow")
    print(f"  -> {out}")
    return gdf


def download_qct() -> gpd.GeoDataFrame:
    """Download HUD LIHTC QCT 2026 for Oklahoma. STATE field holds two-digit FIPS."""
    print("\n[2/6] HUD QCT 2026 (OK) ...")
    gdf = fetch_all(
        SOURCES["qct_2026_service"],
        layer_id=0,
        where=f"STATE = '{OK_FIPS}'",
        label="QCT2026",
    )
    if gdf.crs and gdf.crs.to_epsg() != CRS_DISPLAY:
        gdf = gdf.to_crs(CRS_DISPLAY)

    _summary("QCT 2026 (OK)", gdf, "STATE")

    out = RAW_DIR / "qct.parquet"
    gdf.to_parquet(out, engine="pyarrow")
    print(f"  -> {out}")
    return gdf


def download_dda() -> gpd.GeoDataFrame:
    """
    Download HUD DDA 2026 (all records — national).

    DDA is ZIP-based (ZCTA5 field); no state FIPS field exists.  Oklahoma tracts
    will be attributed via spatial intersection in Phase 3 (Issue #9).
    """
    print("\n[3/6] HUD DDA 2026 (national — spatial join in Phase 3) ...")
    print("  Note: no state FIPS field on DDA; downloading all records.")
    gdf = fetch_all(
        SOURCES["dda_2026_service"],
        layer_id=0,
        where="1=1",
        label="DDA2026",
    )
    if gdf.crs and gdf.crs.to_epsg() != CRS_DISPLAY:
        gdf = gdf.to_crs(CRS_DISPLAY)

    _summary("DDA 2026 (national)", gdf, "DDA_TYPE")

    out = RAW_DIR / "dda.parquet"
    gdf.to_parquet(out, engine="pyarrow")
    print(f"  -> {out}")
    return gdf


def download_oz1() -> gpd.GeoDataFrame:
    """
    Download HUD Opportunity Zones 1.0 for Oklahoma.
    Layer 13 (not 0 — service has a non-standard root layer id).
    STATE field holds two-digit FIPS; join key is GEOID10.
    """
    print("\n[4/6] OZ 1.0 (OK) ...")
    gdf = fetch_all(
        SOURCES["oz1_service"],
        layer_id=13,
        where=f"STATE = '{OK_FIPS}'",
        label="OZ1",
    )
    if gdf.crs and gdf.crs.to_epsg() != CRS_DISPLAY:
        gdf = gdf.to_crs(CRS_DISPLAY)

    _summary("OZ 1.0 (OK)", gdf, "STATE")

    out = RAW_DIR / "oz1.parquet"
    gdf.to_parquet(out, engine="pyarrow")
    print(f"  -> {out}")
    return gdf


def download_oz2_eligible() -> gpd.GeoDataFrame:
    """
    Download OZ 2.0 eligible census tracts for Oklahoma.
    STATE field holds two-digit FIPS; join key is GEOID.
    Designations not final until late 2026 — stored as is_oz2_eligible boolean.
    """
    print("\n[5/6] OZ 2.0 eligible (OK) ...")
    print("  Note: OZ 2.0 designations not final until late 2026.")
    gdf = fetch_all(
        SOURCES["oz2_service"],
        layer_id=0,
        where=f"STATE = '{OK_FIPS}'",
        label="OZ2",
    )
    if gdf.crs and gdf.crs.to_epsg() != CRS_DISPLAY:
        gdf = gdf.to_crs(CRS_DISPLAY)

    _summary("OZ 2.0 eligible (OK)", gdf, "STATE")

    out = RAW_DIR / "oz2_eligible.parquet"
    gdf.to_parquet(out, engine="pyarrow")
    print(f"  -> {out}")
    return gdf


def download_historic() -> tuple:
    """
    Download NPS NRHP historic places for Oklahoma — points (layer 0) and
    polygons (layer 1).  Both layers filter on State='OK' (abbreviation).
    Historic layer is supplementary and lower-confidence (Issue #6).
    """
    print("\n[6/6] NPS NRHP historic places (OK) ...")
    service_url = SOURCES["nrhp_mapserver"]
    # State field holds full state name (e.g. 'OKLAHOMA'), not abbreviation
    where = "State = 'OKLAHOMA'"

    results = []
    for layer_id, label, fname in [
        (0, "NRHP Points",   "historic_points.parquet"),
        (1, "NRHP Polygons", "historic_polygons.parquet"),
    ]:
        print(f"\n  Fetching layer {layer_id}: {label} ...")
        try:
            gdf = fetch_all(service_url, layer_id=layer_id, where=where, label=label)
            if gdf.crs and gdf.crs.to_epsg() != CRS_DISPLAY:
                gdf = gdf.to_crs(CRS_DISPLAY)
            _summary(f"{label} (OK)", gdf, "State")
            out = RAW_DIR / fname
            gdf.to_parquet(out, engine="pyarrow")
            print(f"  -> {out}")
            results.append(gdf)
        except Exception as exc:
            print(f"  ERROR: {exc}")
            print("  -> Skipping. Historic layer is supplementary (Issue #6).")
            results.append(gpd.GeoDataFrame())

    return tuple(results)


# ── main ───────────────────────────────────────────────────────────────────

def main() -> None:
    _ensure_dirs()

    print("=" * 60)
    print("Oklahoma Overlap App — Phase 1: Data Acquisition")
    print("=" * 60)

    tiger                 = download_tiger_tracts()
    qct                   = download_qct()
    dda                   = download_dda()
    oz1                   = download_oz1()
    oz2                   = download_oz2_eligible()
    hist_pts, hist_polys  = download_historic()

    print("\n" + "=" * 60)
    print("PHASE 1 SUMMARY")
    print("=" * 60)

    catalog = [
        ("tiger_tracts",    tiger,      50,  "base geometry"),
        ("qct",             qct,        200, "expect 200+ OK QCTs"),
        ("dda",             dda,        10,  "national ZIP-based"),
        ("oz1",             oz1,        100, "expect 100+ OK OZs"),
        ("oz2_eligible",    oz2,        100, "expect 100+ OK OZ2 eligible"),
        ("historic_points", hist_pts,   1,   "supplementary"),
        ("historic_polys",  hist_polys, 1,   "supplementary"),
    ]

    all_pass = True
    for name, gdf, min_rows, note in catalog:
        n = len(gdf) if gdf is not None and not gdf.empty else 0
        ok = n >= min_rows
        flag = "PASS" if ok else "WARN"
        print(f"  [{flag}] {name:<20} {n:>6} rows   {note}")
        if not ok:
            all_pass = False

    print()
    print("Phase 1 complete." if all_pass else "Phase 1 complete — review warnings above.")


if __name__ == "__main__":
    main()
