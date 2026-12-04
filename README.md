# Rooftop Solar Potential Mapping of Bengaluru

Course project for DAS 703 Geographic Information Systems, IIIT Bangalore.

For every building around IIIT-B and Electronic City, this project estimates the usable roof area, the number of 540 W solar panels and the yearly electricity, using only open data. It then looks for areas with the highest potential, checks the results against the Google Solar API, and scales the model up to all 243 BBMP wards of Bengaluru.

The project is built in phases. This file grows as each phase is finished.

## Quick start

```bash
pip install -r requirements.txt
python -m src.s00_check_sources            # tests every data source
python run_pipeline.py --list              # shows the steps and which are written
python run_pipeline.py --tier tierA --steps s01   # run one step on the 3 km x 3 km test area
python run_pipeline.py --tier full --steps s01 s02   # buildings and heights for the whole area
python run_pipeline.py --tier full --steps s03 s04 s05 s07 s08   # sunlight, shadows, usable area, energy
python run_pipeline.py --tier full --steps s09 s10 s11   # hotspots, Google comparison (cached), sensitivity
python run_pipeline.py --tier full --steps s12           # maps, charts and the web map
python run_pipeline.py --steps s13                       # the whole city (243 BBMP wards); also refreshes the web map
python run_pipeline.py --steps s14                       # cost, subsidy and payback; also refreshes the web map
python -m pytest -q tests                  # geometry and rule checks
```

To check the results live without rerunning the pipeline, run `python demo.py`. It recomputes the slide numbers from `outputs/rooftop_solar_buildings.gpkg`; the steps are in `docs/DEMO.md`.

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
| 3 Usable area and energy | `s07` usable area, `s08` kWp, panels, kWh | done; rooftop objects not removed (technical potential), with a what-if |
| 4 Hotspots and validation | `s09` hotspots, `s10` Google Solar API, `s11` sensitivity | done |
| 5 Maps and web map | `s12` maps, charts, web map; `docs/METHODS.md`, `docs/SLIDE_GUIDE.md` | done |
| 6 Whole city | `s13` all 243 BBMP wards, ward hotspots | done |
| 7 Cost and payback | `s14` cost, PM Surya Ghar subsidy, saving, payback | done |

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

**Rooftop objects are not removed.** The sample roofs were not marked, so the headline results are the technical potential before water tanks, stair rooms and other objects. This is a stated limitation. To show how much objects could matter, a what-if places typical objects at random, with a fixed seed, on the 90 sample roofs:
- each roof of 40 m² or more gets one 2.5 m × 4 m stair room in a corner, plus one more per 500 m², up to four;
- every roof gets one 1,000-litre tank (1.2 m × 1.2 m) per 80 m², at least one.

The area these objects cover and the shade they cast are measured with the same code that would handle marked objects. This is run with half, the same and 1.5 times as many objects (rules in `config.yaml`, `objects_assumed`; shares in `outputs/tables/T7_object_assumed.csv`). The what-if is an assumption, not a measurement, and it does not change the headline numbers. If marked GeoPackages are put in `qgis/returned/`, re-running `s07` and `s08` removes measured objects from the headline. The 10 roofs marked by two people then give the agreement between markers.

| Share of roof area | S | M | L | XL | All |
| --- | --- | --- | --- | --- | --- |
| Edge strip | 29.4% | 19.9% | 13.5% | 6.6% | 14.0% |
| Shade | 3.4% | 3.2% | 2.5% | 1.1% | 2.3% |
| Too narrow for a panel | 0.5% | 0.2% | 0.1% | 0.0% | 0.1% |
| **Usable (technical potential)** | 66.7% | 76.7% | 83.9% | 92.3% | **83.6%** |
| What-if: usable with typical objects | 21.1% | 45.4% | 66.4% | 76.9% | 61.1% (49.5–70.8%) |

**Energy (`s08`).** kWp = usable m² / 10 (MNRE rule); roofs with less than 10 m² usable are not viable. Panels = floor(kWp × 1000 / 540). kWh per year = kWp × 1,602. No extra shading factor is applied, because shaded area is already removed.

