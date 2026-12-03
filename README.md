# Rooftop Solar Potential Mapping of Bengaluru

Course project for DAS 703 Geographic Information Systems, IIIT Bangalore.

For every building around IIIT-B and Electronic City, this project estimates the usable roof area, the number of 540 W solar panels and the yearly electricity, using only open data. It then looks for areas with the highest potential and checks the results against the Google Solar API and against campus roofs.

The project is built in phases. This file grows as each phase is finished.

## Quick start

```bash
pip install -r requirements.txt
python -m src.s00_check_sources            # tests every data source
python run_pipeline.py --list              # shows the steps and which are written
python run_pipeline.py --tier tierA --steps s01   # run one step on the 3 km x 3 km test area
python run_pipeline.py --tier full --steps s01 s02   # buildings and heights for the whole area
python run_pipeline.py --tier full --steps s03 s04 s05 s07 s08   # sunlight, shadows, usable area, energy
python -m pytest -q tests                  # geometry and rule checks
```

`--tier tierA` is the 3 km × 3 km test area around IIIT-B; `--tier full` is the whole 6 km × 6 km study area.

## Study area

- Full area: 77.635–77.690 E, 12.835–12.890 N (36 km²), plus a 300 m buffer so that buildings just outside still cast shadows in.
- All calculations are in metres, in UTM zone 43N (EPSG:32643).
- IIIT-B and Electronic City are outside the BBMP ward limits, so the hotspot analysis uses a grid of equal-size hexagons; the five overlapping wards get a separate summary.

## Data

