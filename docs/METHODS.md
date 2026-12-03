# Methods

Rooftop Solar Potential Mapping of Bengaluru Using Open GIS Data. DAS 703 Geographic Information Systems, IIIT Bangalore.

This note describes every step of the analysis, the assumptions behind it, how the results were checked, and what the method cannot do. Numbers are for the full study area unless stated otherwise. Every setting named here is in `config.yaml`; every step is one script in `src/`.

![Workflow](../outputs/figures/F0_workflow.png)

## 1. Study area and coordinates

- **Study area:** 77.635–77.690 E, 12.835–12.890 N. This is about 6 km × 6 km (36 km²) around IIIT Bangalore and Electronic City (map: `outputs/maps/M1_study_area.png`).
- **Shadow buffer:** buildings in a 300 m ring around the area are kept as shade casters, so that roofs near the edge are not wrongly left unshaded. They get no results themselves.
- **Test area:** a 3 km × 3 km part around IIIT-B (77.648–77.678 E, 12.835–12.865 N). Every step was tried there first; the height sensitivity test and the roof close-up also use it.
- **Coordinates:** all lengths and areas are in metres, in WGS 84 / UTM zone 43N (EPSG:32643). Times are in Indian Standard Time (UTC+5:30).
- **Wards:** five BBMP wards overlap the study area. The other 62% lies outside the BBMP limits.

## 2. Data

| Data | Source and version | Used for |
| --- | --- | --- |
| Building outlines | Google Open Buildings v3 (Sirko et al., 2021) | Outline, area, detection confidence |
| Building heights | Google Open Buildings 2.5D Temporal, 2023 layer, 4 m grid (method: Sirko et al., 2023) | Shadows |
| Hourly sunlight | NASA POWER Hourly API v2.10.5, 2015–2024 | Weighting each sun position |
| PV output per kWp | Global Solar Atlas 2 (ESMAP, 2019) | Yearly energy per kWp |
| Ward boundaries | BBMP 243 wards (2023), DataMeet copy | Ward summary |
| Comparison data | Google Solar API, `buildingInsights:findClosest` | Accuracy check |

All sources except the Google Solar API are free and open. Downloads are cached in `data/raw/` so each source is fetched only once.

## 3. Buildings (`s01`)

1. Keep outlines whose centre lies in the study area plus the 300 m buffer: 69,327.
2. Repair invalid shapes and remove exact duplicates (none were found).
3. Keep outlines with confidence ≥ 0.762, Google's published limit for 80% precision in this region: 41,682.
4. Keep outlines of at least 20 m², too small otherwise to hold a 1 kW system: 40,247.
5. Split them into 33,927 analysed buildings (centre inside the study area) and 6,320 buffer buildings.

The area of each outline is measured in UTM. It agrees with Google's own area to within 0.3%.

Buildings are grouped by footprint into four size classes:
- S: 20–60 m²
- M: 60–150 m²
- L: 150–500 m²
- XL: over 500 m²

## 4. Heights (`s02`)

Each building gets a height from the 2.5D layer, with a three-level fallback. A building is never dropped for lack of a height, because a missing building would also remove its shadow.

| Height source | Rule | Share of analysed buildings |
| --- | --- | --- |
| `raster` | Median of the height pixels inside the outline shrunk by 1 m, where the layer is confident (presence ≥ 0.5) | 79.2% |
| `raster_low_conf` | Tallest pixel where presence is at least 0.2, and at least 3 m | 12.5% |
| `single_storey` | Nothing detected: 3 m is assumed | 8.3% |
| `knn_fill` | A value above 100 m is replaced by the median of the 10 nearest buildings | 0% |

A median below 2.5 m is not trusted, so the building goes to the fallback levels. The median height is 3.5 m for S, 5.4 m for M, 6.6 m for L and 10.5 m for XL buildings.

## 5. Sunlight and sun positions (`s03`)

The sun's position is computed with pvlib for IIIT-B. Positions are taken on the 21st of every month, every 30 minutes from 06:30 to 18:00, whenever the sun is higher than 10°. This gives 255 positions. Each position stands for half an hour on every day of its month, and is weighted by the direct sunlight a flat roof receives then:

```
weight (Wh/m² per year) = DNI × sin(sun elevation) × 0.5 h × days in month × monthly scale
```

