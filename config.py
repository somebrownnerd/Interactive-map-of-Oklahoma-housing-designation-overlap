from pathlib import Path

# ── Oklahoma state identifier ──────────────────────────────────────────────
OK_FIPS = "40"

# ── Coordinate reference systems ───────────────────────────────────────────
CRS_DISPLAY = 4326    # WGS84 lat/lon — all layers stored and displayed here
CRS_AREA    = 5070    # NAD83 Conus Albers equal-area — used only for area/intersection math

# ── Local data paths ───────────────────────────────────────────────────────
BASE_DIR      = Path(__file__).parent
RAW_DIR       = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"

# ── Rough bounding box for Oklahoma (used to reject out-of-state geocode results) ─
# [min_lon, min_lat, max_lon, max_lat]
OK_BBOX = (-103.00, 33.60, -94.43, 37.00)

# ── Data-source URLs ────────────────────────────────────────────────────────
SOURCES = {
    # Census TIGER/Line 2024 tract boundaries for Oklahoma (FIPS 40)
    "tiger_tracts": (
        "https://www2.census.gov/geo/tiger/TIGER2024/TRACT/tl_2024_40_tract.zip"
    ),

    # HUD LIHTC Qualified Census Tracts (current + 2026)
    "qct_service":      "https://services.arcgis.com/VTyQ9soqVukalItT/ArcGIS/rest/services/Qualified_Census_Tracts/FeatureServer",
    "qct_2026_service": "https://services.arcgis.com/VTyQ9soqVukalItT/arcgis/rest/services/QUALIFIED_CENSUS_TRACTS_2026/FeatureServer",

    # HUD Difficult Development Areas (search HUD Open Data portal for latest)
    "dda_portal": "https://hudgis-hud.opendata.arcgis.com/",

    # HUD Opportunity Zones 1.0 (designated, in effect)
    "oz1_hud": "https://opportunityzones.hud.gov/",

    # OZ 2.0 eligibility (not yet designated; finalizes late 2026)
    "oz2_eligibility_map":  "https://opportunityzones.com/tools/oz-2-eligibility-map/",
    "oz2_novogradac_tool":  "https://www.novoco.com/resource-centers/opportunity-zones-resource-center/novogradac-opportunity-zones-20-mapping-tool",
    "oz2_eig_dashboard":    "https://www.arcgis.com/apps/dashboards/c473c71f0704408f934fbdc342caf1f1",

    # NPS National Register of Historic Places
    "nrhp_mapserver": "https://mapservices.nps.gov/arcgis/rest/services/cultural_resources/nrhp_locations/MapServer",
    "nrhp_points_opendata": "https://public-nps.opendata.arcgis.com/datasets/national-register-of-historic-places-points",

    # Oklahoma SHPO / Oklahoma Historical Society GIS
    "ok_shpo_gis": "https://www.okhistory.org/shpo/gis",

    # US Census Geocoder (primary; returns tract GEOID directly)
    "census_geocoder": "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress",
}

# ── ArcGIS REST pagination ──────────────────────────────────────────────────
ARCGIS_PAGE_SIZE = 1000   # records per request; server max is 2000 but 1000 is safer

# ── Output file names ───────────────────────────────────────────────────────
COMBINED_PARQUET = PROCESSED_DIR / "combined.parquet"
