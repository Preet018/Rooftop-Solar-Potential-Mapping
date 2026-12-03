"""Step 10: compare our estimates with the Google Solar API (accuracy assessment, RQ1).

Run:    python run_pipeline.py --steps s10      (always uses the full study area)
Reads:  data/interim/full/buildings_results.gpkg
Saves:  data/raw/solar_api/<bldg_id>.json          every answer, so no building is ever requested twice
        outputs/tables/T10_google_buildings.csv     one row per requested building
        outputs/tables/T10_google_accuracy.csv      error measures, overall and by size class
        outputs/tables/T10_campus.csv               the IIIT-B campus buildings, one by one
        outputs/figures/F10_google_comparison.png

Sample: 30 random buildings per size class (fixed seed), plus the 8 largest buildings within
250 m of the IIIT-B point (campus). Each is requested once with buildingInsights:findClosest at a
point inside its outline. Google's answer counts only if the building it found has its centre
inside our outline (a rule on position only, so it cannot favour good matches); otherwise it is recorded as
a different building, with the likely reason from the two ground areas, and a 404 as no coverage.

What is compared, on the matched buildings:
  footprint     our outline area           vs Google's ground area of the roof
  usable area   our usable roof area       vs Google's largest panel array area
  yield         our 1,602 kWh per kWp (AC) vs Google's yearly DC energy per kWp of its largest array
Our kWp uses the MNRE rule (10 m2 per kWp, spacing included) while Google packs panels edge to edge,
so capacities are not compared directly; the usable area is the like-for-like quantity.
"""
from __future__ import annotations

import os
import time

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import requests  # noqa: E402
from shapely.geometry import Point  # noqa: E402

from src.common import CFG, CRS, ROOT, WGS84, get_logger, load_json, paths, save_json  # noqa: E402

log = get_logger("s10")
CACHE = ROOT / "data" / "raw" / "solar_api"
CLASSES = list(CFG["buildings"]["size_classes"])
MAX_REQUESTS = 150      # our own cap for this project
PAUSE_S = 1.0