- DNI is NASA POWER's 10-year mean for that month and time of day. NASA's hour labels were checked against its top-of-atmosphere sunlight: an hour labelled H covers H to H+1.
- NASA's direct beam on a flat surface (DNI × sin elevation) adds up to about 17% less than its total minus diffuse. So each month is scaled (by 1.08–1.70, most in the monsoon) to match total minus diffuse. DNI therefore sets only how direct light is spread over the day.
- After scaling, the 255 positions cover 99.6% of the yearly direct sunlight. Shade at noon counts far more than shade at 7 am.

NASA POWER gives 1,950 kWh/m² per year on a flat surface (54% direct). Global Solar Atlas gives 1,961 kWh/m², so the two sources agree. Monthly values are in `outputs/figures/F3_monthly_sunlight.png`.

## 6. Height model and shadows (`s04`, `s05`)

- **Height model:** a 1 m grid is made by burning every building at its height, tallest last; the ground is flat at 0 m. Trees and terrain are not included.
- **Shadow casting:** for each sun position, the grid is swept along lines that run away from the sun, 0.5 m apart. Along each line the model carries a "shadow ceiling" that drops by tan(sun elevation) per metre. A roof cell is in shade when the ceiling is more than 0.3 m above it. The 0.3 m tolerance stops a flat roof from shading itself through rounding.
- **Yearly shade loss** of a roof cell is the share of yearly sunlight it loses:

```
loss = sum of weights of the positions when the cell is shaded / (sum of all weights + yearly diffuse light)
```

  Diffuse sky light is assumed never to be blocked.

**Checks:**
- A built-in geometry test checks that a 10 m block under a 45° sun casts a 10 m shadow from the south, the east and the north-west. It also checks that the shadow falling on a 4 m roof next to the block is 6 m long, and that a flat roof never shades itself.
- Shadows were inspected on three known blocks (`outputs/figures/F5_shadow_check.png`).
- Two automated tests in `tests/test_shadows.py` repeat these checks.

**Result:** 3.2% of roof area loses more than 10% of its sunlight. The mean loss over all roof area is 1.0% of yearly sunlight. Small houses lose the most (5.5%) and roofs over 500 m² the least (1.3%).

## 7. Usable roof area (`s07`)

Losses are removed in a fixed order, and each is recorded separately to answer research question 2:

1. **Edge strip:** a 0.5 m strip inside the roof edge, for access and wind loads. It is removed by shrinking the outline.
2. **Shade:** cells that lose more than 10% of their yearly sunlight are removed. This is measured on a 0.5 m grid.
3. **Too narrow:** pieces where a 2 m × 1 m panel does not fit, either lying or standing, are removed. This is a binary opening of the remaining cells with both panel shapes.
4. **Rooftop objects** (water tanks, stair rooms, solar water heaters): **not removed in the headline results.** Manual marking of the 90 sample roofs was tried, but the free imagery available in QGIS was too blurry to outline tanks and stair rooms reliably, so it was dropped. The headline is therefore the technical potential before rooftop objects.
5. **Shade from objects:** not removed, for the same reason.

To show how much objects could matter, a what-if places typical objects on the sample roofs with a fixed random seed:
- one 2.5 m × 4 m stair room per building of at least 40 m², plus one per extra 500 m²;
- one 1.2 m × 1.2 m water tank per 80 m² of roof.

It is run with half, the same and 1.5 times as many objects. The what-if is an assumption, not a measurement. It is reported beside the headline, never inside it.

| Share of roof area | S | M | L | XL | All |
| --- | --- | --- | --- | --- | --- |
| Edge strip | 29.4% | 19.9% | 13.5% | 6.6% | 14.0% |
| Shade | 3.4% | 3.2% | 2.5% | 1.1% | 2.3% |
| Too narrow for a panel | 0.5% | 0.2% | 0.1% | 0.0% | 0.1% |
| **Usable (technical potential)** | 66.7% | 76.7% | 83.9% | 92.3% | **83.6%** |

Charts: `outputs/figures/F7_area_losses.png`; close-up on campus roofs: `outputs/maps/M3_campus_roofs.png`.

## 8. Capacity, panels and energy (`s08`)

```
capacity (kWp)   = usable area (m²) / 10            MNRE rule of thumb: 10 m² per kWp, spacing included
panels           = floor(capacity × 1000 / 540)     540 W panels
energy (kWh/yr)  = capacity × 1,602                 Global Solar Atlas PV output at IIIT-B
```

