"""Step 14: what the roofs would cost and how fast they pay back, with the PM Surya Ghar subsidy.

Run:    python run_pipeline.py --steps s14
Reads:  data/interim/full/buildings_results.gpkg, data/interim/city/results_city.parquet (if step 13 has run)
Saves:  data/interim/full/buildings_econ.csv     per building: cost, subsidy, yearly saving, payback
        outputs/tables/T14_economics.csv          totals by size class, for the study area and the city
        outputs/tables/T14_home_system.csv        a typical home system, with the cost and tariff ranges
        outputs/figures/F12_payback.png

Rules (values in config.yaml, economics and energy.subsidy_inr):
  cost      = kWp x Rs 50,000 per kWp (installed, GST included)
  subsidy   = PM Surya Ghar: Rs 30,000 per kW for the first 2 kW, Rs 18,000 for the third, at most Rs 78,000.
              The scheme is for households, and the data do not say how a building is used, so it is given
              to buildings under 500 m2 (one household each) and not to larger ones.
  saving    = kWh per year x Rs 5.90 per kWh (BESCOM domestic rate above 100 units)
  payback   = (cost - subsidy) / saving, in years (simple payback: no interest, upkeep or panel ageing)
The saving assumes every unit replaces a unit bought from BESCOM. Surplus exported to the grid earns less,
and homes under the Gruha Jyothi free-electricity limit save less, so large systems and those homes pay
back more slowly than shown.
"""
from __future__ import annotations

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.common import CFG, ROOT, get_logger, paths  # noqa: E402

log = get_logger("s14")
EC = CFG["economics"]
SUB = CFG["energy"]["subsidy_inr"]
CLASSES = list(CFG["buildings"]["size_classes"])
CITY = ROOT / "data" / "interim" / "city" / "results_city.parquet"
CRORE = 1e7


def subsidy(kwp, footprint_m2) -> np.ndarray:
    """PM Surya Ghar central subsidy in rupees, for buildings small enough to count as one household."""
    kwp = np.asarray(kwp, float)
    s = SUB["first_2kw_per_kw"] * np.minimum(kwp, 2) + SUB["third_kw"] * np.clip(kwp - 2, 0, 1)
    s = np.minimum(s, SUB["max"])
    return np.where(np.asarray(footprint_m2) < EC["subsidy_max_footprint_m2"], s, 0.0)


def economics(df: pd.DataFrame, cost: float | None = None, tariff: float | None = None) -> pd.DataFrame:
    """Cost, subsidy, yearly saving and payback for every building (0 and NaN where not viable)."""
    cost = cost or EC["cost_inr_per_kwp"]
    tariff = tariff or EC["tariff_inr_per_kwh"]
    c = df["kwp"].to_numpy() * cost
    s = np.where(df["kwp"].to_numpy() > 0, subsidy(df["kwp"], df["footprint_m2"]), 0.0)
    save = df["kwh_yr"].to_numpy() * tariff
    with np.errstate(invalid="ignore", divide="ignore"):
        pay = np.where(save > 0, (c - s) / save, np.nan)
        pay0 = np.where(save > 0, c / save, np.nan)
    return pd.DataFrame({"cost_inr": c, "subsidy_inr": s, "net_cost_inr": c - s, "saving_inr_yr": save,
                         "payback_yr": pay, "payback_no_subsidy_yr": pay0}, index=df.index)


def table(df: pd.DataFrame, area: str) -> pd.DataFrame:
    d = df[df["kwp"] > 0]
    g = d.groupby("size_class")
    t = pd.DataFrame({"buildings": g.size(), "capacity_mwp": g["kwp"].sum() / 1000, "cost_crore": g["cost_inr"].sum() / CRORE,
                      "subsidy_crore": g["subsidy_inr"].sum() / CRORE, "saving_crore_yr": g["saving_inr_yr"].sum() / CRORE,
                      "median_payback_yr": g["payback_yr"].median(),
                      "payback_under_3yr_pct": g["payback_yr"].apply(lambda s: 100 * (s < 3).mean())}).reindex(CLASSES)
    t.loc["all"] = [len(d), d["kwp"].sum() / 1000, d["cost_inr"].sum() / CRORE, d["subsidy_inr"].sum() / CRORE,
                    d["saving_inr_yr"].sum() / CRORE, d["payback_yr"].median(), 100 * (d["payback_yr"] < 3).mean()]
    t["net_payback_yr"] = (t["cost_crore"] - t["subsidy_crore"]) / t["saving_crore_yr"]
    return t.round(2).reset_index().rename(columns={"index": "size_class"}).assign(area=area)