def sample(b: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    rng = np.random.default_rng(CFG["project"]["seed"])
    n = CFG["sampling"]["google_per_class"]
    parts = [b.loc[rng.choice(b.index[b["size_class"] == c].values, size=n, replace=False)].assign(group="random")
             for c in CLASSES]
    centre = gpd.GeoSeries([Point(*CFG["aoi"]["iiitb_point"])], crs=WGS84).to_crs(CRS).iloc[0]
    near = b[b.geometry.centroid.distance(centre) <= CFG["sampling"]["campus_radius_m"]]
    campus = near.nlargest(8, "footprint_m2").assign(group="campus")
    s = pd.concat(parts + [campus[~campus["bldg_id"].isin(pd.concat(parts)["bldg_id"])]])
    return gpd.GeoDataFrame(s, geometry="geometry", crs=CRS)


def request(bldg_id: int, lat: float, lon: float) -> dict:
    """One buildingInsights request, cached. The key is added by the session's proxy or SOLAR_API_KEY."""
    path = CACHE / f"{bldg_id}.json"
    if path.exists():
        return load_json(path)
    key = os.environ.get("SOLAR_API_KEY", "PLACEHOLDER")
    params = {"location.latitude": round(lat, 7), "location.longitude": round(lon, 7),
              "requiredQuality": "BASE", "experiments": "EXPANDED_COVERAGE"}
    for attempt in range(4):
        r = requests.get(CFG["data"]["solar_api_url"], params=params, headers={"X-Goog-Api-Key": key}, timeout=60)
        if r.status_code != 429:
            break
        time.sleep(10 * (attempt + 1))
    if r.status_code in (401, 403) or (r.status_code == 400 and "API key" in r.text):
        raise RuntimeError(f"Solar API key problem: HTTP {r.status_code}")
    out = {"http": r.status_code, "body": r.json() if r.headers.get("content-type", "").startswith("application/json") else {}}
    CACHE.mkdir(parents=True, exist_ok=True)
    save_json(out, path)
    time.sleep(PAUSE_S)
    return out


def parse(resp: dict) -> dict:
    if resp["http"] == 404:
        return {"status": "no coverage"}
    if resp["http"] != 200:
        return {"status": f"error {resp['http']}"}
    j = resp["body"]
    sp = j.get("solarPotential", {})
    whole = sp.get("wholeRoofStats", {})
    configs = sp.get("solarPanelConfigs") or []
    panels = sp.get("maxArrayPanelsCount", 0)
    w = sp.get("panelCapacityWatts", 400)
    return {"status": "found", "g_lat": j["center"]["latitude"], "g_lon": j["center"]["longitude"],
            "g_quality": j.get("imageryQuality"), "g_date": "{year}-{month:02d}-{day:02d}".format(**j.get("imageryDate", {"year": 0, "month": 0, "day": 0})),
            "g_ground_m2": whole.get("groundAreaMeters2"), "g_roof_m2": whole.get("areaMeters2"),
            "g_array_m2": sp.get("maxArrayAreaMeters2", 0.0), "g_panels": panels, "g_panel_w": w,
            "g_kwp": panels * w / 1000, "g_dc_kwh": configs[-1]["yearlyEnergyDcKwh"] if configs else 0.0,
            "g_sunshine_h": sp.get("maxSunshineHoursPerYear")}


def errors(ours: pd.Series, google: pd.Series) -> dict:
    d = ours - google
    ok = google > 0
    return {"n": int(len(d)), "mae": round(float(d.abs().mean()), 1),
            "mape_pct": round(float((d[ok].abs() / google[ok]).mean() * 100), 1),
            "median_ape_pct": round(float((d[ok].abs() / google[ok]).median() * 100), 1),
            "bias": round(float(d.mean()), 1), "bias_pct": round(float(d.sum() / google.sum() * 100), 1),
            "r": round(float(np.corrcoef(ours, google)[0, 1]), 4) if len(d) > 2 else np.nan}


def figure(m: pd.DataFrame, path):
    colours = dict(zip(CLASSES, ["#4C78A8", "#F58518", "#54A24B", "#B279A2"]))
    fig, axes = plt.subplots(1, 2, figsize=(11, 5), constrained_layout=True)
    for ax, (x, y, title) in zip(axes, (("g_ground_m2", "footprint_m2", "Footprint (m²)"),
                                        ("g_array_m2", "usable_m2", "Usable roof area (m²)"))):
        for c in CLASSES:
            s = m[m["size_class"] == c]
            ax.scatter(s[x], s[y], s=22, alpha=0.8, color=colours[c], label=c, edgecolor="white", linewidth=0.4)
        lo = max(1, float(min(m[x].min(), m[y].min())) * 0.8)
        hi = float(max(m[x].max(), m[y].max())) * 1.2
        ax.plot([lo, hi], [lo, hi], color="grey", lw=1, ls="--", label="1:1")
        ax.set_xscale("log"); ax.set_yscale("log"); ax.set_xlim(lo, hi); ax.set_ylim(lo, hi)
        e = errors(m[y], m[x])
        ax.set_title(f"{title}\nr = {e['r']:.2f}, median error {e['median_ape_pct']:.0f}%, bias {e['bias_pct']:+.0f}%", fontsize=10)
        ax.set_xlabel("Google Solar API"); ax.set_ylabel("This study")
        ax.legend(fontsize=8, frameon=False)
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main() -> int:
    p = paths("full")
    b = gpd.read_file(p["interim"] / "buildings_results.gpkg")
    s = sample(b)
    new = int((~s["bldg_id"].apply(lambda i: (CACHE / f"{i}.json").exists())).sum())
    log.info("%d buildings (%d random, %d campus); %d not yet requested", len(s), int((s["group"] == "random").sum()),
             int((s["group"] == "campus").sum()), new)
    if new > MAX_REQUESTS:
        raise RuntimeError(f"{new} new requests would pass the cap of {MAX_REQUESTS}")
    pts = s.geometry.representative_point().to_crs(WGS84)
    rows = []
    for i, (row, pt) in enumerate(zip(s.itertuples(), pts)):
        res = parse(request(int(row.bldg_id), pt.y, pt.x))
        rows.append({"bldg_id": row.bldg_id, "group": row.group, "size_class": row.size_class, **res})
        if (i + 1) % 20 == 0:
            log.info("  %d of %d done", i + 1, len(s))
    g = pd.DataFrame(rows).merge(s[["bldg_id", "footprint_m2", "usable_m2", "kwp", "kwh_yr", "height_src", "geometry"]], on="bldg_id")
    found = g["status"] == "found"
    centre = gpd.GeoSeries(gpd.points_from_xy(g.loc[found, "g_lon"], g.loc[found, "g_lat"]), crs=WGS84).to_crs(CRS)
    inside = [geom.buffer(1.0).contains(c) for geom, c in zip(g.loc[found, "geometry"], centre)]
    g.loc[found, "status"] = np.where(inside, "matched", "different building")
    # why Google answered about another building: compare its ground area with ours
    ratio = g["g_ground_m2"] / g["footprint_m2"]
    diff = g["status"] == "different building"
    g["mismatch_reason"] = ""
    g.loc[diff, "mismatch_reason"] = np.select(
        [ratio[diff] > 1.5, ratio[diff] < 1 / 1.5],
        ["Google's building is larger (attached buildings joined)", "Google's building is smaller (a nearby structure)"],
        "similar size, shifted (images not aligned)")
    g["g_kwh_per_kwp_dc"] = (g["g_dc_kwh"] / g["g_kwp"]).where(g["g_kwp"] > 0)
    out = g.drop(columns="geometry")
    out.round(2).to_csv(p["tables"] / "T10_google_buildings.csv", index=False)
    log.info("answers: %s", out["status"].value_counts().to_dict())
    reasons = out[out["status"] != "matched"].assign(reason=lambda x: x["mismatch_reason"].where(x["mismatch_reason"] != "", x["status"]))
    summary = pd.concat([out[out["status"] == "matched"].assign(reason="matched: Google's building centre inside our outline"), reasons])
    summary = summary.groupby(["reason", "size_class"]).size().unstack(fill_value=0).reindex(columns=CLASSES, fill_value=0)
    summary["all"] = summary.sum(axis=1)
    summary.reset_index().to_csv(p["tables"] / "T10_match_summary.csv", index=False)
    print(summary.to_string())

    m = out[(out["status"] == "matched")]
    rnd = m[m["group"] == "random"]
    rows = []
    for name, ours, google in (("footprint (m2)", "footprint_m2", "g_ground_m2"), ("usable area (m2)", "usable_m2", "g_array_m2")):
        rows.append({"quantity": name, "size_class": "all", **errors(rnd[ours], rnd[google])})
        for c in CLASSES:
            sc = rnd[rnd["size_class"] == c]
            if len(sc):
                rows.append({"quantity": name, "size_class": c, **errors(sc[ours], sc[google])})
    acc = pd.DataFrame(rows)
    acc.to_csv(p["tables"] / "T10_google_accuracy.csv", index=False)
    print(acc.to_string(index=False))
    pv = load_json(ROOT / "data" / "interim" / "solar" / "solar_resource.json")["pvout_kwh_per_kwp_yr"]
    yld = rnd["g_kwh_per_kwp_dc"].dropna()
    log.info("yield: Google %.0f kWh per kWp (DC, median of %d buildings) vs ours %.0f (AC): ratio %.2f",
             yld.median(), len(yld), pv, pv / yld.median())
    log.info("coverage of the random sample: %d of %d matched", len(rnd), int((out["group"] == "random").sum()))

    campus = out[out["group"] == "campus"][["bldg_id", "status", "footprint_m2", "g_ground_m2", "usable_m2", "g_array_m2",
                                            "kwp", "g_kwp", "kwh_yr", "g_dc_kwh"]]
    campus.round(1).to_csv(p["tables"] / "T10_campus.csv", index=False)
    print(campus.round(0).to_string(index=False))
    figure(rnd, p["figures"] / "F10_google_comparison.png")
    log.info("saved T10 tables and F10_google_comparison.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