| | Technical potential | What-if: typical objects (more to fewer) |
| --- | --- | --- |
| Viable buildings | 33,602 of 33,927 | 29,186 (central) |
| Capacity | 480 MWp | 279–405 MWp |
| Panels | 871,369 | 504,366–733,499 |
| Electricity | 768 GWh per year | 447–648 GWh per year |
| Median system on a viable roof | 7.8 kWp | 5.1 kWp (central) |

Per-building results: `outputs/tables/buildings_results.csv`; totals by size class: `outputs/tables/T8_energy_summary.csv`; the what-if cases: `outputs/tables/T8_energy_object_cases.csv`. The CO₂ column uses 0.716 t/MWh from the CEA baseline database; check the latest version before quoting it.

## Phase 4: hotspots, accuracy and sensitivity

**Hotspots (`s09`).** Yearly energy is added up in H3 hexagons at resolution 9 (about 0.1 km² each). The 334 hexagons with at least half their area inside the study area are kept. The variable is GWh per year per km² of land, so hexagons cut by the edge still compare fairly. Neighbours share an edge or a corner (queen), weights are row-standardised, and every test uses 999 random permutations.

| Grid | Neighbours | Cells | Moran's I | p |
| --- | --- | --- | --- | --- |
| H3 resolution 9 (~0.1 km²) | queen | 334 | 0.478 | 0.001 |
| H3 resolution 9 | 8 nearest | 334 | 0.440 | 0.001 |
| H3 resolution 8 (~0.7 km²) | queen | 52 | 0.308 | 0.001 |
| 250 m squares | queen | 586 | 0.472 | 0.001 |

Solar potential is clearly clustered, and this holds with other neighbours and other cell sizes; no cell is left without neighbours. The local tests use a false-discovery-rate correction at 5%. LISA finds 10 High-High and 25 Low-Low hexagons, plus one outlier of each kind. Getis-Ord Gi* finds 11 hot spots and 26 cold spots.

| Gi* class | Hexagons | Share of land | Share of energy | Mean GWh per km² | Roof cover | Energy from roofs over 500 m² |
| --- | --- | --- | --- | --- | --- | --- |
| Hot spot | 11 | 3.4% | 5.2% | 33.1 | 23.9% | 49.7% |
| Not significant | 297 | 88.9% | 92.9% | 22.2 | 16.6% | 36.6% |
| Cold spot | 26 | 7.8% | 1.8% | 4.9 | 3.6% | 47.4% |

Hot spots are where roofs cover a larger share of the land and large roofs give half the energy. Cold spots are mostly open land. Five BBMP wards overlap the study area. HSR–Singasandra has the highest density (36.2 GWh per km²) and Begur the lowest (14.1). The remaining 22.4 km² (62%) lies outside the BBMP limits. Five wards are too few for a Moran's I, so they get a table only (`T9_wards.csv`). Map: `outputs/figures/F9_hotspots.png`.

**Accuracy against the Google Solar API (`s10`).** 30 random buildings per size class (fixed seed) and the 8 largest campus buildings were each requested once (128 requests, all cached in `data/raw/solar_api/`). An answer counts only if Google's building centre lies inside our outline (1 m tolerance). This rule uses position only, so it cannot favour answers that agree.

| Google's answer | S | M | L | XL | All |
| --- | --- | --- | --- | --- | --- |
| Matched | 12 | 21 | 23 | 22 | 78 |
| Larger building (attached houses joined) | 16 | 3 | 3 | 3 | 25 |
| Smaller nearby structure | 0 | 2 | 3 | 8 | 13 |
| Similar size, shifted (images not aligned) | 2 | 4 | 1 | 5 | 12 |

| 73 matched random buildings | Correlation r | Median error | Bias |
| --- | --- | --- | --- |
| Footprint | 0.83 | 36% | −5% |
| Usable area | 0.81 | 48% | +14% |

The bias in usable area depends on size: −42% for S, −45% for M, −6% for L and +38% for XL. Within each of S, M and L the correlation is close to zero (r 0.05–0.11), so most of the overall agreement comes from separating small roofs from large ones. Building by building, small houses agree poorly. The main reasons:
- Open Buildings often splits a row of attached houses, while Google joins them into one building.
- The satellite images behind the two datasets are not perfectly aligned.
- On large roofs Google leaves out tanks, stair rooms and roof parts it judges unsuitable, while our headline removes no rooftop objects.

