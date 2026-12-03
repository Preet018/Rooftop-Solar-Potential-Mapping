"""Step 03: sun positions, the sunlight weight of each position, and PV output per kWp.

Run:    python run_pipeline.py --steps s03      (the same for every tier)
Saves:  data/interim/solar/sun_positions.csv     one row per sun position, with its weight
        data/interim/solar/solar_resource.json   yearly totals and PV output used by later steps
        outputs/tables/T4_solar_resource.csv     monthly summary

Sun positions are taken on the 21st of every month, every 30 minutes, whenever the sun is
higher than 10 degrees. Each position stands for half an hour on every day of its month, and is
weighted by the direct sunlight that a flat roof receives then:

    weight (Wh/m2 per year) = DNI x sin(sun elevation) x 0.5 h x days in month x monthly scale

DNI is NASA POWER's 10-year average for that month and time of day. NASA's direct beam on a flat
surface adds up to less than its total minus diffuse (about 17% less over a year, most in the
monsoon), while Global Solar Atlas agrees with the total minus diffuse. So each month is scaled to
NASA's total minus diffuse, and DNI only sets how the direct light is spread over the day.
The weights then add up to the yearly direct sunlight on a flat roof, so shade at noon counts far
more than shade at 7 am. Diffuse (sky) light is assumed not to be blocked by neighbours; it is
added to the total only.
"""
from __future__ import annotations

import calendar
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pvlib
import requests

from src import sources
from src.common import CFG, ROOT, TZ, get_logger, paths, save_json

log = get_logger("s03")
SOLAR = ROOT / "data" / "interim" / "solar"
DAYS = {m: calendar.monthrange(2023, m)[1] for m in range(1, 13)}  # a non-leap year
LON, LAT = CFG["aoi"]["iiitb_point"]


# ---------------------------------------------------------------- NASA POWER

def nasa_year(year: int) -> pd.DataFrame:
    """One year of hourly sunlight at IIIT-B (Wh/m2 in each hour), cached as JSON."""
    path = sources.RAW / "nasa_power" / f"hourly_{year}.json"
    if not path.exists():
        params = {"parameters": "ALLSKY_SFC_SW_DWN,ALLSKY_SFC_SW_DNI,ALLSKY_SFC_SW_DIFF,TOA_SW_DWN",
                  "community": "RE", "longitude": LON, "latitude": LAT, "start": f"{year}0101",
                  "end": f"{year}1231", "format": "JSON", "time-standard": "UTC"}
        r = requests.get(CFG["data"]["nasa_power_hourly"], params=params, timeout=300)
        r.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
    par = sources.load_json(path)["properties"]["parameter"]
    df = pd.DataFrame({"ghi": par["ALLSKY_SFC_SW_DWN"], "dni": par["ALLSKY_SFC_SW_DNI"],
                       "dif": par["ALLSKY_SFC_SW_DIFF"], "toa": par["TOA_SW_DWN"]}, dtype=float)
    df.index = pd.to_datetime(df.index, format="%Y%m%d%H").tz_localize("UTC")
    return df.replace(-999.0, np.nan)


def nasa_hourly() -> pd.DataFrame:
    y0, y1 = CFG["data"]["nasa_power_years"]
    with ThreadPoolExecutor(3) as pool:
        frames = list(pool.map(nasa_year, range(y0, y1 + 1)))
    df = pd.concat(frames)
    log.info("NASA POWER: %d hourly rows for %d-%d, %d missing values", len(df), y0, y1, int(df.isna().sum().sum()))
    return df


def hour_label_shift(df: pd.DataFrame) -> float:
    """How NASA's hour label relates to the hour it covers, found from top-of-atmosphere sunlight.

    That quantity depends only on the sun's geometry, so we compute it ourselves for three readings
    of the label (hour starts at, is centred on, or ends at the label) and keep the one that matches.
    Returns the offset in hours from the label to the middle of the hour it covers.
    """
    year = df.loc[str(CFG["data"]["nasa_power_years"][1])]
    loc = pvlib.location.Location(LAT, LON)
    errors = {}
    for shift in (0.5, 0.0, -0.5):
        mid = year.index + pd.Timedelta(hours=shift)
        z = loc.get_solarposition(mid)["zenith"].to_numpy()
        model = pvlib.irradiance.get_extra_radiation(mid).to_numpy() * np.clip(np.cos(np.radians(z)), 0, None)
        errors[shift] = float(np.nanmean(np.abs(model - year["toa"].to_numpy())))
    best = min(errors, key=errors.get)
    log.info("NASA hour label check (mean error in W/m2 for each reading): %s -> the value at hour H covers %s",
             {k: round(v, 1) for k, v in errors.items()},
             {0.5: "H to H+1", 0.0: "H-0.5 to H+0.5", -0.5: "H-1 to H"}[best])
    return best


