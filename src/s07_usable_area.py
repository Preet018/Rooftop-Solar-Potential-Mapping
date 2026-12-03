"""Step 07: usable roof area of every building, with each loss recorded separately (RQ2).

Run:    python run_pipeline.py --tier full --steps s07
Reads:  data/interim/<tier>/buildings_height.gpkg, dsm.tif, shade_loss.tif
        qgis/returned/*.gpkg   the team's marked copies of qgis/rooftop_objects.gpkg (any number of files)
Saves:  data/interim/<tier>/buildings_usable.csv   per building: area after every loss
        outputs/tables/T7_area_losses.csv           losses by size class
        outputs/tables/T7_object_sample.csv         object shares measured on the marked roofs
        outputs/tables/T7_marker_agreement.csv      the 10 roofs marked by two people

Losses are taken off in this order, so no area is counted twice:
  1 edge strip     0.5 m along the outline, for parapets and access
  2 shade          cells losing more than 10% of their yearly sunlight (step 05)
  3 narrow strips  pieces too narrow for a 2 m x 1 m panel, in either direction
  4 objects        water tanks, stair rooms, solar water heaters, existing panels, other structures
  5 object shade   cells the objects themselves push over the 10% limit
Losses 1-3 are measured on every roof on a 0.5 m grid. Losses 4-5 are measured on the marked sample
roofs and applied to every other roof as the share of its remaining area, averaged over its size class.

While no marked files exist, the headline results leave losses 4-5 out (objects_source = "not included"):
they are the technical potential before rooftop objects. As a what-if, typical objects (one stair room
in a corner, 1,000-litre water tanks by roof size; rules in config.yaml, objects_assumed) are placed at
random on the same 90 sample roofs, and their area and shade are measured exactly as for marked
objects, for fewer, central and more objects. These give extra columns usable_<case>_objects_m2 only,
unless objects_assumed.use_in_results is true, in which case the central case becomes the headline.
"""
from __future__ import annotations

import math
import os
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.windows import Window
from scipy import ndimage
from shapely.geometry import Polygon

from src.common import CFG, CRS, ROOT, aoi_gdf, get_logger, get_tier, load_json, paths
from src.s05_shadows import SOLAR, STEP, cast

log = get_logger("s07")
SUB = 0.5                       # metres: finer grid for the edge strip and the panel-fit test
MARGIN = 100                    # metres around the study area, so roofs crossing its edge are whole
RETURNED = Path(os.environ.get("MARKED_DIR", ROOT / "qgis" / "returned"))
OBJECT_LAYERS = {"water_tanks": "water_tank", "stair_rooms": "stair_room", "solar_water_heaters": "solar_water_heater",
                 "existing_pv": "existing_pv", "other_structures": "other_structure"}
CLASSES = list(CFG["buildings"]["size_classes"])


def panel_elements() -> list[np.ndarray]:
    """2 m x 1 m rectangles, lying and standing, in grid cells."""
    a, b = (int(round(v / SUB)) for v in CFG["usable"]["opening_kernel_m"])
    return [np.ones((b, a), bool), np.ones((a, b), bool)]


def fits_panel(mask: np.ndarray) -> np.ndarray:
    """Cells that are part of a place where a whole panel fits, lying or standing."""
    return np.logical_or.reduce([ndimage.binary_opening(mask, structure=s) for s in panel_elements()])


# ---------------------------------------------------------------- losses 1-3 on every roof

