"""Shared helpers: configuration, paths, study-area geometry and logging."""
from __future__ import annotations

import json
import logging
import math
import os
import time
from pathlib import Path

import geopandas as gpd
import yaml
from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[1]

# GDAL settings for fast windowed reads of cloud-hosted GeoTIFFs
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif")
os.environ.setdefault("GDAL_HTTP_MULTIRANGE", "YES")
os.environ.setdefault("GDAL_HTTP_MERGE_CONSECUTIVE_RANGES", "YES")
os.environ.setdefault("GDAL_HTTP_TIMEOUT", "120")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "4")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "2")
os.environ.setdefault("VSI_CACHE", "TRUE")
os.environ.setdefault("VSI_CACHE_SIZE", "500000000")


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


CFG = load_config()
CRS = CFG["project"]["crs_analysis"]
WGS84 = CFG["project"]["crs_geographic"]
TZ = CFG["project"]["timezone"]
TIERS = ("full", "tierA")


def get_tier() -> str:
    """Tier is chosen with the TIER environment variable: 'full' (default) or 'tierA'."""
    tier = os.environ.get("TIER", "full")
    if tier not in TIERS:
        raise ValueError(f"Unknown tier {tier!r}; use one of: {', '.join(TIERS)}")
    return tier


def paths(tier: str | None = None) -> dict:
    tier = tier or get_tier()
    interim = ROOT / "data" / "interim" / tier
    out = ROOT / "outputs" if tier == "full" else ROOT / "outputs" / tier
    p = {
        "raw": ROOT / "data" / "raw",
        "interim": interim,
        "out": out,
        "maps": out / "maps",
        "figures": out / "figures",
        "tables": out / "tables",
        "web": out / "web",
        "qgis": ROOT / "qgis",
    }
    for v in p.values():
        v.mkdir(parents=True, exist_ok=True)
    return p


def aoi_bounds_wgs84(tier: str | None = None) -> tuple:
    return tuple(CFG["aoi"][tier or get_tier()])


def aoi_gdf(tier: str | None = None, crs: str = CRS) -> gpd.GeoDataFrame:
    g = gpd.GeoDataFrame(geometry=[box(*aoi_bounds_wgs84(tier))], crs=WGS84)
    return g.to_crs(crs)


def aoi_buffered_bounds_utm(tier: str | None = None) -> tuple:
    """AOI bounds in UTM, expanded by the shadow buffer and snapped to whole metres."""
    b = aoi_gdf(tier).total_bounds
    d = CFG["aoi"]["shadow_buffer_m"]
    return (math.floor(b[0] - d), math.floor(b[1] - d), math.ceil(b[2] + d), math.ceil(b[3] + d))


def get_logger(name: str) -> logging.Logger:
    log = logging.getLogger(name)
    if not log.handlers:
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter("%(asctime)s  %(name)s  %(message)s", "%H:%M:%S"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
    return log


class Timer:
    def __init__(self, log: logging.Logger, label: str):
        self.log, self.label = log, label

    def __enter__(self):
        self.t0 = time.time()
        self.log.info("%s ...", self.label)
        return self

    def __exit__(self, *exc):
        self.log.info("%s done in %.1f s", self.label, time.time() - self.t0)


def save_json(obj, path: Path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, default=float)


def load_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)