def monthly_profiles(df: pd.DataFrame, shift: float) -> pd.DataFrame:
    """Average sunlight for each month and local time of day (W/m2), at the middle of each NASA hour."""
    mid = (df.index + pd.Timedelta(hours=shift)).tz_convert(TZ)
    g = df.assign(month=mid.month, tod=mid.hour + mid.minute / 60).groupby(["month", "tod"])
    return g[["ghi", "dni", "dif"]].mean()


def beam_scale(df: pd.DataFrame, shift: float) -> pd.Series:
    """Per month: NASA total minus diffuse, divided by NASA direct beam on a flat surface."""
    mid = df.index + pd.Timedelta(hours=shift)
    zen = pvlib.location.Location(LAT, LON).get_solarposition(mid)["zenith"].to_numpy()
    beam_flat = df["dni"].to_numpy() * np.clip(np.cos(np.radians(zen)), 0, None)
    g = pd.DataFrame({"month": mid.tz_convert(TZ).month, "beam_flat": beam_flat,
                      "direct": (df["ghi"] - df["dif"]).to_numpy()}).groupby("month").sum()
    scale = g["direct"] / g["beam_flat"]
    log.info("NASA direct beam on a flat roof is %.0f%% of its total minus diffuse over the year; monthly scale %.2f-%.2f",
             100 * g["beam_flat"].sum() / g["direct"].sum(), scale.min(), scale.max())
    return scale


def profile_at(prof: pd.DataFrame, month: int, tod: np.ndarray, col: str) -> np.ndarray:
    """Interpolate a monthly profile to any local time of day (hours)."""
    p = prof.loc[month, col]
    return np.interp(tod, p.index.to_numpy(), p.to_numpy(), left=0.0, right=0.0)


# ---------------------------------------------------------------- sun positions

def sun_positions(prof: pd.DataFrame, scale: pd.Series) -> pd.DataFrame:
    s = CFG["sun"]
    loc = pvlib.location.Location(LAT, LON, tz=TZ)
    step = s["step_minutes"]
    rows = []
    for m in range(1, 13):
        day = pd.Timestamp(year=2023, month=m, day=s["day_of_month"])
        times = pd.date_range(f"{day.date()} {s['start_time']}", f"{day.date()} {s['end_time']}", freq=f"{step}min", tz=TZ)
        sp = loc.get_solarposition(times)
        rows.append(pd.DataFrame({"time": times, "month": m, "elevation": sp["apparent_elevation"].to_numpy(),
                                  "azimuth": sp["azimuth"].to_numpy()}))
    p = pd.concat(rows, ignore_index=True)
    n_all = len(p)
    p = p[p["elevation"] > s["min_elevation_deg"]].reset_index(drop=True)
    tod = (p["time"].dt.hour + p["time"].dt.minute / 60).to_numpy()
    p["dni_wm2"] = np.concatenate([profile_at(prof, m, tod[p["month"] == m], "dni") for m in range(1, 13)])
    hours = step / 60
    p["beam_scale"] = p["month"].map(scale)
    p["weight_wh_m2"] = p["dni_wm2"] * np.sin(np.radians(p["elevation"])) * hours * p["month"].map(DAYS) * p["beam_scale"]
    p["weight_share"] = p["weight_wh_m2"] / p["weight_wh_m2"].sum()
    p["time"] = p["time"].dt.strftime("%Y-%m-%d %H:%M")
    log.info("%d sun positions above %d degrees (of %d sampled times)", len(p), s["min_elevation_deg"], n_all)
    return p


# ---------------------------------------------------------------- Global Solar Atlas

def gsa_points() -> pd.DataFrame:
    """PV output at IIIT-B and on a 3 x 3 grid over the study area, to show how much it varies."""
    path = sources.RAW / "gsa_points.json"
    if path.exists():
        return pd.DataFrame(sources.load_json(path))
    w, s, e, n = CFG["aoi"]["full"]
    pts = [("IIIT-B", LON, LAT)] + [(f"grid_{i}{j}", lon, lat) for i, lat in enumerate(np.linspace(s + 0.005, n - 0.005, 3))
                                    for j, lon in enumerate(np.linspace(w + 0.005, e - 0.005, 3))]
    out = []
    for name, lon, lat in pts:
        r = requests.get(CFG["data"]["gsa_api"], params={"loc": f"{lat:.5f},{lon:.5f}"}, timeout=60)
        r.raise_for_status()
        d = r.json()["annual"]["data"]
        out.append({"point": name, "lon": round(lon, 5), "lat": round(lat, 5), "pvout": d["PVOUT_csi"],
                    "ghi": d["GHI"], "dif": d["DIF"], "opta": d.get("OPTA")})
        time.sleep(0.5)
    save_json(out, path)
    return pd.DataFrame(out)


# ---------------------------------------------------------------- main

