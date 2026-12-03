# Slide guide

A 15-slide plan for the 20-minute talk (about 80 seconds per slide), with the figure for each slide and the points to say. Any member may be asked to present any slide, so everyone should read the whole guide and the Q&A section. Numbers come from `outputs/tables/`; details are in `docs/METHODS.md`.

| # | Slide | Figure | Points to say |
| --- | --- | --- | --- |
| 1 | Title | Close-up panel of `outputs/maps/M2_building_energy.png` | Rooftop Solar Potential Mapping of Bengaluru Using Open GIS Data. Group number. Piyush Singh (MT2025088), Poojan Pandya (MT2025089), Preet Chandrakar (MT2025094), Chahak Agarwal (MT2025031). DAS 703 GIS, IIIT Bangalore. |
| 2 | Background and literature | none, or a small logo row of the data sources | PM Surya Ghar (2024) targets rooftop solar on one crore homes. Owners cannot easily find how many panels fit their roof. Existing tools are either paid (Google Solar API) or give zone-level results only [4]. Earlier work used imagery and deep learning [1, 2, 3] or LiDAR and regional GIS [5, 6]. Free building outlines and heights now exist for India [7, 8]. |
| 3 | Problem and objectives | none | Problem: no free, building-level estimate for Bengaluru that accounts for shade. Objectives: outlines and heights, usable area after losses, panels and kWh per building, hotspots, and a check against Google. Research questions: RQ1 accuracy, RQ2 roof area lost, RQ3 clustering. |
| 4 | Study area and data | `outputs/maps/M1_study_area.png` | Detailed model on 36 km² around IIIT-B and Electronic City, then scaled up to the whole city (slide 12). 33,927 buildings analysed, plus 6,320 in a 300 m buffer that only cast shade. 62% of the area is outside BBMP wards, which is why we use hexagons. Data: Open Buildings v3 and 2.5D, NASA POWER, Global Solar Atlas, BBMP wards, Google Solar API. |
| 5 | Method overview | `outputs/figures/F0_workflow.png` | Six model steps for every building, then three analyses. All in metres (UTM 43N). One script per step; every setting is in `config.yaml`. |
| 6 | Heights and sunlight | `outputs/figures/F3_monthly_sunlight.png` | Heights: 79% from the 2.5D layer, the rest from a fallback, so no building loses its shadow. Sunlight: 255 sun positions (the 21st of each month, every 30 minutes), each weighted by NASA sunlight. 1,950 kWh/m² per year, with direct light more than halved in the monsoon. |
| 7 | Shadows | `outputs/figures/F5_shadow_check.png` | 1 m height model; for each sun position, shadows are swept across the grid. Shade loss is the share of yearly sunlight a cell loses. A geometry test (10 m block, 45° sun, 10 m shadow) passes. Only 3.2% of roof area loses more than 10% of its sunlight. |
| 8 | Usable roof area | `outputs/maps/M3_campus_roofs.png` | The order of losses is: 0.5 m edge strip, then cells losing over 10% of sunlight, then strips too narrow for a 2 m × 1 m panel. On campus, 90% of roof area is usable. Rooftop objects are not removed (see slide 14). |
| 9 | Results: energy per building | `outputs/maps/M2_building_energy.png` | 480 MWp, 871,369 panels, 768 GWh per year. 33,602 of 33,927 roofs are viable; the median system is 7.8 kWp. This is the technical potential before rooftop objects. |
| 10 | Results: roof area lost (RQ2) | `outputs/figures/F7_area_losses.png` and `F8_energy_by_size.png` | 84% of roof area is usable. The edge strip is the biggest loss, 29% on small houses. Shade costs 2.3%. Roofs over 500 m² are 5% of buildings but give 37% of the electricity. |
| 11 | Results: hotspots (RQ3) | `outputs/maps/M4_hotspots.png` | Moran's I = 0.48 (p = 0.001): potential is clustered. The result holds with other neighbours and cell sizes. Gi* with FDR 5% finds 11 hot spots (3.4% of land, 5.2% of energy) and 26 cold spots (mostly open land). |
| 12 | Results: the whole city | `outputs/maps/M5_city_potential.png` | We scaled the model up to all 243 BBMP wards: 922,268 buildings, 11.0 GWp, 17,454 GWh per year. Same rules, except shade, which is applied as the share measured in our study area by building size and how built-up the area is; the check on our area gives r = 0.998 per building. Across wards Moran's I = 0.49: 20 hot-spot wards in the dense west-centre (Rajaji Nagar, Basaveshwara Nagar) give 4.8% of the electricity from 2.7% of the land. A 2018 LiDAR survey found about 3.2 GW, so obstacles, trees and practical limits matter a lot. |
| 13 | Cost and payback | `outputs/figures/F12_payback.png` | A typical 3 kWp home system costs ₹1.5 lakh, or ₹72,000 after the ₹78,000 PM Surya Ghar subsidy, saves about ₹28,000 a year at BESCOM's ₹5.90 per unit and pays back in 2.5 years (5.3 without the subsidy). The subsidy helps small systems most because it stops at 3 kW. Median payback in the study area: 2.5 years for small houses, 5.3 for very large buildings. Simple payback: exported surplus earns less, and Gruha Jyothi homes save less. |
| 14 | Accuracy and sensitivity (RQ1) | `outputs/figures/F10_google_comparison.png` and `F11_sensitivity.png` | Google: 128 buildings requested, 78 matched; footprint r = 0.83, usable area r = 0.82, bias +14%; small houses agree poorly because Google joins attached houses. Yield per kWp is close: 1,664 (Google, DC) against our 1,602 (AC). Sensitivity: panel spacing (+25% / −17%) and the confidence limit (±15–17%) matter most; heights and the shade limit change the total by 2% or less; assumed rooftop objects could cut it by 16–42%. |
| 15 | Discussion and future work | Live demo of `outputs/web/index.html` | Limitations: no rooftop objects, no trees, flat roofs only, poor small-house matching, and city-wide shade applied as a share. Future work: detect tanks and stair rooms with a U-Net on high-resolution imagery [2, 3]; add tree heights; run the full shadow model city-wide; model export tariffs and household demand. |