def measure(b: gpd.GeoDataFrame, p: dict, tier: str, setback: float, lim: float):
    """Edge strip, shade and narrow-strip losses for every analysed roof.

    Returns the per-building table and the 0.5 m grids used (ids, cells left after loss 3, the window).
    """
    a = b[b["in_aoi"]].copy()
    inner = a.geometry.buffer(-setback)
    a["inner_m2"] = np.where(inner.is_empty, 0.0, inner.area)

    xa0, ya0, xa1, ya1 = aoi_gdf(tier).total_bounds
    x0, y0, x1, y1 = math.floor(xa0) - MARGIN, math.floor(ya0) - MARGIN, math.ceil(xa1) + MARGIN, math.ceil(ya1) + MARGIN
    with rasterio.open(p["interim"] / "shade_loss.tif") as src:
        t = src.transform
        win = Window(int(x0 - t.c), int(t.f - y1), x1 - x0, y1 - y0)
        loss1 = src.read(1, window=win)
    up = lambda arr: np.repeat(np.repeat(arr, 2, axis=0), 2, axis=1)  # noqa: E731  1 m -> 0.5 m
    shaded = up(loss1 > lim)
    sub_t = from_origin(x0, y1, SUB, SUB)
    shapes = [(g, int(i)) for g, i in zip(inner.values, a["bldg_id"].values) if not g.is_empty]
    ids = rasterize(shapes, out_shape=shaded.shape, transform=sub_t, fill=0, dtype="int32")
    free = (ids > 0) & ~shaded
    kept = fits_panel(free)

    n = int(b["bldg_id"].max()) + 1
    n_inner = np.bincount(ids[ids > 0], minlength=n)[a["bldg_id"]]
    n_free = np.bincount(ids[free], minlength=n)[a["bldg_id"]]
    n_kept = np.bincount(ids[kept], minlength=n)[a["bldg_id"]]
    with np.errstate(invalid="ignore", divide="ignore"):
        shade_share = np.where(n_inner > 0, (n_inner - n_free) / n_inner, 0.0)
        narrow_share = np.where(n_inner > 0, (n_free - n_kept) / n_inner, 1.0)  # nothing on the grid: too small
    a["setback_m2"] = a["footprint_m2"] - a["inner_m2"]
    a["shade_m2"] = a["inner_m2"] * shade_share
    a["narrow_m2"] = a["inner_m2"] * narrow_share
    a["after_shade_m2"] = a["inner_m2"] - a["shade_m2"] - a["narrow_m2"]
    grids = {"ids": ids, "kept": kept, "loss1": loss1, "x0": x0, "y1": y1}
    return a, grids


# ---------------------------------------------------------------- losses 4-5 on the marked roofs

def load_marked() -> tuple[pd.DataFrame, gpd.GeoDataFrame]:
    """Roofs marked as done and all object outlines, from every file in qgis/returned/."""
    files = sorted(RETURNED.glob("*.gpkg"))
    roofs, objects = [], []
    for f in files:
        r = gpd.read_file(f, layer="roofs").to_crs(CRS)
        done = r["done"].astype(str).str.strip().str.lower().isin(["yes", "y", "1", "true"])
        r = r[done].assign(marker=f.stem)
        r["imagery_ok"] = ~r["imagery_ok"].astype(str).str.strip().str.lower().isin(["no", "n", "0", "false"])
        roofs.append(r)
        for layer, kind in OBJECT_LAYERS.items():
            o = gpd.read_file(f, layer=layer)
            if len(o):
                o = o.to_crs(CRS) if o.crs else o.set_crs(CRS)
                objects.append(o[["geometry"]].assign(kind=kind, marker=f.stem))
    roofs = pd.concat(roofs, ignore_index=True) if roofs else pd.DataFrame()
    objects = gpd.GeoDataFrame(pd.concat(objects, ignore_index=True), crs=CRS) if objects else gpd.GeoDataFrame(
        {"kind": [], "marker": []}, geometry=[], crs=CRS)
    if files:
        log.info("marked files: %s; roofs done: %d; object outlines: %d", [f.name for f in files], len(roofs), len(objects))
    return roofs, objects