Yield per kWp: Google's median is 1,664 kWh per kWp (DC, panels following the roof), against our 1,602 (AC, Global Solar Atlas at the best tilt), a ratio of 0.96. Google's figure is before inverter losses, so the two are close. Campus buildings are listed one by one in `T10_campus.csv` (5 of the 8 matched). Charts: `outputs/figures/F10_google_comparison.png`.

**Sensitivity (`s11`).** One setting changes at a time; all others stay at their defaults.

| Setting | Tested values | Change in yearly energy |
| --- | --- | --- |
| Roof area per kWp | 8 / 12 m² (default 10) | +25.0% / −16.7% |
| Building confidence limit | 0.70 / 0.803 (default 0.762) | +14.7% / −17.2% |
| Edge strip | 0.3 / 1.0 m (default 0.5) | +6.1% / −14.6% |
| Shade limit | 5% / 20% of sunlight lost (default 10%) | −2.3% / +1.9% |
| Uncertain building heights\* | −2 m / +2 m | −0.2% / +0.2% |
| Random error on every height\* | standard deviation 2 m | −1.3% |
| Rooftop objects (assumed what-if) | fewer / central / more | −15.7% / −27.5% / −41.8% |

\* On the 3 km × 3 km test area: the height model and all shadows are recomputed, and the result is compared with the test area's own default run.

