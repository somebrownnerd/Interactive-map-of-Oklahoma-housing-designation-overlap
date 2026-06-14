"""
Folium map rendering.

Tracts are coloured by designation_count using a discrete ramp.
mapclassify is used to derive the break boundaries shown in the legend
(it behaves like identity for integers 0-5 but is wired in now so Phase 7
can swap to a continuous classifier without touching the rendering logic).
"""
from __future__ import annotations

import folium
import geopandas as gpd
import mapclassify
import numpy as np

# Discrete colour ramp: count -> hex colour
COUNT_COLORS: dict[int, str] = {
    0: "#f0f0f0",   # no designation  — very light grey
    1: "#c6dbef",   # 1               — light blue
    2: "#6baed6",   # 2               — medium blue
    3: "#2171b5",   # 3               — dark blue
    4: "#fd8d3c",   # 4               — orange
    5: "#bd0026",   # 5               — dark red
}

# Flag column -> display label (order sets popup row order)
FLAG_LABELS: dict[str, str] = {
    "is_qct":          "QCT 2026",
    "is_dda":          "DDA 2026",
    "is_oz1":          "OZ 1.0",
    "is_oz2_eligible": "OZ 2.0 eligible",
    "has_historic":    "Historic (NRHP)",
}


def _classify_counts(values: np.ndarray) -> list[int]:
    """
    Return sorted unique designation-count values present in the filtered set.
    Uses mapclassify.UniqueValues so the legend only shows counts that exist.
    Falls back to sorted-unique if < 2 distinct values.
    """
    unique = np.unique(values[~np.isnan(values.astype(float))]).astype(int)
    if len(unique) < 2:
        return unique.tolist()
    try:
        cls = mapclassify.UniqueValues(values)
        return sorted(int(b) for b in cls.bins)
    except Exception:
        return unique.tolist()


def build_map(
    gdf_filtered: gpd.GeoDataFrame,
    center: list[float],
    zoom: int = 7,
    marker: tuple[float, float] | None = None,
    highlighted_geoid: str | None = None,
) -> folium.Map:
    """
    Build a Folium map of gdf_filtered coloured by designation_count.
    Hover tooltip shows GEOID / tract name / count.
    Click popup lists every designation flag and their values.
    """
    m = folium.Map(location=center, zoom_start=zoom, tiles="CartoDB positron")

    if gdf_filtered.empty:
        folium.Marker(
            center,
            popup=folium.Popup("No tracts match the current filters.", max_width=250),
            icon=folium.Icon(color="gray", icon="info-sign"),
        ).add_to(m)
        return m

    # ── display layer ──────────────────────────────────────────────────────
    # Use the pre-simplified geometry stored in the parquet (Issue #7);
    # avoids re-running .simplify() on every Streamlit rerun.
    popup_cols = (
        ["geoid", "tract_name", "designation_count", "historic_count"]
        + list(FLAG_LABELS.keys())
    )
    has_simplified = "geometry_simplified" in gdf_filtered.columns
    display = gdf_filtered[popup_cols + ["geometry"]].copy()
    if has_simplified:
        display["geometry"] = gdf_filtered["geometry_simplified"].values
    else:
        display["geometry"] = display.geometry.simplify(0.001, preserve_topology=True)

    # Convert booleans to readable strings for popup display
    for col in FLAG_LABELS:
        display[col] = display[col].map({True: "Yes", False: "No"})

    # ── style function (reads designation_count from GeoJSON properties) ──
    def style_fn(feature: dict) -> dict:
        count = int(feature["properties"].get("designation_count", 0))
        return {
            "fillColor":   COUNT_COLORS.get(count, "#f0f0f0"),
            "color":       "#444",
            "weight":      0.5,
            "fillOpacity": 0.6,
        }

    # ── tooltip (hover) ───────────────────────────────────────────────────
    tooltip = folium.GeoJsonTooltip(
        fields=["geoid", "tract_name", "designation_count"],
        aliases=["GEOID:", "Tract:", "Designations:"],
        sticky=False,
        style="font-size:13px",
    )

    # ── popup (click) ─────────────────────────────────────────────────────
    popup_aliases = (
        ["GEOID", "Tract", "Total designations", "NRHP features"]
        + [FLAG_LABELS[k] for k in FLAG_LABELS]
    )
    popup_fields = (
        ["geoid", "tract_name", "designation_count", "historic_count"]
        + list(FLAG_LABELS.keys())
    )
    popup = folium.GeoJsonPopup(
        fields=popup_fields,
        aliases=popup_aliases,
        max_width=320,
        style="font-size:13px",
    )

    folium.GeoJson(
        display.__geo_interface__,
        name="Census Tracts",
        style_function=style_fn,
        tooltip=tooltip,
        popup=popup,
    ).add_to(m)

    # ── highlighted tract (orange border around the geocoded tract) ───────
    if highlighted_geoid is not None:
        hl = gdf_filtered[gdf_filtered["geoid"] == highlighted_geoid]
        if not hl.empty:
            hl_display = hl[["geoid", "geometry"]].copy()
            if has_simplified:
                hl_display["geometry"] = hl["geometry_simplified"].values
            else:
                hl_display["geometry"] = hl_display.geometry.simplify(
                    0.001, preserve_topology=True
                )
            folium.GeoJson(
                hl_display.__geo_interface__,
                name="Highlighted Tract",
                style_function=lambda _: {
                    "fillColor":   "none",
                    "color":       "#ff7700",
                    "weight":      3.5,
                    "fillOpacity": 0.0,
                },
            ).add_to(m)

    # ── geocoded-point marker ──────────────────────────────────────────────
    if marker is not None:
        lat_m, lon_m = marker
        folium.Marker(
            location=[lat_m, lon_m],
            popup=folium.Popup(
                f"Geocoded point<br>{lat_m:.5f}, {lon_m:.5f}", max_width=200
            ),
            icon=folium.Icon(color="orange", icon="home"),
        ).add_to(m)

    # ── legend ────────────────────────────────────────────────────────────
    _add_legend(m, gdf_filtered)

    return m


def _add_legend(m: folium.Map, gdf: gpd.GeoDataFrame) -> None:
    """Inject a fixed-position HTML legend for the count colour ramp."""
    present_counts = _classify_counts(gdf["designation_count"].values)

    rows = ""
    for c in present_counts:
        color = COUNT_COLORS.get(c, "#ccc")
        n     = int((gdf["designation_count"] == c).sum())
        label = f"{c} designation{'s' if c != 1 else ''}"
        rows += (
            f"<div style='display:flex;align-items:center;gap:7px;margin:3px 0'>"
            f"<div style='width:16px;height:16px;background:{color};"
            f"border:1px solid #666;border-radius:2px;flex-shrink:0'></div>"
            f"<span>{label} &mdash; {n:,}</span>"
            f"</div>"
        )

    html = f"""
    <div style='
        position : fixed;
        bottom   : 30px;
        right    : 10px;
        z-index  : 9999;
        background: white;
        padding  : 10px 14px;
        border-radius: 6px;
        border   : 1px solid #bbb;
        font-size: 13px;
        line-height: 1.6;
        box-shadow: 2px 2px 8px rgba(0,0,0,.18);
        min-width: 200px;
    '>
        <b style='font-size:14px'>Designation Count</b><br>
        {rows}
    </div>
    """
    m.get_root().html.add_child(folium.Element(html))