def roof_object_losses(bld, objs: gpd.GeoDataFrame, grids: dict, dsm: np.ndarray, dsm_t, pos: pd.DataFrame,
                       denom_wh: float, lim: float) -> dict:
    """Object and object-shade cells on one roof, on the 0.5 m grid, with the objects' own shadows cast."""
    pad = 16  # m: the tallest object (2.7 m) casts at most 15 m of shadow at 10 degrees
    bx0, by0, bx1, by1 = bld.geometry.bounds
    x0, y0 = math.floor(bx0) - pad, math.floor(by0) - pad
    x1, y1 = math.ceil(bx1) + pad, math.ceil(by1) + pad
    r0, c0 = int((grids["y1"] - y1) / SUB), int((x0 - grids["x0"]) / SUB)
    h, w = int((y1 - y0) / SUB), int((x1 - x0) / SUB)
    roof = grids["kept"][r0:r0 + h, c0:c0 + w] & (grids["ids"][r0:r0 + h, c0:c0 + w] == bld["bldg_id"])
    lr0, lc0 = int((grids["y1"] - y1)), int((x0 - grids["x0"]))
    base_loss = np.repeat(np.repeat(grids["loss1"][lr0:lr0 + h // 2, lc0:lc0 + w // 2], 2, 0), 2, 1)
    n_roof = int(roof.sum())
    out = {"roof_cells": n_roof, "object_cells": 0, "object_shade_cells": 0, "object_mask": np.zeros_like(roof)}
    if n_roof == 0 or len(objs) == 0:
        return out

    t = from_origin(x0, y1, SUB, SUB)
    heights = CFG["usable"]["object_heights_m"]
    o = objs.assign(hgt=objs["kind"].map(heights).fillna(2.0)).sort_values("hgt")
    obj_h = rasterize(zip(o.geometry.values, o["hgt"].astype("float32").values), out_shape=(h, w), transform=t,
                      fill=0.0, dtype="float32", all_touched=True)
    on_roof = obj_h > 0
    after = fits_panel(roof & ~on_roof)
    out["object_cells"] = n_roof - int(after.sum())
    out["object_mask"] = on_roof

    # the objects' own shadows: compare shade with and without them, on this window only
    dr0, dc0 = int((dsm_t.f - y1)), int((x0 - dsm_t.c))
    base = np.repeat(np.repeat(dsm[dr0:dr0 + h // 2, dc0:dc0 + w // 2], 2, 0), 2, 1).astype(np.float32)
    with_obj = np.where(on_roof, base + obj_h, base).astype(np.float32)
    tol = CFG["dsm"]["shade_tolerance_m"]
    recv = after.astype(np.uint8)
    extra = np.zeros((h, w), np.float64)
    m_with, m_without = np.zeros((h, w), np.uint8), np.zeros((h, w), np.uint8)
    for s in pos.itertuples():
        m_with[:], m_without[:] = 0, 0
        # heights in cells (0.5 m), so the kernel's per-step drop is right on this finer grid
        cast(with_obj / SUB, recv, float(s.azimuth), float(s.elevation), tol / SUB, STEP, m_with)
        cast(base / SUB, recv, float(s.azimuth), float(s.elevation), tol / SUB, STEP, m_without)
        extra += s.weight_wh_m2 * ((m_with == 1) & (m_without == 0))
    pushed = after & (base_loss + extra / denom_wh > lim)
    left = fits_panel(after & ~pushed)
    out["object_shade_cells"] = int(after.sum()) - int(left.sum())
    return out


def object_shares(a, roofs, objects, grids, p, lim):
    """Measure losses 4-5 on every marked roof; return per-roof results and per-class shares."""
    with rasterio.open(p["interim"] / "dsm.tif") as src:
        dsm, dsm_t = src.read(1), src.transform
    pos = pd.read_csv(SOLAR / "sun_positions.csv")
    sol = load_json(SOLAR / "solar_resource.json")
    denom_wh = pos["weight_wh_m2"].sum() + sol["nasa_diffuse_kwh_m2_yr"] * 1000
    by_id = a.set_index("bldg_id")
    rows, masks = [], {}
    for r in roofs.itertuples():
        if r.bldg_id not in by_id.index:
            continue
        bld = by_id.loc[r.bldg_id].copy()
        bld["bldg_id"] = r.bldg_id
        mine = objects[(objects["marker"] == r.marker) & objects.intersects(bld.geometry)]
        res = roof_object_losses(bld, mine, grids, dsm, dsm_t, pos, denom_wh, lim)
        masks[(r.marker, r.roof_no)] = res.pop("object_mask")
        counts = mine["kind"].value_counts()
        rows.append({"roof_no": r.roof_no, "bldg_id": r.bldg_id, "size_class": bld["size_class"], "marker": r.marker,
                     "imagery_ok": r.imagery_ok, **res, **{f"n_{k}": int(counts.get(k, 0)) for k in OBJECT_LAYERS.values()}})
    per_roof = pd.DataFrame(rows)
    return per_roof, masks


def agreement(per_roof: pd.DataFrame, masks: dict) -> pd.DataFrame:
    """Roofs marked by two people: object share each, and overlap of their object outlines (IoU)."""
    rows = []
    for roof_no, g in per_roof[per_roof["imagery_ok"]].groupby("roof_no"):
        if g["marker"].nunique() < 2:
            continue
        x, y = g.iloc[0], g.iloc[1]
        mx, my = masks[(x.marker, roof_no)], masks[(y.marker, roof_no)]
        union = (mx | my).sum()
        rows.append({"roof_no": roof_no, "size_class": x.size_class,
                     f"object_share_{x.marker}": round(x.object_cells / max(x.roof_cells, 1), 3),
                     f"object_share_{y.marker}": round(y.object_cells / max(y.roof_cells, 1), 3),
                     "share_difference": round(abs(x.object_cells / max(x.roof_cells, 1) - y.object_cells / max(y.roof_cells, 1)), 3),
                     "outline_iou": round(float((mx & my).sum() / union), 2) if union else 1.0})
    return pd.DataFrame(rows)


def class_shares(per_roof: pd.DataFrame, seed: int = 42, n_boot: int = 1000) -> pd.DataFrame:
    """Share of the area left after shade that objects (and their shade) take, per size class.

    A roof marked by two people counts once, with their results averaged. The share is a ratio
    (all object cells / all roof cells in the class), with a 95% bootstrap interval over roofs.
    """
    ok = per_roof[per_roof["imagery_ok"]]
    roof = ok.groupby(["roof_no", "size_class"])[["roof_cells", "object_cells", "object_shade_cells"]].mean().reset_index()
    rng = np.random.default_rng(seed)
    rows = []
    for cls in CLASSES:
        g = roof[roof["size_class"] == cls]
        row = {"size_class": cls, "roofs": len(g)}
        for col in ("object_cells", "object_shade_cells"):
            name = col.replace("_cells", "_share")
            if len(g) == 0 or g["roof_cells"].sum() == 0:
                row.update({name: np.nan, f"{name}_lo": np.nan, f"{name}_hi": np.nan})
                continue
            ratio = g[col].sum() / g["roof_cells"].sum()
            idx = rng.integers(0, len(g), (n_boot, len(g)))
            boots = g[col].to_numpy()[idx].sum(1) / np.maximum(g["roof_cells"].to_numpy()[idx].sum(1), 1)
            row.update({name: round(ratio, 4), f"{name}_lo": round(float(np.percentile(boots, 2.5)), 4),
                        f"{name}_hi": round(float(np.percentile(boots, 97.5)), 4)})
        rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- assumed objects (no marked roofs)

def assumed_objects(scale: float, name: str, setback: float) -> tuple[pd.DataFrame, gpd.GeoDataFrame]:
    """Typical rooftop objects placed at random on the 90 sample roofs. An assumption, not a measurement.

    Stair rooms go in a random corner of the roof, along its sides; water tanks go at random spots
    that do not overlap other objects. Counts follow config.yaml (objects_assumed) times scale, with
    random rounding, so a scale of 0.5 gives half the objects on average. The seed is fixed.
    """
    cfg = CFG["objects_assumed"]
    rng = np.random.default_rng(CFG["project"]["seed"])
    roofs = gpd.read_file(ROOT / "qgis" / "rooftop_objects.gpkg", layer="roofs").to_crs(CRS)
    unit = lambda v: v / np.linalg.norm(v)  # noqa: E731
    rows = []
    for r in roofs.itertuples():
        inner = r.geometry.buffer(-setback)
        if inner.is_empty or inner.area < 1:
            continue
        area = r.geometry.area
        n_stair = 0.0 if area < cfg["min_footprint_m2"] else 1 + area // cfg["stair_room_per_m2"]
        n_tank = max(1.0, area / cfg["water_tank_per_m2"])
        n_stair = int(np.floor(n_stair * scale + rng.random()))
        n_tank = int(np.floor(n_tank * scale + rng.random()))
        pts = np.asarray(inner.minimum_rotated_rectangle.exterior.coords)[:4]
        placed = []
        for i in rng.permutation(4)[:min(n_stair, 4)]:          # at most one per corner
            p0 = pts[i]
            e1, e2 = unit(pts[(i + 1) % 4] - p0), unit(pts[(i - 1) % 4] - p0)
            a_, b_ = cfg["stair_room_m"] if rng.random() < 0.5 else cfg["stair_room_m"][::-1]
            room = Polygon([p0, p0 + a_ * e1, p0 + a_ * e1 + b_ * e2, p0 + b_ * e2]).intersection(inner)
            if room.area > 0.5 and not any(room.intersects(g) for _, g in placed):
                placed.append(("stair_room", room))
        e1, e2 = unit(pts[1] - pts[0]), unit(pts[3] - pts[0])
        h = cfg["water_tank_m"] / 2
        x0, y0, x1, y1 = inner.bounds
        for _ in range(n_tank):
            for _try in range(60):
                c = np.array([rng.uniform(x0, x1), rng.uniform(y0, y1)])
                tank = Polygon([c - h * e1 - h * e2, c + h * e1 - h * e2, c + h * e1 + h * e2, c - h * e1 + h * e2])
                if inner.contains(tank) and not any(tank.intersects(g) for _, g in placed):
                    placed.append(("water_tank", tank))
                    break
        rows += [{"kind": k, "marker": f"assumed_{name}", "geometry": g} for k, g in placed]
    objects = gpd.GeoDataFrame(rows, geometry="geometry", crs=CRS)
    log.info("assumed objects, %s case: %d stair rooms and %d water tanks on %d sample roofs", name,
             int((objects["kind"] == "stair_room").sum()), int((objects["kind"] == "water_tank").sum()), len(roofs))
    return roofs.assign(marker=f"assumed_{name}", imagery_ok=True), objects


# ---------------------------------------------------------------- main

def loss_table(a: pd.DataFrame) -> pd.DataFrame:
    cols = ["footprint_m2", "setback_m2", "shade_m2", "narrow_m2", "objects_m2", "object_shade_m2", "usable_m2"]
    g = a.groupby("size_class")[cols].sum(min_count=1).reindex(CLASSES)   # empty object columns stay empty
    g.loc["all"] = g.sum(min_count=1)
    t = g.round(0)
    for c in cols[1:]:
        t[c.replace("_m2", "_pct")] = (100 * g[c] / g["footprint_m2"]).round(1)
    t.insert(0, "buildings", a.groupby("size_class").size().reindex(CLASSES).tolist() + [len(a)])
    return t.reset_index().rename(columns={"index": "size_class"})


def main() -> int:
    tier = get_tier()
    p = paths(tier)
    setback, lim = CFG["usable"]["setback_m"], CFG["usable"]["irr_loss_max"]
    b = gpd.read_file(p["interim"] / "buildings_height.gpkg")
    a, grids = measure(b, p, tier, setback, lim)
    log.info("losses 1-3 measured on %d roofs", len(a))

    roofs, objects = load_marked()
    a["objects_source"] = "pending"
    a["objects_m2"] = np.nan
    a["object_shade_m2"] = np.nan
    if len(roofs):
        per_roof, masks = object_shares(a, roofs, objects, grids, p, lim)
        per_roof.to_csv(p["interim"] / "object_sample_roofs.csv", index=False)
        shares = class_shares(per_roof)
        shares.to_csv(p["tables"] / "T7_object_sample.csv", index=False)
        print(shares.to_string(index=False))
        agree = agreement(per_roof, masks)
        if len(agree):
            agree.to_csv(p["tables"] / "T7_marker_agreement.csv", index=False)
            log.info("two-person roofs: %d; mean difference in object share %.1f points; mean outline overlap (IoU) %.2f",
                     len(agree), 100 * agree["share_difference"].mean(), agree["outline_iou"].mean())
        s = shares.set_index("size_class")
        a["objects_m2"] = a["after_shade_m2"] * a["size_class"].map(s["object_share"])
        a["object_shade_m2"] = a["after_shade_m2"] * a["size_class"].map(s["object_shade_share"])
        a["objects_source"] = np.where(a["objects_m2"].notna(), "class share", "pending")
        # the marked roofs keep their own measured values
        own = per_roof[per_roof["imagery_ok"]].groupby("bldg_id")[["roof_cells", "object_cells", "object_shade_cells"]].mean()
        own = own[own["roof_cells"] > 0]
        m = a["bldg_id"].isin(own.index)
        ow = own.loc[a.loc[m, "bldg_id"]]
        a.loc[m, "objects_m2"] = a.loc[m, "after_shade_m2"].to_numpy() * (ow["object_cells"] / ow["roof_cells"]).to_numpy()
        a.loc[m, "object_shade_m2"] = a.loc[m, "after_shade_m2"].to_numpy() * (ow["object_shade_cells"] / ow["roof_cells"]).to_numpy()
        a.loc[m, "objects_source"] = "marked"
    else:
        use = CFG["objects_assumed"]["use_in_results"]
        log.warning("no marked roofs in %s: headline results %s; assumed objects are computed as a what-if",
                    RETURNED, "use the central ASSUMED objects" if use else "leave rooftop objects out")
        cases = []
        for name, scale in CFG["objects_assumed"]["scenarios"].items():
            s_roofs, s_objects = assumed_objects(scale, name, setback)
            per_roof, _ = object_shares(a, s_roofs, s_objects, grids, p, lim)
            sh = class_shares(per_roof).set_index("size_class")
            cases.append(sh.reset_index().assign(case=name, count_scale=scale))
            obj = a["after_shade_m2"] * a["size_class"].map(sh["object_share"])
            shd = a["after_shade_m2"] * a["size_class"].map(sh["object_shade_share"])
            a[f"usable_{name}_objects_m2"] = a["after_shade_m2"] - obj - shd
            if name == "central" and use:
                a["objects_m2"], a["object_shade_m2"] = obj, shd
        shares = pd.concat(cases, ignore_index=True)
        shares.to_csv(p["tables"] / "T7_object_assumed.csv", index=False)
        print(shares[["case", "size_class", "roofs", "object_share", "object_shade_share"]].to_string(index=False))
        a["objects_source"] = "assumed" if use else "not included"

    a["usable_m2"] = a["after_shade_m2"] - a["objects_m2"].fillna(0) - a["object_shade_m2"].fillna(0)
    keep = ["bldg_id", "size_class", "footprint_m2", "height_m", "height_src", "setback_m2", "shade_m2", "narrow_m2",
            "after_shade_m2", "objects_m2", "object_shade_m2", "usable_m2", "objects_source"]
    keep += [c for c in ("usable_low_objects_m2", "usable_central_objects_m2", "usable_high_objects_m2") if c in a]
    a[keep].round(2).to_csv(p["interim"] / "buildings_usable.csv", index=False)

    t = loss_table(a)
    t.to_csv(p["tables"] / "T7_area_losses.csv", index=False)
    print(t.to_string(index=False))
    tot = t.iloc[-1]
    pct = lambda v: "not included" if pd.isna(v) else f"{v:.1f}%"  # noqa: E731
    log.info("of %.2f km2 of roof: edge strip %.1f%%, shade %.1f%%, narrow strips %.1f%%, objects %s, object shade %s -> usable %.1f%%",
             tot["footprint_m2"] / 1e6, tot["setback_pct"], tot["shade_pct"], tot["narrow_pct"], pct(tot["objects_pct"]),
             pct(tot["object_shade_pct"]), tot["usable_pct"])
    if "usable_low_objects_m2" in a:
        log.info("what-if, usable share with fewer / central / more assumed objects: %s",
                 " / ".join(f"{100 * a[f'usable_{c}_objects_m2'].sum() / a['footprint_m2'].sum():.1f}%" for c in ("low", "central", "high")))
    log.info("saved %s", (p["interim"] / "buildings_usable.csv").relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