def home_system(pvout: float, kwp: float = 3.0) -> pd.DataFrame:
    """A typical 3 kWp home system at the central values and at the ends of the cost and tariff ranges."""
    rows = []
    for label, cost, tariff in (("central", EC["cost_inr_per_kwp"], EC["tariff_inr_per_kwh"]),
                                ("cheap system, high tariff", EC["cost_range"][0], EC["tariff_range"][1]),
                                ("costly system, low tariff", EC["cost_range"][1], EC["tariff_range"][0])):
        c, s, kwh = kwp * cost, float(subsidy(kwp, 100)), kwp * pvout
        rows.append({"case": label, "kwp": kwp, "cost_inr": c, "subsidy_inr": s, "net_cost_inr": c - s, "kwh_yr": round(kwh),
                     "saving_inr_yr": round(kwh * tariff), "payback_yr": round((c - s) / (kwh * tariff), 1),
                     "payback_no_subsidy_yr": round(c / (kwh * tariff), 1),
                     f"saving_{EC['lifetime_yr']}yr_inr": round(kwh * tariff * EC["lifetime_yr"] - (c - s))})
    return pd.DataFrame(rows)


def figure(b: pd.DataFrame, pvout: float, path):
    from matplotlib.lines import Line2D
    from src import s12_figures as F

    k = np.linspace(1, 20, 400)
    c0, c1 = EC["cost_range"]
    t0, t1 = EC["tariff_range"]
    c, t = EC["cost_inr_per_kwp"], EC["tariff_inr_per_kwh"]
    pay = lambda cost, tariff, sub: (k * cost - (subsidy(k, 100) if sub else 0)) / (k * pvout * tariff)  # noqa: E731

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.4), gridspec_kw={"width_ratios": [1.25, 1]})
    fig.subplots_adjust(left=0.06, right=0.98, top=0.83, bottom=0.2, wspace=0.28)
    ax1.fill_between(k, pay(c0, t1, True), pay(c1, t0, True), color=F.BLUE, alpha=0.15, lw=0)
    ax1.plot(k, pay(c, t, True), color=F.BLUE, lw=2)
    ax1.plot(k, pay(c, t, False), color=F.ORANGE, lw=2)
    lo0, hi0 = c0 / (pvout * t1), c1 / (pvout * t0)
    ax1.annotate(f"without subsidy (range {lo0:.1f}–{hi0:.1f} years)", (11, pay(c, t, False)[0]), xytext=(0, 7),
                 textcoords="offset points", ha="center", fontsize=9.5, color=F.INK)
    i8 = np.searchsorted(k, 14)
    ax1.annotate("with PM Surya Ghar subsidy", (14, pay(c, t, True)[i8]), xytext=(0, -16), textcoords="offset points",
                 ha="center", fontsize=9.5, color=F.INK)
    ax1.axvline(3, color=F.INK2, lw=0.8, ls=(0, (3, 3)))
    ax1.text(3.15, 0.5, "subsidy stops\ngrowing at 3 kW", fontsize=8.5, color=F.INK2, va="bottom")
    ax1.set_xlim(1, 20)
    ax1.set_xticks([1, 3, 5, 10, 15, 20])
    ax1.set_ylim(0, 10.5)
    ax1.set_xlabel("System size (kWp)")
    ax1.set_ylabel("Simple payback (years)")
    ax1.set_title("a) Payback by system size", loc="left", fontsize=11)
    ax1.grid(axis="y", color="#e6e6e6", lw=0.8)
    ax1.spines[["top", "right"]].set_visible(False)
    ax1.legend(handles=[Line2D([], [], color=F.INK2, lw=2, label=f"central: ₹{c:,} per kWp, ₹{t:.2f} per kWh"),
                        plt.Rectangle((0, 0), 1, 1, color=F.BLUE, alpha=0.2,
                                      label=f"range with subsidy: ₹{c0:,}–{c1:,} per kWp, ₹{t0:.2f}–{t1:.2f} per kWh")],
               loc="upper left", fontsize=8.5, frameon=False)

    d = b[b["kwp"] > 0]
    order = [x for x in CLASSES if x in set(d["size_class"])]
    y = np.arange(len(order))[::-1]
    for yi, cls in zip(y, order):
        v = d.loc[d["size_class"] == cls, "payback_yr"]
        q1, med, q3 = v.quantile([0.25, 0.5, 0.75])
        ax2.plot([q1, q3], [yi, yi], color=F.BLUE, lw=6, solid_capstyle="round", alpha=0.35)
        ax2.plot([med], [yi], "o", color=F.BLUE, ms=8, mec="white", mew=1.5)
        ax2.annotate(f"{med:.1f} yr", (q1, yi), xytext=(-9, 0), textcoords="offset points", va="center", ha="right", fontsize=9.5, color=F.INK)
    ax2.set_yticks(y, [F.SIZE_NAMES[x] for x in order])
    ax2.set_xlim(0, 6.5)
    ax2.set_ylim(-0.5, len(order) - 0.3)
    ax2.set_xlabel("Simple payback with subsidy (years)")
    ax2.set_title("b) Buildings in the study area: median and middle half", loc="left", fontsize=11)
    ax2.grid(axis="x", color="#e6e6e6", lw=0.8)
    ax2.spines[["top", "right"]].set_visible(False)
    ax2.axvline(c / (pvout * t), color=F.ORANGE, lw=1.2, ls=(0, (4, 2)))
    ax2.text(c / (pvout * t) - 0.05, len(order) - 0.45, "without subsidy", color=F.INK, fontsize=8.5, va="bottom", ha="right")
    fig.suptitle(f"With the subsidy, a typical 3 kWp home system pays back in about "
                 f"{(3 * c - 78000) / (3 * pvout * t):.1f} years; without it, in {c / (pvout * t):.1f} years",
                 x=0.01, ha="left", fontsize=13, fontweight="bold")
    F.footer(fig, f"Simple payback: no interest, upkeep or panel ageing. Saving = yearly kWh × the BESCOM domestic rate; surplus exported to the grid earns less. "
                  f"Subsidy only for buildings under {EC['subsidy_max_footprint_m2']} m² (one household each).\n"
                  f"PV output {pvout:,.0f} kWh per kWp per year (Global Solar Atlas). Very large buildings get no subsidy, so their payback is about {c / (pvout * t):.1f} years.")
    fig.savefig(path, dpi=F.DPI)
    plt.close(fig)


