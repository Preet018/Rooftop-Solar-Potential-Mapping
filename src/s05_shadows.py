"""Step 05: cast shadows for every sun position and add up the yearly shade loss of each roof cell.

Run:    python run_pipeline.py --tier full --steps s05
Reads:  data/interim/<tier>/dsm.tif, roof_id.tif, buildings_height.gpkg; data/interim/solar/*
Saves:  data/interim/<tier>/shade_loss.tif        share of yearly sunlight each roof cell loses to shade
        data/interim/<tier>/buildings_shade.csv   per building: roof cells, mean loss, shade-free cells
        outputs/tables/T5_shade_summary.csv       by size class
        outputs/figures/F5_shadow_check.png       shadows on three known blocks

How a shadow is found. For one sun position, the grid is crossed by parallel lines running away
from the sun, 0.5 m apart, sampled every 0.5 m. Walking along a line we carry the highest
"shadow ceiling" seen so far: the height of everything behind us, lowered by tan(elevation) for
every metre walked. A roof cell is shaded when that ceiling is more than 0.3 m above the roof.
This is the same as looking from every roof cell towards the sun for anything taller, so a
neighbour shades a roof only by the height it rises above that roof, but it takes one pass per
sun position instead of one ray per cell.

Yearly loss of a cell = sum of the weights of the sun positions in which it is shaded, divided by
the yearly sunlight on a flat roof (direct + diffuse). Diffuse light is treated as never blocked.
"""
from __future__ import annotations

import math

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import rasterio  # noqa: E402
from numba import njit, prange  # noqa: E402
from scipy.spatial import cKDTree  # noqa: E402
from shapely.geometry import Point  # noqa: E402

from src.common import CFG, CRS, ROOT, WGS84, Timer, get_logger, get_tier, load_json, paths  # noqa: E402
from src.s04_dsm import write  # noqa: E402

log = get_logger("s05")
SOLAR = ROOT / "data" / "interim" / "solar"
STEP = 0.5  # metres between lines and between samples along a line
NODATA = -1.0


# ---------------------------------------------------------------- the shadow kernel

@njit(parallel=True, cache=True)
def cast(dsm, recv, azimuth_deg, elevation_deg, tol, step, mask):
    """Set mask = 1 on every receiver cell that is in shadow for one sun position.

    dsm: heights (rows go south, columns go east), 1 m cells. recv: 1 where a cell should be tested.
    azimuth: degrees clockwise from north, as from pvlib. mask must be all 0 on entry.
    """
    n_rows, n_cols = dsm.shape
    a = math.radians(azimuth_deg)
    ur, uc = math.cos(a), -math.sin(a)  # direction shadows travel, in (row, col) per metre
    vr, vc = -uc, ur                    # across the shadows
    drop = math.tan(math.radians(elevation_deg)) * step
    cr, cc = n_rows / 2.0, n_cols / 2.0
    reach = 0.5 * math.sqrt(n_rows * n_rows + n_cols * n_cols) + 1.0
    n_lines = int(2.0 * reach / step) + 1
    for k in prange(n_lines):
        q = -reach + k * step
        r0, c0 = cr + q * vr, cc + q * vc
        t_lo, t_hi = -reach, reach
        if abs(ur) > 1e-9:                      # keep only the part of the line inside the grid
            t1, t2 = (0.0 - r0) / ur, (n_rows - r0) / ur
            t_lo, t_hi = max(t_lo, min(t1, t2)), min(t_hi, max(t1, t2))
        elif r0 < 0.0 or r0 >= n_rows:
            continue
        if abs(uc) > 1e-9:
            t1, t2 = (0.0 - c0) / uc, (n_cols - c0) / uc
            t_lo, t_hi = max(t_lo, min(t1, t2)), min(t_hi, max(t1, t2))
        elif c0 < 0.0 or c0 >= n_cols:
            continue
        ceiling = -1e30
        t = t_lo
        while t < t_hi:
            r = int(math.floor(r0 + t * ur))
            c = int(math.floor(c0 + t * uc))
            ceiling -= drop
            if 0 <= r < n_rows and 0 <= c < n_cols:
                h = dsm[r, c]
                if recv[r, c] and ceiling > h + tol:
                    mask[r, c] = 1
                if h > ceiling:
                    ceiling = h
            t += step


