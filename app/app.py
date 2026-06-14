"""Oklahoma Housing-Designation Overlap — Streamlit entry point."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
from streamlit_folium import st_folium

from app.data import load_combined
from app.filters import DESIGNATION_META, apply_filters, render_filters
from app.geocode import geocode_address, point_to_geoid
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

# ── session state defaults ─────────────────────────────────────────────────
OK_CENTER = [35.5, -98.5]

_SS_DEFAULTS: dict = {
    "geocode_result": None,   # last successful geocode result dict
    "map_center":     OK_CENTER,
    "map_zoom":       7,
    "map_key":        0,      # increments on each new address/reset to force st_folium remount
}
for _k, _v in _SS_DEFAULTS.items():
    if _k not in st.session_state:
        st.session_state[_k] = _v

# ── load data (cached once per session — Issue #8) ─────────────────────────
try:
    with st.spinner("Loading tract data..."):
        gdf = load_combined()
except FileNotFoundError as exc:
    st.error(str(exc))
    st.stop()

# ── sidebar ─────────────────────────────────────────────────────────────────
with st.sidebar:
    filters = render_filters(gdf)

    st.divider()
    st.header("Address Search")
    st.caption("Enter an Oklahoma address to zoom to its census tract.")

    with st.form("address_search"):
        addr_input = st.text_input(
            "Address",
            placeholder="e.g. 400 N Walker Ave, Oklahoma City, OK",
            label_visibility="collapsed",
        )
        c1, c2 = st.columns(2)
        submitted  = c1.form_submit_button("Search",     use_container_width=True)
        reset_btn  = c2.form_submit_button("Reset view", use_container_width=True)

    # Process form result (runs only on the rerun triggered by form submit)
    if submitted:
        if addr_input.strip():
            with st.spinner("Geocoding…"):
                geo = geocode_address(addr_input)
            err = geo.get("error")
            if err == "out_of_state":
                st.error(
                    "That address appears to be outside Oklahoma. "
                    "Only Oklahoma addresses are supported."
                )
            elif err == "no_match":
                st.warning("Address not found. Try including city and state (e.g. Oklahoma City, OK).")
            elif err:
                st.error(f"Geocoding failed: {err}")
            else:
                # Nominatim returns lat/lon only — resolve GEOID via spatial join (Issue #17)
                if geo["geoid"] is None:
                    geo["geoid"] = point_to_geoid(geo["lat"], geo["lon"], gdf)
                st.session_state.geocode_result = geo
                st.session_state.map_center     = [geo["lat"], geo["lon"]]
                st.session_state.map_zoom       = 13
                st.session_state.map_key       += 1   # force st_folium remount — Issue #14
                st.success(f"Found: {geo['matched_address']}")
        else:
            st.warning("Please enter an address.")

    if reset_btn:
        st.session_state.geocode_result = None
        st.session_state.map_center     = OK_CENTER
        st.session_state.map_zoom       = 7
        st.session_state.map_key       += 1   # force remount — Issue #14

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
            "**Geocoder:** US Census Geocoder (primary, returns tract GEOID); "
            "Nominatim/OSM (fallback, lat/lon only — GEOID resolved via "
            "point-in-polygon spatial join)."
        )

# ── apply filters ──────────────────────────────────────────────────────────
gdf_filtered = apply_filters(gdf, filters)

# ── build and render map ───────────────────────────────────────────────────
geo_result        = st.session_state.geocode_result
marker            = (
    (geo_result["lat"], geo_result["lon"])
    if geo_result and geo_result.get("lat") is not None
    else None
)
highlighted_geoid = geo_result.get("geoid") if geo_result else None

m = build_map(
    gdf_filtered,
    center=st.session_state.map_center,
    zoom=st.session_state.map_zoom,
    marker=marker,
    highlighted_geoid=highlighted_geoid,
)

st_folium(
    m,
    use_container_width=True,
    height=650,
    returned_objects=[],
    key=f"main_map_{st.session_state.map_key}",   # rotates on address change — Issue #14
)

# ── below-map metrics ──────────────────────────────────────────────────────
if not gdf_filtered.empty:
    n_overlap = int((gdf_filtered["designation_count"] >= 2).sum())
    cols = st.columns(4)
    cols[0].metric("Visible tracts",    f"{len(gdf_filtered):,}")
    cols[1].metric("Multi-designation", f"{n_overlap:,}",
                   help="Tracts with 2 or more designations")
    cols[2].metric("Max designations",  int(gdf_filtered["designation_count"].max()))
    cols[3].metric("Avg designations",  f"{gdf_filtered['designation_count'].mean():.2f}")
else:
    st.info(
        "No tracts match the current filters. "
        "Try unchecking some layers or lowering the overlap count."
    )

# ── tract designation panel ────────────────────────────────────────────────
if geo_result and geo_result.get("geoid"):
    geoid      = geo_result["geoid"]
    tract_rows = gdf[gdf["geoid"] == geoid]

    st.divider()
    if tract_rows.empty:
        st.warning(f"Tract {geoid} is not present in the combined dataset.")
    else:
        row = tract_rows.iloc[0]
        st.subheader(f"Tract {geoid}  —  {row['tract_name']}")
        st.caption(
            f"Geocoder: **{geo_result['source'].title()}**  ·  "
            f"Matched address: {geo_result['matched_address']}"
        )

        flag_cols = st.columns(len(DESIGNATION_META))
        for i, (col, meta) in enumerate(DESIGNATION_META.items()):
            val = bool(row[col])
            flag_cols[i].metric(
                meta["label"],
                "Yes" if val else "No",
                delta=None,
                help=meta["full"],
            )

        cnt  = int(row["designation_count"])
        hist = int(row["historic_count"])
        detail = f"Total designations: **{cnt}**"
        if hist:
            detail += f"  ·  NRHP features in tract: **{hist}**"
        st.caption(detail)

elif geo_result and geo_result.get("lat") is not None:
    st.divider()
    st.warning(
        "Address geocoded successfully but could not be matched to an Oklahoma "
        "census tract — it may fall outside tract boundaries in the dataset."
    )
