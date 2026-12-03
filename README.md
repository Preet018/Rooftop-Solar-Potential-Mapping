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
qgis/              files for marking rooftop objects in QGIS
data/              downloaded and intermediate data (not tracked)
outputs/           tables, figures, maps and the web map
```