def main() -> int:
    pf = paths("full")
    b = gpd.read_file(pf["interim"] / "buildings_results.gpkg", ignore_geometry=True)
    pvout = float((b.loc[b["kwp"] > 0, "kwh_yr"] / b.loc[b["kwp"] > 0, "kwp"]).median())
    b = b.join(economics(b))
    cols = ["bldg_id", "cost_inr", "subsidy_inr", "net_cost_inr", "saving_inr_yr", "payback_yr", "payback_no_subsidy_yr"]
    b[cols].round(1).to_csv(pf["interim"] / "buildings_econ.csv", index=False)

    tables = [table(b, "study area")]
    if CITY.exists():
        c = pd.read_parquet(CITY)
        c = c.join(economics(c))
        tables.append(table(c, "whole city (243 wards)"))
    t = pd.concat(tables, ignore_index=True)
    t.to_csv(pf["tables"] / "T14_economics.csv", index=False)
    print(t.to_string(index=False))

    h = home_system(pvout)
    h.to_csv(pf["tables"] / "T14_home_system.csv", index=False)
    print(h.to_string(index=False))

    figure(b, pvout, pf["figures"] / "F12_payback.png")
    a = t[(t["size_class"] == "all")].set_index("area")
    for area, r in a.iterrows():
        log.info("%s: Rs %.0f crore to cover every viable roof, Rs %.0f crore subsidy, Rs %.0f crore saved per year; median payback %.1f years",
                 area, r["cost_crore"], r["subsidy_crore"], r["saving_crore_yr"], r["median_payback_yr"])

    from src import s12_figures
    s12_figures.package(gpd.read_file(pf["interim"] / "buildings_results.gpkg"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