@njit(parallel=True, cache=True)
def add_and_reset(mask_flat, idx, weight, loss):
    """loss[i] += weight where receiver idx[i] is shaded; clear the mask for the next position."""
    for i in prange(idx.size):
        j = idx[i]
        if mask_flat[j]:
            loss[i] += weight
            mask_flat[j] = 0


def shadow_mask(dsm: np.ndarray, azimuth: float, elevation: float, recv: np.ndarray | None = None) -> np.ndarray:
    """Shaded cells (bool) for one sun position; every cell is tested unless recv is given."""
    recv = np.ones(dsm.shape, np.uint8) if recv is None else recv.astype(np.uint8)
    mask = np.zeros(dsm.shape, np.uint8)
    cast(dsm.astype(np.float32), recv, float(azimuth), float(elevation), CFG["dsm"]["shade_tolerance_m"], STEP, mask)
    return mask.astype(bool)


# ---------------------------------------------------------------- geometry check

def geometry_check() -> dict:
    """A 10 m block under a 45 degree sun must cast a 10 m shadow, whatever the sun's direction.

    Also: on a 4 m roof next to it the shadow is 6 m long, and a flat roof never shades itself.
    """
    n, b0, b1 = 120, 50, 70                       # a 20 m x 20 m block in a 120 m square
    dsm = np.zeros((n, n), np.float32)
    dsm[b0:b1, b0:b1] = 10.0
    res = {}
    for name, az, cells in (("sun in the south", 180, lambda m: m[:b0, 60][::-1]),   # shadow goes north
                            ("sun in the east", 90, lambda m: m[60, :b0][::-1]),      # shadow goes west
                            ("sun in the north-west", 315, None)):
        m = shadow_mask(dsm, az, 45.0)
        if cells is not None:
            line = cells(m)
            res[name] = int(np.argmin(line)) if not line.all() else len(line)
        else:                                      # measure along the diagonal from the block's south-east corner
            diag = np.array([m[b1 + i, b1 + i] for i in range(n - b1)])
            res[name] = round(float(np.argmin(diag)) * math.sqrt(2), 1)
    roof = dsm.copy()
    roof[b0:b1, b0 - 30:b0] = 4.0                  # a 4 m roof touching the block on its west side
    m = shadow_mask(roof, 90, 45.0)
    res["on a 4 m roof"] = int(np.argmin(m[60, b0 - 30:b0][::-1]))
    flat = np.zeros((n, n), np.float32)
    flat[30:90, 30:90] = 12.0
    res["flat roof shading itself (cells)"] = int(shadow_mask(flat, 200, 30.0)[30:90, 30:90].sum())
    ok = (all(abs(res[k] - 10) <= 1.5 for k in ("sun in the south", "sun in the east", "sun in the north-west"))
          and abs(res["on a 4 m roof"] - 6) <= 1 and res["flat roof shading itself (cells)"] == 0)
    return {"ok": ok, **res}


# ---------------------------------------------------------------- figure

def known_blocks(b: gpd.GeoDataFrame) -> list[tuple[str, pd.Series]]:
    """Three blocks to look at: the tallest IIIT-B building, the tallest building, a dense low area."""
    a = b[b["in_aoi"]]
    centre = gpd.GeoSeries([Point(*CFG["aoi"]["iiitb_point"])], crs=WGS84).to_crs(CRS).iloc[0]
    campus = a[a.geometry.centroid.distance(centre) <= 150]
    t1 = campus.loc[campus["height_m"].idxmax()]
    t2 = a.loc[a["height_m"].idxmax()]
    small = a[a["size_class"] == "S"]
    xy = small[["cx", "cy"]].to_numpy()
    counts = np.array([len(v) for v in cKDTree(xy).query_ball_point(xy, 40)])
    t3 = small.iloc[int(np.argmax(counts))]
    return [("Tallest IIIT-B building", t1), ("Tallest building in the area", t2), ("Densest cluster of small houses", t3)]


