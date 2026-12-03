"""Step 02: add building heights from the Open Buildings 2.5D layer.

Run:    python run_pipeline.py --tier full --steps s02
Reads:  data/interim/<tier>/buildings_clean.gpkg
Saves:  data/interim/<tier>/buildings_height.gpkg
        outputs/tables/T2_height_summary.csv

Each building gets the median of the heights that fall inside its outline shrunk by 1 m
(the shrink keeps blurry edge pixels out). Weakly detected buildings are not dropped, because a missing
building would also lose its shadow: they get a fallback height, recorded in height_src (see assign_heights).
"""
from __future__ import annotations

import warnings

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.windows import Window
from scipy.spatial import cKDTree

from src import sources
from src.common import CFG, ROOT, aoi_buffered_bounds_utm, get_logger, get_tier, paths

log = get_logger("s02")
NODATA = -99.0
STRIP_M = 1000  # rows read per request, in metres


def read_height_grid(bounds: tuple) -> tuple[np.ndarray, np.ndarray]:
    """Building height and presence on a 1 m grid covering bounds (xmin, ymin, xmax, ymax) in UTM.

    The source is on a 0.5 m grid but its real detail is about 4 m, so every second pixel is enough.
    """
    x0, y0, x1, y1 = (int(v) for v in bounds)
    width, height_px = x1 - x0, y1 - y0
    height = np.full((height_px, width), NODATA, np.float32)
    presence = np.full((height_px, width), NODATA, np.float32)
    tiles = sources.height_tiles(bounds)
    log.info("reading %d height tile(s) for a %d x %d m grid", len(tiles), width, height_px)
    for tile in tiles:
        tx0, ty0, tx1, ty1 = tile["bounds"]
        ix0, iy0, ix1, iy1 = int(max(x0, tx0)), int(max(y0, ty0)), int(min(x1, tx1)), int(min(y1, ty1))
        with rasterio.open("/vsicurl/" + tile["url"]) as src:
            res = src.transform.a
            for ys in range(iy0, iy1, STRIP_M):
                ye = min(ys + STRIP_M, iy1)
                win = Window(round((ix0 - src.transform.c) / res), round((src.transform.f - ye) / res),
                             round((ix1 - ix0) / res), round((ye - ys) / res))
                arr = src.read([2, 3], window=win, out_shape=(2, ye - ys, ix1 - ix0), resampling=Resampling.nearest)
                r0, c0 = y1 - ye, ix0 - x0
                for band, grid in ((arr[0], height), (arr[1], presence)):
                    sub = grid[r0:r0 + ye - ys, c0:c0 + ix1 - ix0]
                    ok = band != NODATA
                    sub[ok] = band[ok]
            log.info("  tile %s done", tile["uri"].split("/")[-1])
    return height, presence


def zonal_heights(b: gpd.GeoDataFrame, height: np.ndarray, presence: np.ndarray, bounds: tuple) -> pd.DataFrame:
    """Median and 75th-percentile height per building, from the pixels inside its shrunk outline."""
    x0, y0, x1, y1 = (int(v) for v in bounds)
    transform = from_origin(x0, y1, 1.0, 1.0)
    shrunk = b.geometry.buffer(CFG["heights"]["inner_buffer_m"])
    shapes = shrunk.where(~shrunk.is_empty, b.geometry)  # tiny buildings keep their full outline
    ids = rasterize(zip(shapes.values, b["bldg_id"].values.astype("int32")), out_shape=height.shape,
                    transform=transform, fill=0, dtype="int32")
    inside = ids > 0
    roof = inside & (presence >= CFG["heights"]["presence_min"]) & (height != NODATA)
    px_total = pd.Series(ids[inside]).value_counts()
    df = pd.DataFrame({"bldg_id": ids[roof], "h": height[roof]})
    g = df.groupby("bldg_id")["h"]
    weak = inside & (presence >= CFG["heights"]["low_conf_presence_min"]) & (height > 0)
    weak_max = pd.DataFrame({"bldg_id": ids[weak], "h": height[weak]}).groupby("bldg_id")["h"].max()
    # concat keeps buildings that only have weak pixels (an outer join on bldg_id)
    return pd.concat({"height_raw": g.median(), "height_p75": g.quantile(0.75), "height_n_px": g.size(),
                      "height_lowconf": weak_max, "height_px_total": px_total}, axis=1)


