"""Step 01: download, clean and filter the building outlines.

Run:    python run_pipeline.py --tier full --steps s01
Saves:  data/interim/<tier>/buildings_clean.gpkg   (layer 'buildings')
        outputs/tables/T3_cleaning_counts.csv       (counts after every cleaning step)

Only the rows inside the study area plus the shadow buffer are kept from Google's
569 MB file; they are cached in data/raw/open_buildings_aoi.csv. bldg_id is the
row number in that cache, so ids stay the same for every tier and every re-run.
"""
from __future__ import annotations

import gzip
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import requests
import shapely
from pyproj import Transformer

from src import sources
from src.common import CFG, CRS, WGS84, aoi_buffered_bounds_utm, aoi_gdf, get_logger, get_tier, paths

log = get_logger("s01")
COLS = ["lat", "lon", "area_in_meters", "confidence", "geometry", "plus_code"]


def fetch_raw() -> Path:
    """Stream Google's Bengaluru file once and keep only rows near the full study area."""
    dest = sources.RAW / "open_buildings_aoi.csv"
    if dest.exists():
        return dest
    xmin, ymin, xmax, ymax = aoi_buffered_bounds_utm("full")
    lons, lats = Transformer.from_crs(CRS, WGS84, always_xy=True).transform([xmin, xmax, xmin, xmax], [ymin, ymin, ymax, ymax])
    pad = 0.001  # degrees, a safety margin; the exact cut is made later in metres
    west, east, south, north = min(lons) - pad, max(lons) + pad, min(lats) - pad, max(lats) + pad
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    total = kept = 0
    log.info("streaming the Bengaluru building file (569 MB), keeping rows near the study area ...")
    with requests.get(CFG["data"]["open_buildings_url"], stream=True, timeout=120) as r:
        r.raise_for_status()
        with gzip.GzipFile(fileobj=r.raw) as gz, open(tmp, "wb") as out:
            for line in gz:
                total += 1
                i = line.find(b",")
                lat = float(line[:i])
                if south <= lat <= north:
                    j = line.find(b",", i + 1)
                    if west <= float(line[i + 1:j]) <= east:
                        out.write(line)
                        kept += 1
                if total % 1_000_000 == 0:
                    log.info("  %d million rows read, %d kept", total // 1_000_000, kept)
    tmp.replace(dest)
    log.info("read %d rows, kept %d", total, kept)
    return dest


def largest_polygon(geom):
    """A valid polygon from any geometry: the largest polygon part, or None."""
    parts = [p for p in shapely.get_parts(geom) if p.geom_type == "Polygon" and not p.is_empty]
    if geom.geom_type == "GeometryCollection":
        parts = [p for g in shapely.get_parts(geom) for p in shapely.get_parts(g) if p.geom_type == "Polygon" and not p.is_empty]
    return max(parts, key=lambda p: p.area) if parts else None


def clean(raw: pd.DataFrame, tier: str):
    """Clean the outlines and return (GeoDataFrame, list of count rows)."""
    counts = []

    def log_step(step, n_after, note=""):
        counts.append({"step": step, "buildings": int(n_after), "note": note})

    raw = raw.copy()
    raw["bldg_id"] = np.arange(1, len(raw) + 1)
    raw["geom"] = shapely.from_wkt(raw["geometry"].values)
    gdf = gpd.GeoDataFrame(raw.drop(columns=["geometry"]), geometry="geom", crs=WGS84).to_crs(CRS)

    xmin, ymin, xmax, ymax = aoi_buffered_bounds_utm(tier)
    c = gdf.geometry.centroid
    gdf = gdf[(c.x >= xmin) & (c.x <= xmax) & (c.y >= ymin) & (c.y <= ymax)]
    log_step("1 outlines in study area + 300 m buffer", len(gdf), "Google Open Buildings v3, all confidence levels")

    n = len(gdf)
    gdf = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty]
    log_step("2 after dropping missing or empty shapes", len(gdf), f"{n - len(gdf)} dropped")

    bad = ~gdf.geometry.is_valid
    geoms = gdf.geometry.values.copy()
    if bad.any():
        geoms[bad.values] = shapely.make_valid(geoms[bad.values])
    multi = np.array([g.geom_type != "Polygon" for g in geoms])
    geoms = np.array([largest_polygon(g) if m else g for g, m in zip(geoms, multi)], dtype=object)
    gdf = gdf.set_geometry(gpd.GeoSeries(geoms, index=gdf.index, crs=CRS))
    n = len(gdf)
    gdf = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty]
    log_step("3 after repairing shapes", len(gdf), f"{int(bad.sum())} invalid shapes repaired, {int(multi.sum())} multi-part shapes reduced to their largest part, {n - len(gdf)} dropped")

    n = len(gdf)
    gdf = gdf[~pd.Series(shapely.to_wkb(gdf.geometry.values), index=gdf.index).duplicated()]
    log_step("4 after removing exact duplicates", len(gdf), f"{n - len(gdf)} dropped")

    n, cmin = len(gdf), CFG["buildings"]["confidence_min"]
    gdf = gdf[gdf["confidence"] >= cmin]
    log_step(f"5 confidence >= {cmin}", len(gdf), f"{n - len(gdf)} dropped (Google's 80% precision limit for this region)")

    gdf = gdf.assign(footprint_m2=gdf.geometry.area)
    n, amin = len(gdf), CFG["buildings"]["area_min_m2"]
    gdf = gdf[gdf["footprint_m2"] >= amin]
    log_step(f"6 area >= {amin} m2", len(gdf), f"{n - len(gdf)} dropped (too small for a 1 kW system)")

    aoi = aoi_gdf(tier).geometry.iloc[0]
    gdf = gdf.assign(in_aoi=gdf.geometry.centroid.within(aoi))
    log_step("7 final: inside the study area (analysed)", gdf["in_aoi"].sum(), "these get results")
    log_step("7 final: in the buffer ring (shade casters only)", (~gdf["in_aoi"]).sum(), "used for shadows, no results")

    ratio = (gdf["footprint_m2"] / gdf["area_in_meters"]).replace([np.inf, -np.inf], np.nan).dropna()
    log.info("area check: UTM area / Google area has median %.3f, 1st-99th percentile %.3f-%.3f",
             ratio.median(), ratio.quantile(0.01), ratio.quantile(0.99))

    bins = [v[0] for v in CFG["buildings"]["size_classes"].values()] + [np.inf]
    gdf["size_class"] = pd.cut(gdf["footprint_m2"], bins=bins, labels=list(CFG["buildings"]["size_classes"]), right=False).astype(str)
    c = gdf.geometry.centroid
    gdf = gdf.assign(cx=c.x.round(2), cy=c.y.round(2))
    keep = ["bldg_id", "plus_code", "confidence", "footprint_m2", "area_in_meters", "size_class", "in_aoi", "cx", "cy"]
    return gdf[keep + ["geom"]].rename_geometry("geometry").reset_index(drop=True), counts


def main() -> int:
    tier = get_tier()
    p = paths(tier)
    raw = pd.read_csv(fetch_raw(), header=None, names=COLS)
    gdf, counts = clean(raw, tier)

    table = pd.DataFrame(counts)
    table.to_csv(p["tables"] / "T3_cleaning_counts.csv", index=False)
    print(table.to_string(index=False))

    out = p["interim"] / "buildings_clean.gpkg"
    gdf.to_file(out, layer="buildings", driver="GPKG")
    inside = gdf[gdf["in_aoi"]]
    log.info("saved %s: %d buildings (%d analysed, %d buffer)", out.relative_to(sources.ROOT), len(gdf), len(inside), len(gdf) - len(inside))
    log.info("size classes (analysed): %s", inside["size_class"].value_counts().reindex(list(CFG["buildings"]["size_classes"])).to_dict())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
