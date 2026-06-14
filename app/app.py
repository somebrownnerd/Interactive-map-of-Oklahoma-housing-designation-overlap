"""Oklahoma Housing-Designation Overlap — Streamlit entry point."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import folium
import streamlit as st
from streamlit_folium import st_folium

from app.data import load_combined

# ── page config ────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Oklahoma Housing-Designation Overlap",
    page_icon="map",
    layout="wide",
)

st.title("Oklahoma Housing-Designation Overlap Map")
st.caption(
    "LIHTC Qualified Census Tracts  ·  Difficult Development Areas  ·  "
    "Opportunity Zones  ·  National Register of Historic Places"
)

# ── load data (cached — Issue #8) ─────────────────────────────────────────
try:
    with st.spinner("Loading tract data..."):
        gdf = load_combined()
except FileNotFoundError as exc:
    st.error(str(exc))
    st.stop()

# ── sidebar: basic metrics ─────────────────────────────────────────────────
with st.sidebar:
    st.header("Dataset")
    st.metric("Oklahoma Tracts", f"{len(gdf):,}")
    st.metric("QCT tracts",      f"{gdf['is_qct'].sum():,}")
    st.metric("DDA tracts",      f"{gdf['is_dda'].sum():,}")
    st.metric("OZ 1.0 tracts",   f"{gdf['is_oz1'].sum():,}")
    st.metric("OZ 2.0 eligible", f"{gdf['is_oz2_eligible'].sum():,}")
    st.metric("Historic tracts", f"{gdf['has_historic'].sum():,}")
    st.divider()
    st.caption(
        "Filters and overlap highlighting will appear here in Phase 5.  "
        "Address search in Phase 6."
    )

# ── build Folium map ───────────────────────────────────────────────────────
# Inline simplification for initial render performance.
# Phase 7 adds geometry_simplified column to combined.parquet.
display_gdf = gdf[["geoid", "tract_name", "designation_count", "geometry"]].copy()
display_gdf["geometry"] = display_gdf.geometry.simplify(
    tolerance=0.001, preserve_topology=True
)

OK_CENTER = [35.5, -98.5]

m = folium.Map(
    location=OK_CENTER,
    zoom_start=7,
    tiles="CartoDB positron",
)

folium.GeoJson(
    display_gdf.__geo_interface__,
    name="Census Tracts",
    style_function=lambda _: {
        "fillColor": "#6baed6",
        "color":     "#2171b5",
        "weight":    0.5,
        "fillOpacity": 0.25,
    },
    tooltip=folium.GeoJsonTooltip(
        fields=["geoid", "tract_name", "designation_count"],
        aliases=["GEOID:", "Tract:", "Designations:"],
        sticky=False,
    ),
).add_to(m)

# ── render map ─────────────────────────────────────────────────────────────
# st_folium returns interaction state; keep returned_objects minimal for speed.
st_folium(
    m,
    use_container_width=True,
    height=640,
    returned_objects=[],
    key="main_map",
)