- A roof with less than 10 m² usable (under 1 kWp) is counted as not viable.
- Global Solar Atlas PV output is AC electricity for a well-designed system at the best tilt (17°). Inverter, wiring and temperature losses are already included. It varies by less than 0.4% across the study area (1,597–1,603), so one value is used.
- No extra shade factor is applied, because shaded area is already removed.
- CO₂ avoided uses 0.716 t per MWh, from the Central Electricity Authority CO₂ baseline database. Check the latest edition before quoting this figure.

| | Technical potential |
| --- | --- |
| Viable buildings | 33,602 of 33,927 |
| Capacity | 480 MWp |
| 540 W panels | 871,369 |
| Electricity | 768 GWh per year |
| Median system on a viable roof | 7.8 kWp |

Roofs over 500 m² are 5% of buildings but give 37% of the electricity (`outputs/figures/F8_energy_by_size.png`). The building map is `outputs/maps/M2_building_energy.png`.

## 9. Hotspot analysis (`s09`, research question 3)

- **Units:** yearly energy is added up in H3 hexagons at resolution 9, about 0.1 km² each. The 334 hexagons with at least half their area in the study area are kept.
- **Variable:** GWh per year per km² of land, a density, so hexagons cut by the edge compare fairly.
- **Neighbours:** cells that share an edge or a corner (queen contiguity), row-standardised, with no isolated cells. Eight nearest neighbours were used as a check.
- **Global test:** Moran's I (Moran, 1950) with 999 random permutations.
- **Local tests:**
  - local Moran's I (LISA; Anselin, 1995);
  - Getis-Ord Gi* (Ord and Getis, 1995).
  - Both are corrected for testing 334 cells at once with the Benjamini–Hochberg false discovery rate at 5% (Benjamini and Hochberg, 1995).
- **Scale check (modifiable areal unit problem):** the global test is repeated with larger hexagons (resolution 8, about 0.7 km²) and with 250 m squares.

| Grid | Neighbours | Cells | Moran's I | p |
| --- | --- | --- | --- | --- |
| H3 resolution 9 | queen | 334 | 0.478 | 0.001 |
| H3 resolution 9 | 8 nearest | 334 | 0.440 | 0.001 |
| H3 resolution 8 | queen | 52 | 0.308 | 0.001 |
| 250 m squares | queen | 586 | 0.472 | 0.001 |

- **Local results:** LISA finds 10 High-High and 25 Low-Low hexagons, and Gi* finds 11 hot spots and 26 cold spots.
- **Hot spots:** they cover 3.4% of the land and give 5.2% of the energy, at 33.1 GWh per km² against 22.2 elsewhere. Roofs cover 23.9% of the land there.
- **Cold spots:** they are mostly open land, with 3.6% roof cover.
- **Wards:** the five wards get a table only, because five units are too few for a Moran's I.

Map: `outputs/maps/M4_hotspots.png`.

## 10. Accuracy assessment (`s10`, research question 1)

- **Sample:** 30 random buildings per size class (fixed seed), plus the 8 largest buildings within 250 m of IIIT-B, were each requested once from the Google Solar API (128 requests).
- **Match rule:** an answer counts only if the centre of Google's building lies inside our outline, with a 1 m tolerance. The rule uses position only, so it cannot favour answers that happen to agree with us.
- **What is compared:** footprint (Google's ground area) and usable area (Google's largest panel array). Capacity is not compared directly, because Google packs panels edge to edge while we use 10 m² per kWp.

| Result | Value |
| --- | --- |
| Buildings with Google coverage | 128 of 128 |
| Matched | 78 |
| Not matched: Google joined attached houses into one building | 25 |
| Not matched: Google found a smaller nearby structure | 13 |
| Not matched: similar building, shifted (images not aligned) | 12 |

| 73 matched random buildings | Correlation r | Median error | Bias |
| --- | --- | --- | --- |
| Footprint | 0.83 | 36% | −5% |
| Usable area | 0.81 | 48% | +14% |

- **Bias by size:** the bias in usable area is −42% for S, −45% for M, −6% for L and +38% for XL. Within each of S, M and L the correlation is near zero (r 0.05–0.11), so building-by-building agreement on small houses is weak.
- **Yield per kWp:** Google's median is 1,664 kWh (DC) against our 1,602 (AC), a ratio of 0.96. Google's figure is before inverter losses, so the two are close.

The campus measurements planned with the team were not made in the time available, so the 8 campus buildings are compared with Google one by one instead (`outputs/tables/T10_campus.csv`). Chart: `outputs/figures/F10_google_comparison.png`.

