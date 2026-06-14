"""Oklahoma Housing-Designation Overlap — Streamlit entry point."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
from streamlit_folium import st_folium

from app.data import load_combined
from app.filters import apply_filters, render_filters
from app.map_view import build_map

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

# ── load data (cached once per session — Issue #8) ─────────────────────────
try:
    with st.spinner("Loading tract data..."):
        gdf = load_combined()
except FileNotFoundError as exc:
    st.error(str(exc))
    st.stop()

# ── sidebar: filters + data provenance ─────────────────────────────────────
with st.sidebar:
    filters = render_filters(gdf)
    st.divider()
    with st.expander("Data sources & caveats", expanded=False):
        st.caption(gdf["data_vintage"].iloc[0])
        st.caption(
            "**OZ 2.0:** shows *eligible* tracts only; designations are not "
            "final until late 2026."
        )
        st.caption(
            "**DDA:** attributed by spatial intersection of tract with "
            "ZIP-based DDA polygon (Issue #9)."
        )
        st.caption(
            "**Historic (NRHP):** supplementary layer; restricted/sensitive "
            "sites are omitted by NPS."
        )
        st.caption(
            "**Geocoder:** address search uses US Census Geocoder (free, no "
            "key); Nominatim fallback. Coming in Phase 6."
        )

# ── apply filters ──────────────────────────────────────────────────────────
gdf_filtered = apply_filters(gdf, filters)

# ── build and render map ───────────────────────────────────────────────────
OK_CENTER = [35.5, -98.5]
m = build_map(gdf_filtered, OK_CENTER, zoom=7)

st_folium(
    m,
    use_container_width=True,
    height=650,
    returned_objects=[],
    key="main_map",
)

# ── below-map summary ──────────────────────────────────────────────────────
if not gdf_filtered.empty:
    min_count = filters["min_count"]
    n_overlap = int((gdf_filtered["designation_count"] >= 2).sum())
    cols = st.columns(4)
    cols[0].metric("Visible tracts",    f"{len(gdf_filtered):,}")
    cols[1].metric("Multi-designation", f"{n_overlap:,}",
                   help="Tracts with 2 or more designations")
    cols[2].metric("Max designations",  int(gdf_filtered["designation_count"].max()))
    cols[3].metric("Avg designations",  f"{gdf_filtered['designation_count'].mean():.2f}")
else:
    st.info("No tracts match the current filters. Try unchecking some layers or lowering the overlap count.")

st.caption("Address search and zoom-to-tract coming in Phase 6.")