def assign_heights(b: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Give every building a height and record where it came from (height_src).

    1 raster          median height where the satellite model is confident (presence >= 0.5)
    2 raster_low_conf the tallest weakly detected pixel (presence >= 0.2), at least one storey
    3 single_storey   nothing detected, so one storey is assumed
    4 knn_fill        implausibly tall raster value, replaced by the median of the 10 nearest good buildings

    Levels 2 and 3 exist because the 2.5D layer is blurry for small buildings: its height rises with its
    presence value, so a weak signal means a low building, not a missing one. Filling those from tall
    neighbours would over-shade roofs.
    """
    h = CFG["heights"]
    b = b.copy()
    raw, weak = b["height_raw"], b["height_lowconf"]
    good = raw.between(h["min_valid_m"], h["max_valid_m"])
    too_high = raw > h["max_valid_m"]
    low_conf = ~good & ~too_high & weak.notna()
    nothing = ~good & ~too_high & weak.isna()
    b["height_m"] = np.nan
    b["height_src"] = ""
    b.loc[good, ["height_m", "height_src"]] = list(zip(raw[good], ["raster"] * int(good.sum())))
    b.loc[low_conf, "height_m"] = np.maximum(weak[low_conf], h["single_storey_m"])
    b.loc[low_conf, "height_src"] = "raster_low_conf"
    b.loc[nothing, "height_m"] = h["single_storey_m"]
    b.loc[nothing, "height_src"] = "single_storey"
    if too_high.any():
        xy = b[["cx", "cy"]].to_numpy()
        tree = cKDTree(xy[good.values])
        _, nn = tree.query(xy[too_high.values], k=min(h["knn_fill_k"], int(good.sum())))
        b.loc[too_high, "height_m"] = np.median(raw[good].to_numpy()[nn], axis=1)
        b.loc[too_high, "height_src"] = "knn_fill"
    b["floors_est"] = np.maximum(1, np.round(b["height_m"] / h["storey_height_m"])).astype(int)
    return b


def main() -> int:
    tier = get_tier()
    p = paths(tier)
    b = gpd.read_file(p["interim"] / "buildings_clean.gpkg")
    bounds = aoi_buffered_bounds_utm(tier)

    height, presence = read_height_grid(bounds)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        stats = zonal_heights(b, height, presence, bounds)
    b = b.merge(stats, left_on="bldg_id", right_index=True, how="left")
    b = assign_heights(b)

    a = b[b["in_aoi"]]
    sources_by_class = pd.crosstab(a["size_class"], a["height_src"]).reindex(list(CFG["buildings"]["size_classes"]))
    for col in ("raster", "raster_low_conf", "single_storey", "knn_fill"):
        if col not in sources_by_class:
            sources_by_class[col] = 0
    summary = sources_by_class[["raster", "raster_low_conf", "single_storey", "knn_fill"]].copy()
    summary["median_height_m"] = a.groupby("size_class")["height_m"].median().round(1)
    summary["p90_height_m"] = a.groupby("size_class")["height_m"].quantile(0.9).round(1)
    summary = summary.reset_index()
    summary.to_csv(p["tables"] / "T2_height_summary.csv", index=False)
    print(summary.to_string(index=False))
    share = a["height_src"].value_counts(normalize=True).mul(100).round(1)
    log.info("height source (analysed buildings, %%): %s", share.to_dict())
    log.info("analysed buildings: median height %.1f m, 90th percentile %.1f m, tallest %.1f m",
             a["height_m"].median(), a["height_m"].quantile(0.9), a["height_m"].max())

    out = p["interim"] / "buildings_height.gpkg"
    b.to_file(out, layer="buildings", driver="GPKG")
    log.info("saved %s", out.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