def main() -> int:
    SOLAR.mkdir(parents=True, exist_ok=True)
    tables = paths("full")["tables"]

    df = nasa_hourly()
    shift = hour_label_shift(df)
    prof = monthly_profiles(df, shift)
    pos = sun_positions(prof, beam_scale(df, shift))
    pos.to_csv(SOLAR / "sun_positions.csv", index=False)

    # monthly totals (kWh/m2): NASA averages per day, times days in the month
    mid = (df.index + pd.Timedelta(hours=shift)).tz_convert(TZ)
    daily = df.assign(day=mid.date, month=mid.month).groupby(["month", "day"])[["ghi", "dif"]].sum()
    per_day = daily.groupby("month").mean() / 1000
    month_days = pd.Series(DAYS)
    t = pd.DataFrame({
        "month": range(1, 13),
        "sun_positions": pos.groupby("month").size().reindex(range(1, 13), fill_value=0).to_numpy(),
        "max_elevation_deg": pos.groupby("month")["elevation"].max().round(1).to_numpy(),
        "direct_on_roof_kwh_m2": (pos.groupby("month")["weight_wh_m2"].sum() / 1000).round(1).to_numpy(),
        "nasa_direct_kwh_m2": ((per_day["ghi"] - per_day["dif"]) * month_days).round(1).to_numpy(),
        "nasa_diffuse_kwh_m2": (per_day["dif"] * month_days).round(1).to_numpy(),
        "nasa_total_kwh_m2": (per_day["ghi"] * month_days).round(1).to_numpy(),
    })
    t["direct_share_of_total"] = (t["nasa_direct_kwh_m2"] / t["nasa_total_kwh_m2"]).round(2)
    total = t.drop(columns="month").sum().round(1)
    total["max_elevation_deg"] = t["max_elevation_deg"].max()
    total["direct_share_of_total"] = round(total["nasa_direct_kwh_m2"] / total["nasa_total_kwh_m2"], 2)
    t = pd.concat([t.astype({"month": str}), pd.DataFrame([{"month": "year", **total.to_dict()}])], ignore_index=True)
    t.to_csv(tables / "T4_solar_resource.csv", index=False)
    print(t.to_string(index=False))

    gsa = gsa_points()
    iiitb = gsa[gsa["point"] == "IIIT-B"].iloc[0]
    year = t.iloc[-1]
    direct_model, direct_nasa = year["direct_on_roof_kwh_m2"], year["nasa_direct_kwh_m2"]
    diffuse, nasa_total = year["nasa_diffuse_kwh_m2"], year["nasa_total_kwh_m2"]
    res = {
        "pvout_kwh_per_kwp_yr": float(iiitb["pvout"]),
        "pvout_kwh_per_kwp_day": round(float(iiitb["pvout"]) / 365, 3),
        "pvout_grid_min": float(gsa["pvout"].min()), "pvout_grid_max": float(gsa["pvout"].max()),
        "gsa_ghi_kwh_m2_yr": float(iiitb["ghi"]), "gsa_diffuse_kwh_m2_yr": float(iiitb["dif"]),
        "gsa_optimum_tilt_deg": None if pd.isna(iiitb["opta"]) else float(iiitb["opta"]),
        "nasa_years": CFG["data"]["nasa_power_years"],
        "nasa_hour_label_shift_h": shift,
        "nasa_total_kwh_m2_yr": float(nasa_total),
        "nasa_direct_kwh_m2_yr": float(direct_nasa),
        "nasa_diffuse_kwh_m2_yr": float(diffuse),
        "direct_in_sun_positions_kwh_m2_yr": float(direct_model),
        "sun_position_coverage_of_direct": round(float(direct_model / direct_nasa), 3),
        # shade loss = blocked direct sunlight / (direct sunlight in the sun positions + diffuse)
        "loss_denominator_kwh_m2_yr": round(float(direct_model + diffuse), 1),
        "n_sun_positions": int(len(pos)),
    }
    save_json(res, SOLAR / "solar_resource.json")

    log.info("Global Solar Atlas at IIIT-B: %.0f kWh per kWp per year (%.2f per day); 10 points over the study area: %.0f-%.0f",
             res["pvout_kwh_per_kwp_yr"], res["pvout_kwh_per_kwp_day"], res["pvout_grid_min"], res["pvout_grid_max"])
    log.info("yearly sunlight on a flat roof: NASA %.0f kWh/m2, Global Solar Atlas %.0f (NASA is %+.1f%%)",
             nasa_total, res["gsa_ghi_kwh_m2_yr"], 100 * (nasa_total / res["gsa_ghi_kwh_m2_yr"] - 1))
    log.info("direct share %.0f%%; the sun positions capture %.1f%% of NASA's direct sunlight (the rest is below 10 degrees or between samples)",
             100 * year["direct_share_of_total"], 100 * res["sun_position_coverage_of_direct"])
    log.info("saved %s and %s", (SOLAR / "sun_positions.csv").relative_to(ROOT), (SOLAR / "solar_resource.json").relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
