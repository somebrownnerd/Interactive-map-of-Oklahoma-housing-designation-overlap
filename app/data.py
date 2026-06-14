"""Cached loader for combined.parquet (Issue #8)."""
from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root is on sys.path when this module is imported by Streamlit
sys.path.insert(0, str(Path(__file__).parent.parent))

import geopandas as gpd
import streamlit as st

from config import COMBINED_PARQUET


@st.cache_data(show_spinner=False)
def load_combined() -> gpd.GeoDataFrame:
    """
    Load combined.parquet once per session and return a copy to callers.
    @st.cache_data serialises the result so reruns don't re-read the file.
    """
    if not COMBINED_PARQUET.exists():
        raise FileNotFoundError(
            f"combined.parquet not found at {COMBINED_PARQUET}. "
            "Run `python -m etl.build_dataset` first."
        )
    return gpd.read_parquet(COMBINED_PARQUET)
