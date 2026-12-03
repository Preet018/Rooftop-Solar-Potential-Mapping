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

## Settings

Every assumption (confidence limit, edge strip, shade cut-off, area per kW, panel size and so on) is in `config.yaml`. Change values there, not in the code.

## Google Solar API key

The comparison with the Google Solar API needs a key. Set it as the `SOLAR_API_KEY` environment variable. Never put a key in the code or commit it; `.env` files are ignored by git.

## Folders

```
config.yaml        all settings and assumptions
run_pipeline.py    runs the steps in order
src/               one file per step (s00 ... s12) and shared helpers
docs/              guides for the team
qgis/              files for marking rooftop objects in QGIS
data/              downloaded and intermediate data (not tracked)
outputs/           tables, figures, maps and the web map
```