| Data | Source | Used for |
| --- | --- | --- |
| Building outlines | [Google Open Buildings v3](https://sites.research.google/gr/open-buildings/) | Outlines, confidence, area |
| Building heights | Google Open Buildings 2.5D Temporal (2023 layer) | Shadows |
| PV output per kWp | [Global Solar Atlas](https://globalsolaratlas.info/) | Yearly energy |
| Hourly sunlight | [NASA POWER](https://power.larc.nasa.gov/) | Weighting shadows by time of day |
| Ward boundaries | BBMP 243 wards (2023), DataMeet copy | Ward summary |
| Validation | Google Solar API; campus roofs | Accuracy |

Downloads go to `data/`, which is not tracked by git.

## Progress

| Phase | Steps | Status |
| --- | --- | --- |
| 0 Setup | `s00` source check | done, all 8 sources reachable |
| 1 Buildings and heights | `s01` outlines, `s02` heights, `s06` sample roofs | done |
| 2 Sun and shadows | `s03` sunlight, `s04` height model, `s05` shadows | done |
| 3 Usable area and energy | `s07` usable area, `s08` kWp, panels, kWh | done; rooftop objects are assumed, not measured (see below) |

**Buildings (`s01`).** 69,327 outlines lie in the study area plus the 300 m buffer. Keeping confidence of at least 0.762 leaves 41,682, and dropping footprints under 20 m² leaves 40,247. Of these, 33,927 are inside the study area and get results; 6,320 sit in the buffer and only cast shadows. The count after every filter is in `outputs/tables/T3_cleaning_counts.csv`.

**Heights (`s02`).** The satellite height layer is blurry for small buildings, so a weak signal means a low building, not a missing one. Every building gets a height and a `height_src` flag:

| `height_src` | Meaning | Share of analysed buildings |
| --- | --- | --- |
| `raster` | median height where the layer is confident | 79.2% |
| `raster_low_conf` | tallest weakly detected pixel, at least 3 m | 12.5% |
| `single_storey` | nothing detected, so 3 m is assumed | 8.3% |
| `knn_fill` | implausible value above 100 m, replaced by the median of the 10 nearest buildings | 0% |

Heights of buildings flagged `raster_low_conf` or `single_storey` are less certain. The results table is `outputs/tables/T2_height_summary.csv`.

**Sample roofs (`s06`).** `qgis/rooftop_objects.gpkg` holds 90 randomly drawn roofs (stratified by size) and the layers for marking water tanks, stair rooms and similar objects. The marking guide is `docs/QGIS_DIGITISING_GUIDE.md`.

**Sunlight (`s03`).** 255 sun positions (the 21st of every month, every 30 minutes, sun above 10°). Each is weighted by the direct sunlight a flat roof gets then, from NASA POWER hourly data for 2015–2024. NASA's direct beam adds up to 17% less than its total minus diffuse, while Global Solar Atlas agrees with the latter, so each month's weights are scaled to NASA's total minus diffuse. A flat roof gets 1,950 kWh/m² a year (Global Solar Atlas: 1,961), 54% of it as direct sunlight. PV output from Global Solar Atlas is 1,602 kWh per kWp per year at IIIT-B (4.39 per day) and varies by less than 0.4% across the area. Monthly figures: `outputs/tables/T4_solar_resource.csv`.

**Height model (`s04`).** A 1 m grid of roof heights over the study area plus buffer (6.6 km × 6.8 km). Ground is flat at 0, and trees are not included because there is no open tree-height data.

**Shadows (`s05`).** For every sun position, every analysed roof cell is checked for anything taller between it and the sun, so a neighbour shades a roof only by the height it rises above that roof. A cell's yearly loss is the weighted share of sunlight it misses; diffuse light is treated as never blocked. The geometry check passes: a 10 m block under a 45° sun casts a 10 m shadow from any direction (`tests/test_shadows.py`, `python -m pytest -q tests`). Results for the study area:

| | Value |
| --- | --- |
| Roof area losing more than 10% of its sunlight | 3.2% (small houses 5.5%, roofs over 500 m² 1.3%) |
| Mean loss over all roof area | 1.0% of yearly sunlight |
| Roofs with no cell over the 10% limit | 24,617 of 33,927 (73%) |

`outputs/figures/F5_shadow_check.png` shows the shadows on three known blocks. Full table: `outputs/tables/T5_shade_summary.csv`.

**Usable area (`s07`).** Losses are taken off in a fixed order, so no area is counted twice, and each is recorded on its own (`outputs/tables/T7_area_losses.csv`):

1. a 0.5 m edge strip along the outline;
2. cells losing more than 10% of their yearly sunlight to shade;
3. pieces too narrow for a 2 m × 1 m panel in either direction;
4. rooftop objects (water tanks, stair rooms, solar water heaters, existing panels, other structures);
5. cells that the objects' own shadows push over the 10% limit.

Losses 1–3 are measured on every roof on a 0.5 m grid.

**Rooftop objects are assumed, not measured.** The team did not mark the sample roofs, so losses 4–5 come from an assumption. Typical objects are placed at random, with a fixed seed, on the 90 sample roofs. Each roof of 40 m² or more gets one stair room (2.5 m × 4 m) in a corner, plus one more per 500 m², up to four. Every roof gets a 1,000-litre water tank (1.2 m × 1.2 m) per 80 m², at least one. These rules are in `config.yaml` under `objects_assumed`. The area these objects cover and the shade they cast (stair room 2.7 m, tank 2.0 m tall) are then measured with the same code as for marked objects. The resulting shares are applied to every roof by size class. Because the counts are a guess, the step is run with half (fewer objects), the same (central) and 1.5 times (more objects) as many objects. The central case is used for the results, and the other two give the range (`outputs/tables/T7_object_assumed.csv`). Every result carries `objects_source = assumed`. If marked GeoPackages are put in `qgis/returned/`, re-running `s07` and `s08` replaces the assumption with measured shares, and the 10 roofs marked by two people give the agreement between markers.

| Share of roof area | S | M | L | XL | All |
| --- | --- | --- | --- | --- | --- |
| Edge strip | 29.4% | 19.9% | 13.5% | 6.6% | 14.0% |
| Shade | 3.4% | 3.2% | 2.5% | 1.1% | 2.3% |
| Too narrow for a panel | 0.5% | 0.2% | 0.1% | 0.0% | 0.1% |
| Objects (assumed) | 26.1% | 16.4% | 7.5% | 5.9% | 10.6% |
| Shade from objects (assumed) | 19.5% | 14.9% | 10.0% | 9.5% | 11.8% |
| **Usable** | 21.1% | 45.4% | 66.4% | 76.9% | **61.1%** |

With fewer or more assumed objects the usable share is 70.8% or 49.5%.

**Energy (`s08`).** kWp = usable m² / 10 (MNRE rule); roofs with less than 10 m² usable are not viable. Panels = floor(kWp × 1000 / 540). kWh per year = kWp × 1,602. No extra shading factor is applied, because shaded area is already removed.

| | Central case | Range (more to fewer objects) |
| --- | --- | --- |
| Viable buildings | 29,186 of 33,927 | |
| Capacity | 348 MWp | 279–405 MWp |
| Panels | 629,609 | 504,366–733,499 |
| Electricity | 557 GWh per year | 447–648 GWh per year |
| Median system on a viable roof | 5.1 kWp | |

Before rooftop objects the area could hold 480 MWp (768 GWh per year). Small houses lose most: with an assumed stair room and tank on a 20–60 m² roof, only 3,281 of 7,861 still fit 1 kWp of flat-mounted panels. Raised mounting frames over tanks, which are common in India, would add to this. Per-building results: `outputs/tables/buildings_results.csv`; totals by size class: `outputs/tables/T8_energy_summary.csv`; the three object cases: `outputs/tables/T8_energy_object_cases.csv`. The CO₂ column uses 0.716 t/MWh from the CEA baseline database; check the latest version before quoting it.

## Settings

Every assumption (confidence limit, edge strip, shade cut-off, area per kW, panel size and so on) is in `config.yaml`. Change values there, not in the code.

## Google Solar API key

The comparison with the Google Solar API needs a key. Set it as the `SOLAR_API_KEY` environment variable. Never put a key in the code or commit it; `.env` files are ignored by git.

## Folders

```
config.yaml        all settings and assumptions
run_pipeline.py    runs the steps in order
src/               one file per step (s00 ... s12) and shared helpers
docs/              guides for the team (QGIS setup, marking rooftop objects)
qgis/              files for marking rooftop objects in QGIS; marked copies go in qgis/returned/
data/              downloaded and intermediate data (not tracked)
outputs/           tables, figures, maps and the web map
```