## 11. Sensitivity (`s11`)

One setting is changed at a time. Building heights were tested on the test area by rebuilding the height model and recomputing every shadow.

| Setting | Tested values | Change in yearly energy |
| --- | --- | --- |
| Roof area per kWp | 8 / 12 m² (default 10) | +25.0% / −16.7% |
| Building confidence limit | 0.70 / 0.803 (default 0.762) | +14.7% / −17.2% |
| Edge strip | 0.3 / 1.0 m (default 0.5) | +6.1% / −14.6% |
| Shade limit | 5% / 20% (default 10%) | −2.3% / +1.9% |
| Uncertain heights (test area) | −2 m / +2 m | −0.2% / +0.2% |
| Random 2 m error on every height (test area) | standard deviation 2 m | −1.3% |
| Rooftop objects (assumed what-if) | fewer / central / more | −15.7% / −27.5% / −41.8% |

The confidence test is approximate. The 11,751 extra buildings between 0.70 and 0.762 get the usable share of their size class, without new shadow runs. Chart: `outputs/figures/F11_sensitivity.png`.

## 12. City-wide scale-up (`s13`)

The detailed model needs a height for every building and a shadow sweep at 255 sun positions, which is too slow for the whole city in the time available. `s13` keeps every other rule and applies shade as a measured share.

- **Buildings.** Google's Bengaluru file is streamed again, keeping rows inside the bounds of the 243 BBMP wards (DataMeet copy, 717 km² after repairing invalid ward shapes). Cleaning is the same as in step 01. A building belongs to the ward that holds its centre. This leaves 922,268 buildings with confidence of at least 0.762 and at least 20 m².
- **Edge strip and panel fit.** These use the same 0.5 m edge strip and 2 m × 1 m panel-fit test as step 07, on the same 0.5 m grid. The city is processed in 1 km tiles, each building in the tile that holds its centre.
- **Shade.** In the detailed study area, shade (with the extra narrow strips it creates) removes a share of the area left after the edge strip and panel fit. That share is measured by size class and by the roof cover of the surrounding H3 resolution-9 hexagon, in four bands (0–15, 15–25, 25–30 and over 30%), and applied to every city building in the same class and band. The share rises with roof cover for small and medium houses (from 2.5–3% to 7.5–10.5%) and stays near 1% for very large roofs, because most of a large roof is far from its edges and from neighbouring buildings. Over the city the applied share is 3.6%, against 2.7% in the study area, because the city is more built-up.
- **Energy.** Energy uses the same rules as step 08. PV output comes from Global Solar Atlas on a 4 × 4 grid over the city (1,566–1,604 kWh per kWp per year), using the point nearest each building.
- **Hotspots.** The variable is yearly electricity per km² of ward land. Neighbours are queen contiguity (no islands), checked against 8 nearest neighbours, with H3 resolution-8 hexagons (942 of about 0.7 km²) as a check on the unit. Significance comes from 999 permutations, with local results corrected by the false discovery rate (5%).

**Check.** On the 33,927 buildings of the study area, the city method without shade gives 4.930 million m², and the detailed model's area before shade is 4.928 million m², so the two implementations agree. With the measured shares applied, building-level agreement is r = 0.998, with a median difference of 4%. The shares are calibrated on hexagons with up to 48.6% roof cover. Only 0.8% of city buildings (1.0% of the electricity) are in more built-up hexagons, where shade may be underestimated.

**Results.**
- **Totals:** 922,268 buildings, 81% of roof area usable, 11.0 GWp, 19.9 million panels and 17,454 GWh per year. This is the technical potential before rooftop objects.
- **Clustering:** across wards, Moran's I = 0.49 (p = 0.001). It is 0.42 with 8 nearest neighbours and 0.61 on the hexagons.
- **Hot spots:** Gi* finds 20 hot-spot wards in the dense west-centre. They cover 2.7% of the land and give 4.8% of the electricity.
- **Cold spots:** 25 cold-spot wards, mostly large outer wards, cover 24.6% of the land and give 17.1% of the electricity.
- **Rooftop objects:** the assumed objects of step 07, applied as shares by size class, would lower the total by 17%, 30% or 45%.
- **Comparison:** a 2018 aerial LiDAR survey that mapped trees and other obstacles estimated about 3.2 GW from about 8 lakh rooftops [16]. Our technical maximum is 3.4 times that, and the high-objects what-if (6.0 GWp) about twice. The gap is a reminder that obstacles, trees and practical limits cut the real potential well below the technical one.