References [1]–[8] are numbered as in `docs/METHODS.md`, section 16.

## Likely questions

**Why is confidence 0.762?** It is Google's published limit for 80% precision in this part of India. Lower limits add more buildings, but more of them are false (sensitivity: 0.70 gives +15%).

**Why are water tanks and stair rooms not removed?** Marking them needs manual work on high-resolution images, which we could not finish in time. We report the technical potential and show a labelled what-if: typical objects would cut it by 16–42%.

**Why do small houses agree poorly with Google?** Open Buildings often splits a row of attached houses where Google sees one building. The satellite images behind the two datasets are also not aligned. On large buildings the two agree well.

**Why is diffuse light never blocked?** Diffuse light comes from the whole sky; a neighbour blocks only a small part of it. Ignoring that loss is a common simplification, and it makes our shade loss a slight underestimate.

**What is the difference between LISA and Gi*?** LISA finds places that are similar to their neighbours (High-High, Low-Low) and outliers. Gi* finds where high or low values are concentrated. Both agree here.

**Why use FDR?** We test 334 hexagons at once. At 5% each, about 17 would look significant by chance. The false discovery rate correction keeps the share of false findings at 5%.

**Why hexagons and not wards?** 62% of the area is outside BBMP wards, and five wards are too few for a Moran's I. Hexagons have equal size and equal neighbours. The result also holds at another hexagon size and on 250 m squares.

**Why 10 m² per kWp?** It is the MNRE rule of thumb and includes spacing between panel rows. Google packs panels edge to edge, which gives more kWp for the same roof. The sensitivity test shows 8 or 12 m² changes the total by +25% or −17%.

**Why the 21st of each month?** It covers the solstices and equinoxes and spreads the year evenly. Each position is weighted by real sunlight for its month and hour.

**How do you know the shadows are right?** A built-in geometry test checks shadow length in three directions. Shadows were also inspected on three known blocks, and automated tests repeat the checks.

**Is 768 GWh realistic?** It is a technical maximum: every viable roof covered, before rooftop objects, trees, roof strength and cost. The useful outputs are the per-building values and where the best roofs cluster.

**How can you claim results for the whole city without the shadow model?** We kept every rule except the shadow sweep, and applied shade as the share it removes in our study area, by building size and roof cover. Without shade the city code gives exactly the detailed model's area on our 33,927 buildings, and with the shares it agrees per building with r = 0.998. Only 0.8% of city buildings are in areas more built-up than any part of our study area.

**Why is your city total so much higher than the 2018 survey's 3.2 GW?** Ours is the technical maximum: every viable roof covered, before water tanks, stair rooms, trees and structural limits. The survey mapped obstacles and trees. Even with our high-objects what-if (6.0 GWp) we are about twice the survey, which shows how much those limits matter.

**Why ₹50,000 per kWp and ₹5.90 per unit?** ₹50,000 is close to MNRE's benchmark for a 3 kW system (about ₹1.45 lakh) with GST; quotes vary, so ₹40,000–70,000 is shown as a range. ₹5.90 is BESCOM's domestic rate above 100 units after the 2024-25 cut; ₹4.75 and ₹7.00 are the range.

**Is a 2.5-year payback realistic?** It is a simple payback: no interest or upkeep, and every unit valued at the domestic rate. A household that exports most of its power, or already gets free electricity under Gruha Jyothi, saves less. The range across costs and tariffs is 1.2–5.8 years with the subsidy.