def check_figure(dsm, loss_grid, transform, b, pos, path):
    """Left: shade at one moment, with an arrow of the expected shadow length. Right: yearly loss."""
    blocks = known_blocks(b)
    snap = pos[pos["time"] == "2023-12-21 10:00"].iloc[0]
    half, margin = 80, 400
    away = math.radians(snap["azimuth"] + 180)          # direction shadows point
    ux, uy = math.sin(away), -math.cos(away)            # in (column, row) of the picture
    fig, axes = plt.subplots(len(blocks), 2, figsize=(10, 15), constrained_layout=True)
    for row, (title, bld) in zip(axes, blocks):
        c = int((bld["cx"] - transform.c) / transform.a)
        r = int((transform.f - bld["cy"]) / -transform.e)
        r0, c0 = max(r - half, 0), max(c - half, 0)
        sub = dsm[r0:r + half, c0:c + half]
        R0, C0 = max(r0 - margin, 0), max(c0 - margin, 0)   # wider window so outside casters count
        wide = shadow_mask(dsm[R0:r + half + margin, C0:c + half + margin], snap["azimuth"], snap["elevation"])
        shade = wide[r0 - R0:r0 - R0 + sub.shape[0], c0 - C0:c0 - C0 + sub.shape[1]]
        ext = (0, sub.shape[1], sub.shape[0], 0)
        row[0].imshow(sub, cmap="Greys", vmin=0, vmax=max(float(sub.max()), 1), extent=ext)
        row[0].imshow(np.ma.masked_where(~shade, shade), cmap="autumn", alpha=0.45, extent=ext)
        # arrow from the outline corner furthest along the shadow direction
        xs, ys = np.asarray(bld.geometry.exterior.coords).T
        px, py = (xs - transform.c) / transform.a - c0, (transform.f - ys) / -transform.e - r0
        k = int(np.argmax(px * ux + py * uy))
        length = bld["height_m"] / math.tan(math.radians(snap["elevation"]))
        row[0].plot([px[k], px[k] + length * ux], [py[k], py[k] + length * uy], color="blue", lw=2)
        row[0].plot([px[k] + length * ux], [py[k] + length * uy], marker="o", color="blue", ms=5)
        row[0].set_xlim(0, sub.shape[1])           # the line is clipped to the picture
        row[0].set_ylim(sub.shape[0], 0)
        row[0].set_title(f"{title}: {bld['height_m']:.0f} m tall\nshade on 21 Dec 10:00 (orange); blue line = expected {length:.0f} m shadow",
                         fontsize=9)
        im = row[1].imshow(np.ma.masked_less(loss_grid[r0:r + half, c0:c + half], 0) * 100, cmap="magma_r",
                           vmin=0, vmax=50, extent=ext)
        row[1].contour(np.arange(sub.shape[1]) + 0.5, np.arange(sub.shape[0]) + 0.5, (sub > 0).astype(float),
                       levels=[0.5], colors="grey", linewidths=0.4)
        row[1].set_title("yearly sunlight lost to shade on analysed roofs (%)", fontsize=9)
        fig.colorbar(im, ax=row[1], shrink=0.8)
        for ax in row:
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_xlabel(f"{2 * half} m across; north is up", fontsize=8)
    fig.savefig(path, dpi=110)
    plt.close(fig)


def yearly_loss(dsm: np.ndarray, recv: np.ndarray, pos: pd.DataFrame, diffuse_kwh_m2: float, progress: bool = False):
    """Share of yearly sunlight each receiver cell loses to shade.

    Returns the grid (NODATA where no receiver), the flat indices of the receivers and their
    blocked direct sunlight in Wh/m2 per year.
    """
    idx = np.flatnonzero(recv.ravel()).astype(np.int64)
    mask = np.zeros(dsm.shape, np.uint8)
    loss = np.zeros(idx.size, np.float64)
    recv8 = recv.astype(np.uint8)
    dsm = dsm.astype(np.float32)
    tol = CFG["dsm"]["shade_tolerance_m"]
    for i, s in enumerate(pos.itertuples()):
        cast(dsm, recv8, float(s.azimuth), float(s.elevation), tol, STEP, mask)
        add_and_reset(mask.ravel(), idx, float(s.weight_wh_m2), loss)
        if progress and (i + 1) % 50 == 0:
            log.info("  %d of %d positions", i + 1, len(pos))
    denom_wh = pos["weight_wh_m2"].sum() + diffuse_kwh_m2 * 1000
    grid = np.full(dsm.shape, NODATA, np.float32)
    grid.ravel()[idx] = (loss / denom_wh).astype(np.float32)
    return grid, idx, loss


