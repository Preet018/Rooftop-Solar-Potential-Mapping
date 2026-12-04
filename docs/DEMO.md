# Live demonstration: proof of work

A standalone demo, separate from the slides, that shows the work is real: the data, the code, and the numbers recomputed on the spot. It takes about 6–8 minutes. Each part also works on its own if you are asked about one thing.

## Set up before class (about 15 minutes, once)

You need Python 3.11 or newer, git and internet access. QGIS is optional.

```bash
git clone https://github.com/Preet018/Rooftop-Solar-Potential-Mapping.git
cd Rooftop-Solar-Potential-Mapping
python -m venv .venv
```

Activate the environment. On Windows: `.venv\Scripts\activate`. On Mac or Linux: `source .venv/bin/activate`. Then:

```bash
pip install -r requirements.txt
python demo.py --no-pause --no-plots
```

The last command is a test run. Every part should print numbers that match the slide values shown in brackets. The first run takes about 30 seconds longer while the shadow code compiles. The Google Solar API line shows SKIP on your laptop, because the key is not stored there. That is expected.

Open these before you start:

1. The GitHub repository page in a browser tab.
2. A terminal in the project folder, with the environment active.
3. `outputs/web/index.html`, opened by double-clicking it.
4. Optional: QGIS with `outputs/rooftop_solar_buildings.gpkg` loaded.

## Order of the demo

| # | Show | What it proves | Time |
|---|---|---|---|
| 1 | GitHub repository | The code, the history and the outputs are public | 1 min |
| 2 | `python demo.py` (7 parts) | Every slide number is recomputed live from our files | 4 min |
| 3 | Web map | Building-level results for 33,927 buildings | 1 min |
| 4 | QGIS (optional) | The same results as a GIS layer; the hand-marking attempt | 1 min |
| 5 | Official data websites (optional) | The data sources are real and public | 1 min |

### 1. GitHub repository

- **Home page (README):** the results summary and the commands that rerun the pipeline.
- **`src/`:** one script per step, `s00` to `s14`. Open `src/s05_shadows.py` to show the shadow code, and `src/s12_figures.py` to show where the maps and charts are drawn (search for `savefig`).
- **`config.yaml`:** every assumption in one place (0.5 m edge strip, 10% shade limit, 10 m² per kWp, ₹50,000 per kWp) and the official download link for each dataset.
- **`outputs/tables/`:** the numbers behind every chart, as CSV files.
- **`outputs/tables/T0_source_check.csv`:** the log of the live check of every data source.
- **Commits:** the history shows the project being built step by step.

Say: *"Everything is in this repository: one script per step, all settings in one file, and every table and figure the scripts produced."*

### 2. Run the demo script

```bash
python demo.py
```

Press Enter between parts. Each line shows our value next to the slide value in brackets.

| Part | What happens live | Slide |
|---|---|---|
| 1. The data | Reads the final building file: 33,927 buildings, the confidence and size limits, height sources (79% from the 2.5D layer) | 4, 6 |
| 2. The sun | Computes the sun's position with pvlib: 288 times sampled, **255 positions** above 10° | 6 |
| 3. Shadow model | Runs our shadow code on test blocks. A 10 m block under a 45° sun casts a **10 m shadow** from three directions. A window shows the shadows; close it to continue. | 7 |
| 4. One building | Walks one building from footprint to usable area, kWp, panels, kWh, cost and payback, and recomputes each step with the slide 9 formulas | 8, 9, 13 |
| 5. Totals | Adds up all buildings: **33,602 roofs, 871,369 panels, 480 MWp, 768 GWh, 84% usable, 2.3% lost to shade, 37% from big roofs** | 9, 10, 13 |
| 6. Clustering | Recomputes Moran's I with 999 random shuffles: **0.478, p = 0.001**, and 0 of 999 shuffles beat the real map; 11 hot and 26 cold spots | 11 |
| 7. Live sources | Contacts Open Buildings, the 2.5D heights, Global Solar Atlas (**1,602 kWh/kWp**), NASA POWER and the BBMP wards (**243**) over the internet | 4 |

Useful options:

- `python demo.py --part 6` runs only one part, for a question about that topic.
- `python demo.py --part 4 --building 7` walks a small house instead of the large campus building. Any `bldg_id` from the web map or QGIS works.
- `python demo.py --no-pause` runs straight through.

The script's Google Maps link for the building shows the real roof, so the outline can be compared with the satellite image.

### 3. Web map

Open `outputs/web/index.html`. It works offline; the background map needs internet.

- Click any building to see its usable area, kWp, panels, kWh, cost and payback.
- Turn on the hexagon and hot-spot layers to show slide 11 on the map.
- Switch to the whole-city view to show the 243 wards (slide 12).

Tip: click a building, note its ID, and run `python demo.py --part 4 --building <ID>`. The terminal shows the same numbers as the map.

### 4. QGIS (optional)

- Drag `outputs/rooftop_solar_buildings.gpkg` into QGIS. Its layers are `buildings`, `hexagons`, `city_wards` and `city_hexagons_res8`.
- Use the Identify tool on a building to show all its fields, from footprint to payback.
- Open the attribute table and sort by `kwh_yr` to show the biggest producers.
- `qgis/rooftop_objects.gpkg` is the template we set up for hand-marking water tanks and stair rooms on the 90 sample roofs, with one layer per object type. It is the proof of the "tried and dropped" point on slide 15, and the steps are in `docs/QGIS_DIGITISING_GUIDE.md`.

### 5. Official data websites (optional)

- **Global Solar Atlas** (globalsolaratlas.info): click IIIT-B. The specific PV output is about 1,600 kWh/kWp per year, the value we use.
- **Google Open Buildings** (sites.research.google/open-buildings): the dataset page and the map of building outlines.
- **NASA POWER Data Access Viewer** (power.larc.nasa.gov/data-access-viewer): hourly sunlight for any point.
- **DataMeet** (github.com/datameet/Municipal_Spatial_Data): the BBMP ward boundaries file.

## If something goes wrong

- **No internet:** skip part 7 and show `outputs/tables/T0_source_check.csv` instead. Parts 1–6 work offline.
- **The picture window does not open:** run `python demo.py --no-plots`. The test numbers still print.
- **Python setup failed on the laptop:** show the GitHub repository, the web map and `outputs/tables/`. The numbers are the same.

## Questions you may get

- **"Did you make these numbers by hand?"** No. Run any part of `demo.py`; it recomputes the number from the building file in front of you.
- **"Where is the raw data?"** The raw downloads are about 770 MB, too large for GitHub. `config.yaml` lists the official link for each one, and `python run_pipeline.py` downloads them again. Part 7 shows every source answering live.
- **"How do we know the shadows are right?"** Part 3 runs the geometry test live: at 45° a shadow is as long as the building is tall, and our code gives exactly that.