The panel-spacing rule and the building confidence limit matter most, then the edge strip. Shade settings and building heights change the total by 2% or less, because only 3.2% of roof area is shaded beyond the limit in the first place. Shifting every height by the same amount would change nothing, since shadows depend only on height differences. The confidence test is approximate: the 11,751 extra buildings between 0.70 and 0.762 get the usable share of their size class, without new shadow runs, and many of them may be false detections (0.762 is Google's limit for 80% precision). If rooftop objects are like the assumed ones, they would matter more than any tested setting. This is the main limitation of the headline numbers. Table: `outputs/tables/T11_sensitivity.csv`; chart: `outputs/figures/F11_sensitivity.png`.

## Phase 5: maps, charts and web map

`s12` draws everything for the report and the slides from the saved results (about 15 seconds).

| File | Shows |
| --- | --- |
| `outputs/maps/M1_study_area.png` | Study area, buildings, wards, test area, location in Bengaluru |
| `outputs/maps/M2_building_energy.png` | Yearly electricity of every building, with a close-up around IIIT-B |
| `outputs/maps/M3_campus_roofs.png` | Shade loss and usable cells on the IIIT-B roofs |
| `outputs/maps/M4_hotspots.png` | Potential per hexagon and Gi* hot and cold spots |
| `outputs/figures/F0_workflow.png` | The method as a diagram |
| `outputs/figures/F3_monthly_sunlight.png` | Monthly direct and diffuse sunlight |
| `outputs/figures/F7_area_losses.png` | Where roof area is lost, by size class |
| `outputs/figures/F8_energy_by_size.png` | Share of buildings and of electricity by size class |
| `outputs/web/index.html` | Interactive web map |
| `outputs/rooftop_solar_buildings.gpkg` | Final GeoPackage for QGIS (UTM 43N): layer `buildings` with every field, layer `hexagons` with the hotspot results |

The other figures come from earlier steps:
- `F5_shadow_check.png` (shadows on known blocks);
- `F9_hotspots.png` (all three hotspot panels);
- `F10_google_comparison.png`;
- `F11_sensitivity.png`.

**Map choices:**
- Magnitudes use one light-to-dark ramp (ColorBrewer YlOrRd) with fixed, rounded class breaks. The breaks are 10, 20, 50 and 200 MWh per building, and 10, 20, 30 and 45 GWh per km².
- Categories use blue, orange and aqua, which a colour-blind check separates in every pair, plus grey.
- Hot and cold spots use red and blue around a neutral grey.
- Every map has a scale bar, north arrow, legend with units, data sources and projection.

**Web map.** `outputs/web/index.html` is a single 4.5 MB file. Double-click it to open it in a browser; no server or internet connection is needed for the data. The basemap (light map or satellite) loads only when the computer is online.
- It shows all 33,927 buildings coloured by yearly electricity.
- Clicking a building shows its roof area, losses, usable area, kWp, panels, MWh per year and height.
- The search box finds a building by its number.
- Layers add the hexagon potential and the hot and cold spots.
- After step 13, two more layers show the 243 city wards, and a button zooms out to the whole city.
- After step 14, the building details also show the system cost, subsidy, yearly saving and payback.
- Clicking a building, hexagon or ward opens its details. (Until 4 December only the search box opened them: a second drawing layer on top caught the clicks.)
- Leaflet 1.9.4 (BSD-2 licence) is included in `src/web/vendor/`.

**Methods and slides:**
- `docs/METHODS.md` describes every step, the checks, the limitations and the references.
- `docs/SLIDE_GUIDE.md` maps the 14 slides to their figures, with the points to say and answers to likely questions.

## Phase 6: the whole city

`s13` scales the model up to all 243 BBMP wards (717 km²) in about two minutes.

**Method.** Every rule of the detailed model is kept except the shadow sweep. The sweep needs a height for every building and 255 sun positions, which is too slow for a million buildings.
- **Buildings:** the same filters. 922,268 buildings have confidence of at least 0.762, are at least 20 m² and have their centre inside a ward.
- **Edge strip and panel fit:** the same rules on the same 0.5 m grid.
- **Shade:** applied as the share it removes in the detailed study area. The share depends on building size and on the roof cover of the surrounding hexagon, in bands of 0–15, 15–25, 25–30 and over 30%. Small and medium houses in built-up areas lose the most: 7.5–10.5% above 30% roof cover, against about 1% for very large roofs.
- **PV output:** from Global Solar Atlas on a 4 × 4 grid over the city (1,566–1,604 kWh per kWp), using the nearest point.

**Check.**
- **Without shade:** run on the 33,927 buildings of the study area, the city method gives the same area as the detailed model before shade (4.930 against 4.928 million m²).
- **With shade:** applying the shade shares, buildings agree with r = 0.998 and a median difference of 4% per building.
- **Outside the calibration:** only 0.8% of the city's buildings (1.0% of its electricity) stand in hexagons more built-up than any part of the study area. Shade there may be underestimated.

**Results** (`outputs/tables/T13_*.csv`):

| | Whole city | Detailed study area |
| --- | --- | --- |
| Buildings | 922,268 | 33,927 |
| Usable share of roof area | 81% | 84% |
| Capacity | 11.0 GWp | 480 MWp |
| 540 W panels | 19.9 million | 871,369 |
| Electricity | 17,454 GWh per year | 768 GWh per year |

- **By size:** medium and large buildings give 72% of the electricity, very large ones 24% and small houses 5%.
- **Clustering:** across the 243 wards, Moran's I = 0.49 (p = 0.001). It is 0.42 with 8 nearest neighbours and 0.61 on 942 H3 hexagons at resolution 8, so the pattern holds with other neighbours and units.
- **Hot spots:** Gi* (false discovery rate 5%) finds 20 hot-spot wards in the dense west-centre of the city, such as Rajaji Nagar, Basaveshwara Nagar, Govindaraja Nagar and Kamakshipalya. They cover 2.7% of the city's land and give 4.8% of its electricity: 42.5 GWh per km², against 26.2 in wards that are not significant.
- **Cold spots:** 25 wards, mostly large outer ones such as Hemmigepura, Kogilu and Jakkuru. They cover 24.6% of the land and give 17.1% of the electricity.
- **Largest totals:** big outer wards lead because of their size (Hemmigepura 311 GWh, Whitefield 287 and Belathur 281 GWh per year). Per km², the densest wards are Vrisabhavathi Nagar and Dayananda Nagar (57 and 56 GWh per km²).
- **Confidence limit:** 0.70 gives 18% more and 0.803 gives 22% less.
- **Rooftop objects:** with the assumed objects of step 07, the total would be 17%, 30% or 45% lower (9.1, 7.7 or 6.0 GWp).

**Comparison with published work.** A 2018 aerial LiDAR survey of Bengaluru, which mapped trees and other obstacles, put the potential at about 3.2 GW from about 8 lakh rooftops. Our building count is similar (9.2 lakh), but our capacity is 3.4 times higher. Ours is the technical maximum before rooftop objects and trees, and even the high-objects what-if (6.0 GWp) is about twice the survey. Obstacles, trees and practical limits clearly matter, which is why the per-building and per-ward pattern is more useful than the city total.

**Outputs:**

| File | Shows |
| --- | --- |
| `outputs/maps/M5_city_potential.png` | Potential per ward and ward hot and cold spots |
| `outputs/tables/T13_wards.csv` | Every ward, ranked by yearly electricity |
| `outputs/tables/T13_city_summary.csv`, `T13_city_moran.csv`, `T13_city_clusters.csv` | City totals by size class and the ward statistics |
| `outputs/tables/T13_calibration.csv` | Shade shares measured in the study area, used city-wide |
| `outputs/tables/T13_city_confidence.csv`, `T13_city_object_cases.csv` | City totals at other confidence limits and with assumed rooftop objects |
| `outputs/rooftop_solar_buildings.gpkg` | Also has layers `city_wards` and `city_hexagons_res8` |

The building outlines for the city (418 MB, kept in `data/raw/`) are not tracked; `s13` downloads them again if they are missing.

## Phase 7: cost and payback

`s14` adds what each roof's system would cost and how quickly it pays back. All values are in `config.yaml` (`economics`); sources are in `docs/METHODS.md`.

| Assumption | Value | Range tested |
| --- | --- | --- |
| Installed cost, GST included | ₹50,000 per kWp | ₹40,000–70,000. MNRE's benchmark for a 3 kW system is about ₹1.45 lakh; market quotes vary widely. |
| Electricity saved | ₹5.90 per kWh | ₹4.75–7.00. BESCOM's domestic rate above 100 units was ₹7.00 in 2023 and was cut by ₹1.10 for 2024-25. |
| PM Surya Ghar subsidy | ₹30,000 per kW for the first 2 kW, ₹18,000 for the third, at most ₹78,000 | given only to buildings under 500 m², one household each |

Payback is simple: (cost − subsidy) ÷ yearly saving. It ignores interest, upkeep and panel ageing, and assumes every unit replaces one bought from BESCOM. Surplus sold to the grid earns less, and homes within the Gruha Jyothi free-electricity limit save less. For both reasons, large systems and those homes pay back more slowly than shown.

**Results** (`outputs/tables/T14_economics.csv`, `T14_home_system.csv`, `outputs/figures/F12_payback.png`):
- **A typical 3 kWp home system:**
  - Costs ₹1.5 lakh, or ₹72,000 after the ₹78,000 subsidy.
  - Makes 4,806 kWh a year and saves about ₹28,000 a year.
  - Pays back in 2.5 years (1.2–5.8 across the ranges). Without the subsidy it takes 5.3 years (3.6–9.2).
- **By building size (study area):** median payback is 2.5 years for small houses, 4.2 for medium, 4.8 for large and 5.3 for very large buildings, which get no subsidy. The subsidy matters most for small systems, because it stops growing at 3 kW.
- **Covering every viable roof:**
  - In the study area, this would cost ₹2,398 crore (₹242 crore of it subsidy) and save ₹453 crore a year.
  - City-wide, it would cost about ₹55,000 crore and save about ₹10,300 crore a year. If every building under 500 m² took the subsidy, that would be ₹6,818 crore.

## Settings

Every assumption (confidence limit, edge strip, shade cut-off, area per kW, panel size and so on) is in `config.yaml`. Change values there, not in the code.

## Google Solar API key

The comparison with the Google Solar API needs a key. Set it as the `SOLAR_API_KEY` environment variable. Never put a key in the code or commit it; `.env` files are ignored by git.

## Folders

```
config.yaml        all settings and assumptions
run_pipeline.py    runs the steps in order
src/               one file per step (s00 ... s14), shared helpers, web map template (src/web/)
docs/              METHODS.md, SLIDE_GUIDE.md and guides for the team (QGIS setup, marking rooftop objects)
qgis/              files for marking rooftop objects in QGIS; marked copies go in qgis/returned/
data/              downloaded and intermediate data (not tracked)
outputs/           tables, figures, maps and the web map
```
