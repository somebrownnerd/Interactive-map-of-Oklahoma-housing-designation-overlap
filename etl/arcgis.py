"""Paginated ArcGIS REST FeatureServer / MapServer -> GeoDataFrame helper."""
from __future__ import annotations

import geopandas as gpd
import pandas as pd
import requests

from config import ARCGIS_PAGE_SIZE


def fetch_layer_info(service_url: str, layer_id: int = 0) -> dict:
    """Return JSON metadata for one layer (fields, maxRecordCount, etc.)."""
    url = f"{service_url.rstrip('/')}/{layer_id}"
    resp = requests.get(url, params={"f": "json"}, timeout=30)
    resp.raise_for_status()
    info = resp.json()
    if "error" in info:
        raise RuntimeError(f"ArcGIS error from {url}: {info['error']}")
    return info


def fetch_all(
    service_url: str,
    layer_id: int = 0,
    where: str = "1=1",
    out_fields: str = "*",
    label: str = "",
) -> gpd.GeoDataFrame:
    """
    Pull every feature from an ArcGIS FeatureServer/MapServer layer via offset pagination.
    Requests outSR=4326 so all geometry arrives in WGS84.
    Raises RuntimeError on any ArcGIS service error.
    """
    base = f"{service_url.rstrip('/')}/{layer_id}/query"

    info = fetch_layer_info(service_url, layer_id)
    server_max = info.get("maxRecordCount", ARCGIS_PAGE_SIZE)
    page_size = min(ARCGIS_PAGE_SIZE, server_max)

    frames: list[gpd.GeoDataFrame] = []
    offset = 0

    while True:
        params = {
            "where": where,
            "outFields": out_fields,
            "outSR": "4326",
            "f": "geojson",
            "resultOffset": offset,
            "resultRecordCount": page_size,
            "returnGeometry": "true",
            "orderByFields": "OBJECTID",
        }
        resp = requests.get(base, params=params, timeout=120)
        resp.raise_for_status()
        data = resp.json()

        if "error" in data:
            raise RuntimeError(f"Query error [{label or base}]: {data['error']}")

        features = data.get("features", [])
        if not features:
            break

        gdf = gpd.GeoDataFrame.from_features(features, crs=4326)
        frames.append(gdf)
        offset += len(features)

        if not data.get("exceededTransferLimit", False):
            break

        tag = f" [{label}]" if label else ""
        print(f"  paginating{tag}: {offset} records so far ...", flush=True)

    if not frames:
        return gpd.GeoDataFrame(geometry=gpd.GeoSeries([], crs=4326), crs=4326)

    out = pd.concat(frames, ignore_index=True)
    if not isinstance(out, gpd.GeoDataFrame):
        out = gpd.GeoDataFrame(out, geometry="geometry", crs=4326)
    if out.crs is None:
        out = out.set_crs(4326)
    return out
