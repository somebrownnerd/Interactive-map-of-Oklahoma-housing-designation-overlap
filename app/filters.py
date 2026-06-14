"""Sidebar filter widgets and filter-application logic."""
from __future__ import annotations

import geopandas as gpd
import pandas as pd
import streamlit as st

# Column -> human label for each designation flag
DESIGNATION_META: dict[str, dict] = {
    "is_qct":          {"label": "QCT 2026",             "full": "LIHTC Qualified Census Tract (2026)"},
    "is_dda":          {"label": "DDA 2026",             "full": "Difficult Development Area (2026)"},
    "is_oz1":          {"label": "OZ 1.0",               "full": "Opportunity Zone 1.0 (designated)"},
    "is_oz2_eligible": {"label": "OZ 2.0 eligible",      "full": "Opportunity Zone 2.0 (eligible — not yet designated)"},
    "has_historic":    {"label": "Historic (NRHP)",       "full": "National Register of Historic Places"},
}


def render_filters(gdf: gpd.GeoDataFrame) -> dict:
    """
    Render designation checkboxes and overlap-count slider in the sidebar.
    Returns the current filter state as a plain dict.
    """
    st.header("Designation Layers")
    st.caption("Show tracts where **at least one** checked layer applies.")

    checks: dict[str, bool] = {}
    for col, meta in DESIGNATION_META.items():
        n = int(gdf[col].sum())
        checks[col] = st.checkbox(
            f"{meta['full']}  ({n:,} tracts)",
            value=True,
            key=f"chk_{col}",
        )

    st.divider()
    st.header("Overlap Filter")
    min_count = st.slider(
        "Minimum designation count",
        min_value=0,
        max_value=5,
        value=0,
        help=(
            "Only show tracts that carry at least this many designations total. "
            "Set to 2 to isolate tracts where designations stack."
        ),
        key="min_count_slider",
    )

    # Live tract count
    n_visible = _count_visible(gdf, checks, min_count)
    st.metric(
        "Visible tracts",
        f"{n_visible:,}",
        delta=f"{n_visible - len(gdf):,} vs all",
        delta_color="off",
    )

    if not any(checks.values()):
        st.info("No layers checked — showing all tracts.")

    return {"checks": checks, "min_count": min_count}


def apply_filters(gdf: gpd.GeoDataFrame, filters: dict) -> gpd.GeoDataFrame:
    """
    Return a copy of gdf containing only tracts that pass the active filters.

    Filter logic:
      Layer mask  — if any checkbox is checked, the tract must have at least
                    one of those designations (OR across checked columns).
                    If nothing is checked, all tracts pass.
      Count mask  — designation_count >= min_count (uses the pre-computed
                    total, not just the checked subset).
    """
    checks: dict[str, bool] = filters["checks"]
    min_count: int = filters["min_count"]

    checked_cols   = [col for col, active in checks.items() if active]
    unchecked_cols = [col for col, active in checks.items() if not active]
    all_checked    = len(unchecked_cols) == 0

    if all_checked or not checked_cols:
        # Everything on (default) or nothing on → show all tracts as the base.
        layer_mask = pd.Series(True, index=gdf.index)
    else:
        # Some layers deselected: show tracts where at least one checked
        # designation applies (OR across checked columns).
        layer_mask = gdf[checked_cols].any(axis=1)

    count_mask = gdf["designation_count"] >= min_count
    return gdf[layer_mask & count_mask].copy()


def _count_visible(gdf: gpd.GeoDataFrame, checks: dict, min_count: int) -> int:
    checked_cols   = [col for col, active in checks.items() if active]
    unchecked_cols = [col for col, active in checks.items() if not active]
    all_checked    = len(unchecked_cols) == 0
    layer_mask = (
        pd.Series(True, index=gdf.index)
        if all_checked or not checked_cols
        else gdf[checked_cols].any(axis=1)
    )
    return int((layer_mask & (gdf["designation_count"] >= min_count)).sum())
