"""Step 04: build the 1 m height model of all buildings.

Run:    python run_pipeline.py --tier full --steps s04
Reads:  data/interim/<tier>/buildings_height.gpkg
Saves:  data/interim/<tier>/dsm.tif       roof height above ground in metres; ground is 0
        data/interim/<tier>/roof_id.tif   bldg_id of the roof covering each cell; 0 where there is no building

The grid covers the study area plus the 300 m shadow buffer. A cell belongs to a building when its
centre lies inside the outline. Where two outlines overlap, the taller building wins.
The ground is taken as flat: the area has gentle slopes, and only height differences between
nearby buildings matter for shadows. Trees are not in the model (no open tree-height data).
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_origin

from src.common import CFG, CRS, ROOT, aoi_buffered_bounds_utm, get_logger, get_tier, paths

log = get_logger("s04")
RES = CFG["dsm"]["resolution_m"]


def grid(tier: str):
    """Shape and transform of the 1 m grid for a tier."""
    x0, y0, x1, y1 = aoi_buffered_bounds_utm(tier)
    return (int((y1 - y0) / RES), int((x1 - x0) / RES)), from_origin(x0, y1, RES, RES)


def burn(b: gpd.GeoDataFrame, shape, transform):
    """Height and building-id grids. Shapes are burnt from lowest to tallest, so the tallest wins."""
    b = b.sort_values("height_m")
    dsm = rasterize(zip(b.geometry.values, b["height_m"].astype("float32").values), out_shape=shape,
                    transform=transform, fill=0.0, dtype="float32")
    ids = rasterize(zip(b.geometry.values, b["bldg_id"].astype("int32").values), out_shape=shape,
                    transform=transform, fill=0, dtype="int32")
    return dsm, ids


def write(path, arr, transform, nodata=None):
    profile = {"driver": "GTiff", "height": arr.shape[0], "width": arr.shape[1], "count": 1, "dtype": arr.dtype.name,
               "crs": CRS, "transform": transform, "compress": "deflate", "tiled": True, "blockxsize": 512,
               "blockysize": 512, "nodata": nodata, "BIGTIFF": "IF_SAFER"}
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(arr, 1)


def main() -> int:
    tier = get_tier()
    p = paths(tier)
    b = gpd.read_file(p["interim"] / "buildings_height.gpkg")
    shape, transform = grid(tier)
    log.info("grid %d x %d cells of %.0f m (%.1f million)", shape[1], shape[0], RES, shape[0] * shape[1] / 1e6)

    dsm, ids = burn(b, shape, transform)

    # checks: every building should own about as many cells as its area in m2
    px = np.bincount(ids.ravel(), minlength=int(b["bldg_id"].max()) + 1)
    b["roof_px"] = px[b["bldg_id"].to_numpy()]
    a = b[b["in_aoi"]]
    ratio = a["roof_px"].sum() / a["footprint_m2"].sum()
    none = int((a["roof_px"] == 0).sum())
    hidden = int(((a["roof_px"] > 0) & (a["roof_px"] < 0.5 * a["footprint_m2"])).sum())
    log.info("analysed buildings: %d roof cells for %.0f m2 of outline (ratio %.3f)", a["roof_px"].sum(), a["footprint_m2"].sum(), ratio)
    log.info("buildings with no cell: %d; with less than half their area (mostly covered by a taller overlapping outline): %d",
             none, hidden)
    log.info("cells with a building: %.1f%%; tallest cell %.1f m", 100 * (ids > 0).mean(), dsm.max())

    write(p["interim"] / "dsm.tif", dsm, transform)
    write(p["interim"] / "roof_id.tif", ids, transform, nodata=0)
    log.info("saved %s and %s", (p["interim"] / "dsm.tif").relative_to(ROOT), (p["interim"] / "roof_id.tif").relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