# ---------------------------------------------------------------- main

def main() -> int:
    tier = get_tier()
    p = paths(tier)
    chk = geometry_check()
    log.info("shadow geometry check %s: %s", "PASSED" if chk["ok"] else "FAILED",
             {k: v for k, v in chk.items() if k != "ok"})
    if not chk["ok"]:
        return 1

    with rasterio.open(p["interim"] / "dsm.tif") as src:
        dsm, transform, profile = src.read(1), src.transform, src.profile
    with rasterio.open(p["interim"] / "roof_id.tif") as src:
        ids = src.read(1)
    b = gpd.read_file(p["interim"] / "buildings_height.gpkg")
    pos = pd.read_csv(SOLAR / "sun_positions.csv")
    sol = load_json(SOLAR / "solar_resource.json")

    analysed = np.zeros(int(ids.max()) + 1, bool)
    analysed[b.loc[b["in_aoi"], "bldg_id"].to_numpy()] = True
    recv = analysed[ids] & (ids > 0)
    log.info("%d roof cells to test, %d sun positions", int(recv.sum()), len(pos))
    with Timer(log, "casting shadows"):
        grid, idx, loss = yearly_loss(dsm, recv, pos, sol["nasa_diffuse_kwh_m2_yr"], progress=True)
    frac = grid.ravel()[idx]
    direct_frac = loss / pos["weight_wh_m2"].sum()
    write(p["interim"] / "shade_loss.tif", grid, transform, nodata=NODATA)

    lim = CFG["usable"]["irr_loss_max"]
    roof_ids = ids.ravel()[idx]
    per = pd.DataFrame({"bldg_id": roof_ids, "loss": frac, "direct": direct_frac, "free": frac <= lim}).groupby("bldg_id")
    shade = pd.DataFrame({"roof_px": per.size(), "shade_loss_mean": per["loss"].mean(), "direct_loss_mean": per["direct"].mean(),
                          "shade_free_px": per["free"].sum()})
    shade["shade_free_share"] = shade["shade_free_px"] / shade["roof_px"]
    shade = shade.round(4).reset_index()
    shade.to_csv(p["interim"] / "buildings_shade.csv", index=False)

    a = b[b["in_aoi"]].merge(shade, on="bldg_id", how="left")
    g = a.groupby("size_class")
    t = pd.DataFrame({"buildings": g.size(), "roof_m2": g["roof_px"].sum(), "shade_free_m2": g["shade_free_px"].sum(),
                      "mean_loss_pct": (g.apply(lambda x: np.average(x["shade_loss_mean"], weights=x["roof_px"]), include_groups=False) * 100).round(1),
                      "roofs_fully_shade_free": g.apply(lambda x: int((x["shade_free_share"] >= 0.999).sum()), include_groups=False)})
    t = t.reindex(list(CFG["buildings"]["size_classes"]))
    tot = t.sum()
    tot["mean_loss_pct"] = round(float(np.average(a["shade_loss_mean"], weights=a["roof_px"])) * 100, 1)
    t.loc["all"] = tot
    t["shaded_out_pct"] = (100 * (1 - t["shade_free_m2"] / t["roof_m2"])).round(1)
    t = t.reset_index().rename(columns={"index": "size_class"})
    t.to_csv(p["tables"] / "T5_shade_summary.csv", index=False)
    print(t.to_string(index=False))
    log.info("roof area losing more than %.0f%% of its sunlight: %.1f%%; mean loss %.1f%% of yearly sunlight (%.1f%% of direct sunlight)",
             lim * 100, t.iloc[-1]["shaded_out_pct"], 100 * float(np.average(frac)), 100 * float(np.average(direct_frac)))

    check_figure(dsm, grid, transform, b, pos, p["figures"] / "F5_shadow_check.png")
    log.info("saved %s, %s and %s", (p["interim"] / "shade_loss.tif").relative_to(ROOT),
             (p["interim"] / "buildings_shade.csv").relative_to(ROOT), (p["figures"] / "F5_shadow_check.png").relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