## 13. Cost and payback (`s14`)

Each viable building gets a system cost, a subsidy, a yearly saving and a simple payback.
- **Cost:** kWp × ₹50,000 per kWp, installed, GST included. MNRE's benchmark for a 3 kW system is about ₹1.45 lakh (about ₹48,000 per kW), but market quotes are often higher [18]. ₹40,000 and ₹70,000 are tested.
- **Subsidy:** PM Surya Ghar gives ₹30,000 per kW for the first 2 kW and ₹18,000 for the third, at most ₹78,000 per household [15, 19]. The building data do not say how a building is used, so the subsidy goes to buildings under 500 m², counted as one household each, and not to larger ones. This undercounts the subsidy for apartment blocks.
- **Saving:** kWh per year × ₹5.90 per kWh. BESCOM's domestic tariff has two slabs: ₹4.75 up to 100 units and ₹7.00 above, as set in 2023 [17]. For 2024-25 the upper slab was cut by ₹1.10, giving ₹5.90 [17]. ₹4.75 and ₹7.00 are tested. A temporary true-up charge of 56 paise per unit added in May 2026 is not included.
- **Payback:** (cost − subsidy) ÷ saving, in years. Interest, upkeep, inverter replacement and panel ageing are ignored.

The saving assumes every unit replaces one bought at the domestic rate. Surplus exported to the grid earns less. Homes within the Gruha Jyothi free-electricity limit save less. Commercial buildings pay a different tariff. So the payback of large systems, and of homes that use little electricity, is optimistic.

**Results.**
- **3 kWp home system:** ₹1.5 lakh, or ₹72,000 after subsidy. It makes 4,806 kWh and saves ₹28,356 a year, paying back in 2.5 years (1.2–5.8 years across the cost and tariff ranges). Without the subsidy it takes 5.3 years (3.6–9.2).
- **Payback by building size:** in the study area the median is 2.5 years for small houses, 4.2 for medium, 4.8 for large and 5.3 for very large buildings.
- **Totals:** covering every viable roof would cost ₹2,398 crore in the study area and about ₹55,000 crore city-wide, saving ₹453 crore and about ₹10,300 crore a year.

## 14. Limitations

- **Rooftop objects are not removed.** The headline is a technical potential. If objects are like the assumed ones, real usable area is 16–42% lower. This is the largest open uncertainty.
- **Two ways to map rooftop objects were tried and dropped.** Hand-marking on the 90 sample roofs failed because the free imagery was too blurry. The Google Solar API data layers (surface model and imagery) were tested on one building near IIIT-B: Bengaluru is only covered at the API's lowest, satellite-based quality, and the surface model was too smooth to show water tanks.
- **Small houses agree poorly with Google.** Open Buildings often splits rows of attached houses that Google joins, and the satellite images behind the two datasets are not aligned.
- **No trees and flat ground.** Shade from trees is missed, so shade loss is a lower bound. The study area is fairly flat, so the flat-ground assumption matters less.
- **Heights:** 21% of buildings rely on a weak detection or an assumed single storey. The sensitivity test shows this changes the total by less than 1.5%.
- **Flat roofs only.** All roofs are treated as flat with panels at the best tilt. Pitched or curved roofs are not modelled.
- **One yield value.** Panel orientation, inverter sizing, dust and degradation over time are not modelled per building.
- **Technical potential, with a simple payback.** Ownership, roof strength and grid limits are not considered. The payback ignores interest, upkeep and the lower price of exported electricity.
- **Buildings are from one snapshot,** and newer construction is missing.
- **City-wide shade is not modelled building by building.** It is applied as the share measured in the study area, by size and roof cover. Building heights in the city centre may differ from those in the study area.

## 15. Reproducing the results

```bash
pip install -r requirements.txt
python run_pipeline.py --tier full --steps s01 s02 s03 s04 s05 s06 s07 s08 s09 s10 s11 s12
python run_pipeline.py --steps s13 s14
python -m pytest -q tests
```

Step `s10` needs a Google Solar API key (see the README). Its answers are cached in `data/raw/solar_api/`, so a re-run makes no new requests. The run uses a fixed random seed (42), so results repeat exactly.

## 16. References

1. Lee, S., Iyengar, S., Feng, M., Shenoy, P., & Maji, S. (2019). DeepRoof: A data-driven approach for solar potential estimation using rooftop imagery. *Proceedings of the 25th ACM SIGKDD International Conference on Knowledge Discovery & Data Mining (KDD '19)*, 2105–2113.
2. Krapf, S., Bogenrieder, L., Netzler, F., Balke, G., & Lienkamp, M. (2022). RID—Roof Information Dataset for computer vision-based photovoltaic potential assessment. *Remote Sensing*, 14(10), 2299. https://doi.org/10.3390/rs14102299
3. Rangdal, S., et al. (2025). Rooftop segmentation using geospatial artificial intelligence for rural India. *ISPRS Annals of the Photogrammetry, Remote Sensing and Spatial Information Sciences*, X-5/W2-2025, 537–542. https://doi.org/10.5194/isprs-annals-X-5-W2-2025-537-2025
4. Shiwani, Gupta, S. K., Kanga, S., Singh, S. K., Meraj, G., & Sajan, B. (2026). Enhancing urban sustainability through improved prediction and suitability analysis of solar energy potential in Bangalore, India. *Next Energy*. (DOI given in one listing as 10.1016/j.nxener.2026.100523; check it on the journal page before printing.)
5. Wiginton, L. K., Nguyen, H. T., & Pearce, J. M. (2010). Quantifying rooftop solar photovoltaic potential for regional renewable energy policy. *Computers, Environment and Urban Systems*, 34(4), 345–357. https://doi.org/10.1016/j.compenvurbsys.2010.01.001
6. Gagnon, P., Margolis, R., Melius, J., Phillips, C., & Elmore, R. (2016). *Rooftop Solar Photovoltaic Technical Potential in the United States: A Detailed Assessment* (NREL/TP-6A20-65298). National Renewable Energy Laboratory.
7. Sirko, W., et al. (2021). Continental-scale building detection from high resolution satellite imagery. arXiv:2107.12283.
8. Sirko, W., et al. (2023). High-resolution building and road detection from Sentinel-2. arXiv:2310.11622.
9. ESMAP (2019). *Global Solar Atlas 2.0 Technical Report*. Washington, DC: World Bank. Solar resource data: Solargis.
10. NASA Langley Research Center POWER Project. Hourly API v2.10.5, data for 2015–2024, accessed December 2026. https://power.larc.nasa.gov
11. Moran, P. A. P. (1950). Notes on continuous stochastic phenomena. *Biometrika*, 37(1–2), 17–23.
12. Anselin, L. (1995). Local indicators of spatial association—LISA. *Geographical Analysis*, 27(2), 93–115.
13. Ord, J. K., & Getis, A. (1995). Local spatial autocorrelation statistics: distributional issues and an application. *Geographical Analysis*, 27(4), 286–306.
14. Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate: a practical and powerful approach to multiple testing. *Journal of the Royal Statistical Society: Series B*, 57(1), 289–300.
15. Government of India (2024). PM Surya Ghar: Muft Bijli Yojana. Approved by the Union Cabinet on 29 February 2024 for rooftop solar on one crore households, with a subsidy of up to ₹78,000 per household. https://www.india.gov.in/spotlight/pm-surya-ghar-muft-bijli-yojana
16. Mongabay India (April 2018). Innovative aerial survey maps rooftop solar energy potential for Bengaluru. https://india.mongabay.com/2018/04/innovative-aerial-survey-maps-rooftop-solar-energy-potential-for-bengaluru/
17. BESCOM domestic tariff: The News Minute (June 2023), Revised Karnataka power tariff from June bills (₹4.75 up to 100 units, ₹7 above), https://www.thenewsminute.com/article/revised-ktaka-power-tariff-june-bills-forced-implement-hike-says-bescom-md-178363; and Deccan Herald (2024), Karnataka power panel slashes tariffs (110 paise cut above 100 units), https://www.deccanherald.com/india/karnataka/karnataka-power-panel-slashes-tariffs-2914773
18. Saur Energy International. What is the cost of a 3 kW rooftop solar? (MNRE benchmark about ₹1.45 lakh for 3 kW). https://www.saurenergy.com/solar-energy-news/what-is-the-cost-of-a-3kw-rooftop-solar-answer-lies-on-firms
19. Government of NCT of Delhi, Solar portal: central subsidy under PM Surya Ghar (₹30,000 per kW up to 2 kW, ₹18,000 for the third kW, ₹78,000 cap). https://solar.delhi.gov.in/page/central-subsidy
