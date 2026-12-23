# Bus priority on Bendemeer Road: from a screen to a simulated scheme

> **Personal project on open data. This is a simulation study, not an LTA scheme, study, proposal or
> recommendation, and it is not affiliated with or endorsed by LTA.** The simulation is calibrated against one thing
> only: LTA DataMall traffic speed bands on 27 road links over 6 mornings
> (RMSE 10.4 km/h). No traffic counts, signal timings or measured bus travel times stand behind it.

My [bus-priority screen](https://github.com/LUOaini1213/sg-bus-network-monitor) ranks Singapore's bus corridors by how much time buses would lose
to slow general traffic in the morning peak. This repository takes the corridor that ranks highest and most
consistently, **Bendemeer Road southbound from MOM Services Centre to Jalan Besar**, and carries it through the next
step: a scheme design and a SUMO microsimulation of the morning peak, comparing a longer bus lane, transit signal
priority and a queue jump with the road as it is, over 20 paired random seeds.

## What came out

**No scheme tested made buses measurably faster on average than the road as it is.** Measurably slower: (d) Queue jump with bus head start at the worst junction. Removing the existing bus lane costs buses 17.9 s.

- **The screen's top corridor already has a bus lane for part of its length.** LTA's lane markings show a part-day bus lane on the southbound kerb lane for 369 m of the 1682 m corridor (22%), plus 448 m of dashed sections that other traffic may enter. OpenStreetMap does not map it, and a screen built on general-traffic speeds cannot see it.
- **(b) Bus lane extended over the corridor.** Mean bus corridor time: no detectable change (+7.9 s, 95% CI -1.6 to +17.4 s); shorter in 6 of 20 seeds. P90: no detectable change (+24.5 s, 95% CI -13.1 to +62.0 s). General-traffic delay: no detectable change (+2.00 veh-h, 95% CI -4.80 to +8.80 veh-h). Person delay at the central occupancy: no detectable change (+3.6 person-h, 95% CI -9.0 to +16.3 person-h).
- **(c) Transit signal priority.** Mean bus corridor time: no detectable change (-2.7 s, 95% CI -10.4 to +5.0 s); shorter in 13 of 20 seeds. P90: no detectable change (+1.4 s, 95% CI -14.8 to +17.7 s). General-traffic delay: no detectable change (+2.70 veh-h, 95% CI -6.23 to +11.62 veh-h). Person delay at the central occupancy: no detectable change (+9.0 person-h, 95% CI -3.1 to +21.2 person-h).
- **(b)+(c) Extended bus lane with TSP.** Mean bus corridor time: no detectable change (-10.1 s, 95% CI -24.0 to +3.8 s); shorter in 16 of 20 seeds. P90: no detectable change (+3.5 s, 95% CI -47.3 to +54.3 s). General-traffic delay: no detectable change (-1.00 veh-h, 95% CI -9.89 to +7.88 veh-h). Person delay at the central occupancy: no detectable change (-8.2 person-h, 95% CI -23.6 to +7.2 person-h).
- **(d) Queue jump with bus head start at the worst junction.** Mean bus corridor time: 14.2 s more (95% CI +5.1 to +23.3 s); shorter in 1 of 20 seeds. P90: no detectable change (+26.2 s, 95% CI -5.9 to +58.2 s). General-traffic delay: 22.18 veh-h more (95% CI +15.54 to +28.82 veh-h). Person delay at the central occupancy: 53.1 person-h more (95% CI +43.2 to +63.0 person-h).
- **Counterfactual: no bus lane.** Mean bus corridor time: 17.9 s more (95% CI +7.7 to +28.1 s); shorter in 2 of 20 seeds. P90: 35.5 s more (95% CI +3.7 to +67.3 s). General-traffic delay: 111.43 veh-h less (95% CI -119.59 to -103.26 veh-h). Person delay at the central occupancy: 127.5 person-h less (95% CI -139.5 to -115.6 person-h).
- **Costs that those four measures do not show.** (b) Bus lane extended over the corridor: car time through the four-lane section 8.4 s more (95% CI +3.8 to +13.1 s); car delay on the modelled roads 4.66 veh-h more (95% CI +0.67 to +8.64 veh-h). (c) Transit signal priority: car time through the four-lane section 7.2 s more (95% CI +1.0 to +13.3 s); spread (SD) of bus corridor time 15.8 s more (95% CI +4.7 to +27.0 s).
- **Most of the general-traffic delay is a queue outside the modelled roads.** In the baseline only 244 of 1,341 veh-h is lost on the network's roads in the measured hour; most of the rest is cars waiting to enter, because the calibrated Woodsville Tunnel inflow is more than its entries can take. On the roads alone, removing the bus lane changes general-traffic delay by -2.2 [-6.2, +1.8] veh-h, against -111.4 [-119.6, -103.3] veh-h with the queue: the person-hours it appears to save are almost all in that queue, whose size follows from the assumed inflow.

Intervals are 95% t-intervals of the seed-by-seed differences from the baseline. "No detectable change" is about the
mean over seeds and is not proof of no effect: a few seeds with stuck traffic (see Run health) widen
the intervals. Read the numbers as a comparison
between schemes inside one calibrated model, not as forecasts: the calibration and its limits are set out below.

## Choosing the corridor

Input: the screen's committed outputs at commit `afe1a35fc3b56e6cc36a5c9f71f5e9846de87b0c` of
[https://github.com/LUOaini1213/sg-bus-network-monitor](https://github.com/LUOaini1213/sg-bus-network-monitor), read from GitHub at its default-branch HEAD (files and hashes
in [`data/monitor/manifest.json`](data/monitor/manifest.json)). The screen covers
3,378 stop-to-stop bus links on 6 weekday mornings
(2026-10-16 to 2026-10-23). It scores each link by scheduled bus-hours lost per hour:
AM-peak buses per hour times kilometres times the difference between the inverse AM speed and the inverse night
speed, with speeds from LTA traffic speed bands.

A scheme acts on a stretch of road rather than on one stop-to-stop link, so links are first joined into corridors
([`src/sgbp/corridor.py`](src/sgbp/corridor.py); rule in [`config/corridor_rule.json`](config/corridor_rule.json),
set before the corridor ranking was first computed):

- A corridor is a chain of consecutive screened links leaving stops on the same road, following the onward link with
  the most buses, up to 2.0 km; it ends where speed-band coverage ends.
- Its score is the sum of its links' bus-hours lost per hour; the top 10 corridors that share no link
  are kept.
- The same corridors are scored on each morning separately and ranked among themselves.
- A corridor is stable if it is in the top 3 on at least 5 of the
  6 mornings, and usable if its length-weighted speed-band match ratio is at least
  0.75. The chosen corridor is the highest-scoring stable, usable one.

| Rank | Road | From | To | km | Bus-h lost / h | Daily ranks (10-16, 10-19, 10-20, 10-21, 10-22, 10-23) | Stable | Match |
|---|---|---|---|---|---|---|---|---|
| 1 | Bendemeer Rd | MOM Svcs Ctr | Hoa Nam Bldg | 1.8 | 1.46 | 1 1 2 1 1 1 | yes | 0.89 |
| 2 | Yio Chu Kang Rd | Blk 988B | Aft Phillips Ave | 2.0 | 1.07 | 2 6 1 2 2 2 | yes | 0.88 |
| 3 | Queensway | Queenstown Polyclinic | Alexandra Ctrl | 1.8 | 0.99 | 6 2 8 3 3 10 | no | 0.72 |
| 4 | Tampines Ave 7 | Blk 423 | Blk 149A | 1.9 | 0.96 | 10 5 5 7 5 3 | no | 0.97 |
| 5 | C'wealth Ave West | Aft Clementi Fire Stn | Sch of Science & Tech | 1.9 | 0.95 | 8 8 3 4 6 5 | no | 0.90 |
| 6 | Jurong East Ave 1 | Blk 239 | Opp Jurong Polyclinic | 1.8 | 0.94 | 5 4 6 6 7 4 | no | 0.93 |
| 7 | Yishun Ave 2 | Blk 220 | Opp Khatib Stn | 1.9 | 0.91 | 4 7 10 9 4 8 | no | 0.93 |
| 8 | Orchard Rd | Orchard Stn/Lucky Plaza | Bencoolen Stn Exit B | 1.9 | 0.88 | 9 3 4 5 8 7 | no | 0.93 |
| 9 | S'goon Rd | Aft Farrer Pk Stn Exit G | Aft Moonstone Lane | 2.0 | 0.88 | 3 9 9 10 9 6 | no | 0.97 |
| 10 | Ang Mo Kio Ave 5 | Opp Ang Mo Kio Linear Pk | Blk 538 | 2.0 | 0.84 | 7 10 7 8 10 9 | no | 0.99 |

Bendemeer Road scores 1.46 bus-hours lost per hour over
1.8 km and is first or second among the corridors on every morning (daily ranks
1, 1, 2, 1, 1, 1); its links rank 315, 27, 9, 14, 73 on the link
screen. The other stable corridor: Yio Chu Kang Rd. Below the top two the order moves a lot
between mornings: the median pairwise Kendall's tau of the corridor scores is
0.29, against
0.80 for all links in the monitor. Single links that the monitor
lists among each morning's worst (`mornings_in_daily_top20` equal to the number of mornings), such as
Jln Eunos (screen rank 1),
are short hotspots rather than corridors; they are listed in
[`outputs/corridor/choice.json`](outputs/corridor/choice.json).

## The corridor as it is

![Study corridor](docs/figures/corridor_map.png)

- **Road.** A dual carriageway with 4 southbound lanes over
  77% of its length: 1682 m of road sections,
  1550 m between the first stop, MOM Services Centre (60179), and the last, Hoa Nam Building
  on Jalan Besar (07329).
  The network comes from OpenStreetMap (`osm_base` 2026-11-08), built with SUMO netconvert for
  left-hand traffic: 429 edges and 46 signals in the study area.
- **Signals on the corridor.** 2 junction signals (Boon Keng Road and Lavender Street) and
  4 signalised pedestrian crossings, which OSM tags `crossing=traffic_signals`
  (21 such mid-block crossings in the study area).
- **Buses.** 48 service-directions run in the model. AM-peak buses per hour per service are
  recovered from the monitor's per-link totals by non-negative least squares (largest error on a study-area link:
  0.07 buses/h). The corridor carries up to
  73 scheduled buses per hour.
- **Existing bus lane.** LTA's Lane Marking layer (data.gov.sg, last updated 2026-10-06) shows a
  continuous yellow bus-lane line (code L) on 369 m of the southbound kerb lane and
  dashed breaks (A1) on 448 m. Yellow means a part-day lane:
  Mon-Fri 07:30-09:30 and 17:00-20:00; not on Saturdays, Sundays or public holidays ([LTA](https://www.lta.gov.sg/content/ltagov/en/who_we_are/our_work/public_transport_system/bus/bus_priority_schemes.html)). The simulated morning is inside those
  hours, so the baseline runs with the lane in force. OpenStreetMap does not map this lane.

## Schemes

All schemes share the network geometry, demand, buses and signal plans; each changes one thing. The plans below are
the scheme-design deliverable: lane allocation, length, hours, junctions and stops.

| Scheme | What changes | Kerb lane bus-only |
|---|---|---|
| Counterfactual | the existing bus lane removed (not a proposal; shows what the lane does) | none |
| Baseline | the road as marked today | 369 m |
| (b) Bus lane extended | kerb lane bus-only wherever the carriageway has at least 4 lanes, from the first such section to the Lavender Street stop line, with 30 m dashed breaks before every left turn | 1183 m |
| (c) Transit signal priority | at Boon Keng Road and Lavender Street: green extension of up to 15 s, or an early end to a conflicting green after 8 s, for buses within 150 m; one request per cycle; none at pedestrian crossings | as baseline |
| (b)+(c) | both | 1183 m |
| (d) Queue jump | at Lavender Street: buses alone may go straight from the kerb lane, which is otherwise a left-turn lane, and get a 6 s head start before the southbound green (cycle 126 s) | as baseline |

Bus lane hours follow LTA's part-day lanes (Mon-Fri 07:30-09:30 and 17:00-20:00; not on Saturdays, Sundays or public holidays); a full-day lane
(Mon-Sat 07:30-23:00; not on Sundays or public holidays) would not change the simulated morning. During operating hours only buses,
cyclists and emergency vehicles may use the lane, and drivers who need to turn may use its dashed part
([LTA, Bus Priority Schemes, updated 29 April 2026](https://www.lta.gov.sg/content/ltagov/en/who_we_are/our_work/public_transport_system/bus/bus_priority_schemes.html)). LTA
describes its signal priority as giving buses a head start; scheme (d) takes that form.

![Baseline](docs/figures/scheme_baseline.png)
![Extended bus lane](docs/figures/scheme_bus_lane_extended.png)
![Transit signal priority](docs/figures/scheme_tsp.png)
![Queue jump](docs/figures/scheme_queue_jump.png)

The counterfactual and the combined scheme are drawn in [`docs/figures/`](docs/figures/).

## Results

Each seed has the same cars, departure times, buses and dwell times in every scheme, so schemes are compared seed by
seed. Bus corridor time runs from leaving stop 60179 to arriving at stop
07329, dwell at the stops in between included, for services that serve all of the
corridor's stops. Each cell gives the mean over 20 seeds and, below it, the paired difference from
the baseline with its 95% CI.

| Metric | Counterfactual: no bus lane | Baseline: existing part-day bus lane (LTA markings) | (b) Bus lane extended over the corridor | (c) Transit signal priority | (b)+(c) Extended bus lane with TSP | (d) Queue jump with bus head start at the worst junction |
|---|---|---|---|---|---|---|
| Bus corridor time, mean (s) | 310.8<br>+17.9 [+7.7, +28.1] | 292.9 | 300.7<br>+7.9 [-1.6, +17.4] | 290.2<br>-2.7 [-10.4, +5.0] | 282.8<br>-10.1 [-24.0, +3.8] | 307.1<br>+14.2 [+5.1, +23.3] |
| Bus corridor time, P90 (s) | 369.5<br>+35.5 [+3.7, +67.3] | 334.0 | 358.5<br>+24.5 [-13.1, +62.0] | 335.5<br>+1.4 [-14.8, +17.7] | 337.5<br>+3.5 [-47.3, +54.3] | 360.2<br>+26.2 [-5.9, +58.2] |
| Bus corridor time, SD (s) | 43.1<br>+8.5 [-5.7, +22.7] | 34.6 | 47.9<br>+13.3 [-1.9, +28.6] | 50.4<br>+15.8 [+4.7, +27.0] | 40.5<br>+5.9 [-15.0, +26.8] | 45.4<br>+10.8 [-1.9, +23.4] |
| Car time through the four-lane section, mean (s) | 166.5<br>+0.6 [-4.9, +6.2] | 165.9 | 174.3<br>+8.4 [+3.8, +13.1] | 173.1<br>+7.2 [+1.0, +13.3] | 170.9<br>+5.0 [-2.4, +12.3] | 202.3<br>+36.4 [+28.8, +44.0] |
| General traffic delay, network (veh-h) | 1,229.8<br>-111.4 [-119.6, -103.3] | 1,341.2 | 1,343.2<br>+2.0 [-4.8, +8.8] | 1,343.9<br>+2.7 [-6.2, +11.6] | 1,340.2<br>-1.0 [-9.9, +7.9] | 1,363.4<br>+22.2 [+15.5, +28.8] |
| Car delay on the network's roads in the measured hour, queue to enter left out (veh-h) | 242.2<br>-2.2 [-6.2, +1.8] | 244.4 | 249.1<br>+4.7 [+0.7, +8.6] | 248.3<br>+3.9 [-0.8, +8.5] | 245.5<br>+1.1 [-4.5, +6.7] | 274.5<br>+30.1 [+24.0, +36.2] |
| Car delay on side-road approaches (veh-h) | 11.38<br>-0.25 [-0.40, -0.10] | 11.63 | 10.29<br>-1.34 [-1.49, -1.19] | 12.51<br>+0.87 [+0.54, +1.21] | 11.59<br>-0.04 [-0.57, +0.48] | 13.31<br>+1.68 [+1.47, +1.89] |
| Bus delay, all modelled buses (veh-h) | 13.12<br>+0.43 [+0.21, +0.66] | 12.69 | 12.71<br>+0.03 [-0.16, +0.21] | 12.83<br>+0.14 [-0.04, +0.31] | 12.52<br>-0.17 [-0.46, +0.11] | 13.30<br>+0.61 [+0.39, +0.82] |
| Person delay at central occupancy (person-h) | 2,124<br>-128 [-139, -116] | 2,251 | 2,255<br>+4 [-9, +16] | 2,260<br>+9 [-3, +21] | 2,243<br>-8 [-24, +7] | 2,304<br>+53 [+43, +63] |

Files: per seed [`outputs/results/per_seed.csv`](outputs/results/per_seed.csv); summary
[`outputs/results/summary.json`](outputs/results/summary.json). Baseline buses take
293 s on average, 19.1 km/h with dwell.

![Paired differences](docs/figures/results_paired_differences.png)

**Where buses lose time.** Delay beyond free-flow running, excluding dwell, by corridor edge
([`outputs/results/bus_edge_delay.csv`](outputs/results/bus_edge_delay.csv)), and in the last
150 m before each signal in the baseline
([`outputs/results/junction_bus_delay.csv`](outputs/results/junction_bus_delay.csv)):

| Signal | Kind | Stop line (m along corridor) | Buses | Mean bus delay in last 150 m (s) | P90 (s) |
|---|---|---|---|---|---|
| signalised crossing at 370 m | midblock | 369 | 1358 | 17.5 | 29.3 |
| signalised crossing at 700 m | midblock | 700 | 1358 | 19.0 | 30.7 |
| signalised crossing at 950 m | midblock | 955 | 1358 | 23.9 | 30.9 |
| Boon Keng Road | junction | 1176 | 1358 | 13.3 | 26.3 |
| signalised crossing at 1330 m | midblock | 1326 | 1095 | 10.3 | 22.0 |
| Lavender Street | junction | 1518 | 1471 | 22.1 | 42.5 |

![Bus delay profile](docs/figures/bus_delay_profile.png)

**Side effects.** Queues on the side-road approaches to the two junctions, from lane-area detectors that cover each
approach back from its stop line for about 300 m (whole road sections; lengths in the
table; [`outputs/results/side_roads.csv`](outputs/results/side_roads.csv)):

| Scheme | Approach | Approach length (m) | Mean queue (m) | P95 queue (m) | Minutes with queue >= 90% of approach |
|---|---|---|---|---|---|
| Baseline: existing part-day bus lane (LTA markings) | Boon Keng Road (NW-bound) | 441 | 49.5 | 86.3 | 0.0% |
| Baseline: existing part-day bus lane (LTA markings) | Boon Keng Road (SE-bound) | 242 | 16.5 | 38.8 | 0.0% |
| Baseline: existing part-day bus lane (LTA markings) | Lavender Street (NW-bound) | 343 | 29.3 | 52.3 | 0.0% |
| Baseline: existing part-day bus lane (LTA markings) | Lavender Street (SE-bound) | 204 | 27.0 | 46.5 | 0.0% |
| (b) Bus lane extended over the corridor | Boon Keng Road (NW-bound) | 441 | 39.6 | 71.1 | 0.0% |
| (b) Bus lane extended over the corridor | Boon Keng Road (SE-bound) | 242 | 16.3 | 40.2 | 0.0% |
| (b) Bus lane extended over the corridor | Lavender Street (NW-bound) | 343 | 29.6 | 52.0 | 0.0% |
| (b) Bus lane extended over the corridor | Lavender Street (SE-bound) | 204 | 27.4 | 46.4 | 0.0% |
| (b)+(c) Extended bus lane with TSP | Boon Keng Road (NW-bound) | 441 | 38.8 | 70.5 | 0.0% |
| (b)+(c) Extended bus lane with TSP | Boon Keng Road (SE-bound) | 242 | 13.2 | 35.0 | 0.0% |
| (b)+(c) Extended bus lane with TSP | Lavender Street (NW-bound) | 343 | 30.8 | 52.9 | 0.0% |
| (b)+(c) Extended bus lane with TSP | Lavender Street (SE-bound) | 204 | 30.0 | 52.6 | 0.0% |
| Counterfactual: no bus lane | Boon Keng Road (NW-bound) | 441 | 47.2 | 84.0 | 0.0% |
| Counterfactual: no bus lane | Boon Keng Road (SE-bound) | 242 | 15.9 | 38.3 | 0.0% |
| Counterfactual: no bus lane | Lavender Street (NW-bound) | 343 | 30.0 | 52.5 | 0.0% |
| Counterfactual: no bus lane | Lavender Street (SE-bound) | 204 | 27.2 | 46.5 | 0.0% |
| (d) Queue jump with bus head start at the worst junction | Boon Keng Road (NW-bound) | 441 | 43.1 | 81.3 | 0.0% |
| (d) Queue jump with bus head start at the worst junction | Boon Keng Road (SE-bound) | 242 | 15.5 | 38.3 | 0.0% |
| (d) Queue jump with bus head start at the worst junction | Lavender Street (NW-bound) | 343 | 30.5 | 54.7 | 0.0% |
| (d) Queue jump with bus head start at the worst junction | Lavender Street (SE-bound) | 204 | 31.7 | 52.6 | 0.0% |
| (c) Transit signal priority | Boon Keng Road (NW-bound) | 441 | 45.2 | 86.0 | 0.0% |
| (c) Transit signal priority | Boon Keng Road (SE-bound) | 242 | 13.4 | 36.0 | 0.0% |
| (c) Transit signal priority | Lavender Street (NW-bound) | 343 | 30.7 | 53.1 | 0.0% |
| (c) Transit signal priority | Lavender Street (SE-bound) | 204 | 29.6 | 51.4 | 0.0% |

**Person delay.** Bus and car delay (vehicle-hours over all modelled trips that start in the measured hour), weighted
by occupancy. No official Singapore car-occupancy figure was found, so the table uses a range. For buses, a
Ministry of Transport written reply gives peak loads as a share of capacity without stating the capacity per bus
([MOT, 5 July 2022](https://www.mot.gov.sg/news/details/written-reply-to-parliamentary-question-on-average-passenger-load-on-trunk-and-feeder-bus-services-during-peak-hours)), so passengers per bus are a range too. The
break-even column is the bus load at which a scheme's change in person delay is zero
([`outputs/results/person_delay_sensitivity.csv`](outputs/results/person_delay_sensitivity.csv)).

| Scheme | Change at 20 per bus (person-h) [95% CI] | Change at 40 per bus (person-h) [95% CI] | Change at 60 per bus (person-h) [95% CI] | Break-even per bus, 1 per car | Break-even per bus, 1.3 per car | Break-even per bus, 1.6 per car |
|---|---|---|---|---|---|---|
| Counterfactual: no bus lane | -136.2 [-146.6, -125.8] | -127.5 [-139.5, -115.6] | -118.9 [-133.6, -104.2] | 257.4 | 334.7 | 411.9 |
| (b) Bus lane extended over the corridor | +3.1 [-7.1, +13.4] | +3.6 [-9.0, +16.3] | +4.2 [-11.4, +19.7] | none (no trade-off) | none (no trade-off) | none (no trade-off) |
| (c) Transit signal priority | +6.3 [-5.1, +17.6] | +9.0 [-3.1, +21.2] | +11.8 [-2.0, +25.6] | none (no trade-off) | none (no trade-off) | none (no trade-off) |
| (b)+(c) Extended bus lane with TSP | -4.8 [-17.1, +7.6] | -8.2 [-23.6, +7.2] | -11.7 [-31.4, +8.1] | none (no trade-off) | none (no trade-off) | none (no trade-off) |
| (d) Queue jump with bus head start at the worst junction | +41.0 [+32.7, +49.2] | +53.1 [+43.2, +63.0] | +65.3 [+52.4, +78.2] | none (no trade-off) | none (no trade-off) | none (no trade-off) |

**Run health.** Over all evaluation runs: 119 teleports (SUMO removing a stuck vehicle),
27822 cars that never entered the network (charged a lower-bound delay up to the
end of the run) and 25 corridor buses that missed a planned corridor stop: re-running those runs shows
every one missed stop 60119, just before a signalised crossing
([`outputs/results/buses_missing_a_stop.csv`](outputs/results/buses_missing_a_stop.csv), from
[`scripts/missed_stops.py`](scripts/missed_stops.py)). The bus corridor times leave out 11 of them that
serve the whole corridor and did reach its last stop, all slow (Counterfactual: no bus lane: 1; Baseline: existing part-day bus lane (LTA markings): 1; (b) Bus lane extended over the corridor: 4; (c) Transit signal priority: 3; (b)+(c) Extended bus lane with TSP: 1; (d) Queue jump with bus head start at the worst junction: 1; the baseline mean rests on
855 buses). Putting their times back changes no conclusion. The differences in mean bus corridor
time (s) become: Counterfactual: no bus lane: +18.0 [+7.4, +28.5]; (b) Bus lane extended over the corridor: +8.7 [-0.6, +17.9]; (c) Transit signal priority: -2.1 [-10.0, +5.8]; (b)+(c) Extended bus lane with TSP: -9.8 [-24.5, +4.8]; (d) Queue jump with bus head start at the worst junction: +14.3 [+4.7, +23.9].

## Calibration

There are no public traffic counts for these roads, so general traffic is a synthetic origin-destination pattern
between the network's boundary roads with three free rates: veh/h per lane on major and on minor boundary roads, and
the total inflow to Bendemeer Road's through carriageway from Woodsville Tunnel, which feeds the corridor's four-lane
section. They were fitted on a grid ([`config/calibration.json`](config/calibration.json), 2
seeds per point) to the screen's own AM speeds on every screened link with both stops in the model:
27 links, 5 of them on the corridor. Simulated speed is the car space-mean
speed over the same stop-to-stop path in the measured hour.

- Chosen: 80 veh/h per lane (major), 70
  veh/h per lane (minor) and 4,250 veh/h from Woodsville Tunnel; about
  9,051 car trips per run.
- All 27 links: RMSE 10.4 km/h, MAE 9.1 km/h, bias
  -2.9 km/h, correlation 0.50; 15% of
  links inside their observed range over the 6 mornings.
- The 5 corridor links: RMSE 6.6 km/h, bias
  +2.1 km/h.
- The chosen point lies on the edge of the grid, so a better fit may exist outside it; the grid was not extended. The runner-up (110 / 70 / 4,250) has an RMSE of 10.6 km/h, so the fit is flat around the optimum and the rates are weakly identified.

The model was calibrated three times and only the last design is used; all three are kept. The first, with
gap-actuated signals and no separate corridor inflow, fitted the network best but left the corridor much faster than
observed, so it understated the congestion that bus priority is meant to bypass. The second added the corridor inflow
and Webster plans and was stopped part-way: Webster's method gave Lavender Street a very short green at its junction
with Bendemeer Road, and Lavender Street links ran far slower than observed. The third adds a minimum green of
20 s on every main phase.

| Design | Signals and demand | Grid points | Best: major / minor / Woodsville feed | RMSE all (km/h) | Bias all | RMSE corridor | Bias corridor |
|---|---|---|---|---|---|---|---|
| 1 | gap-actuated signals; per-lane rates only | 24 | 120 / 60 / rate | 9.0 | +4.6 | 13.1 | +11.4 |
| 2 | Webster fixed-time plans; corridor inflow added; stopped part-way (see the text above) | 16 | 80 / 95 / 3,500 | 11.7 | -2.6 | 6.1 | +4.4 |
| 3 | as 2, plus a minimum green on main phases (used) | 36 | 80 / 70 / 4,250 | 10.4 | -2.9 | 6.6 | +2.1 |

Link by link at the chosen point ([`outputs/calibration/links_at_chosen.csv`](outputs/calibration/links_at_chosen.csv)):

| Link (stops) | Corridor | Screen rank | Observed AM km/h (daily range) | Simulated km/h (SD over seeds) | Error |
|---|---|---|---|---|---|
| 60139 to 60119 | yes | 9 | 33.0 (29.4 to 37.6) | 42.4 (1.3) | +9.4 |
| 60119 to 60099 | yes | 14 | 29.7 (27.0 to 33.3) | 22.7 (4.5) | -7.0 |
| 60159 to 60139 | yes | 27 | 30.7 (30.7 to 32.8) | 32.7 (0.2) | +2.1 |
| 60121 to 60141 |  | 39 | 33.4 (31.8 to 34.8) | 31.9 (1.2) | -1.5 |
| 60099 to 07329 | yes | 73 | 25.6 (22.4 to 32.0) | 23.0 (2.0) | -2.6 |
| 60179 to 60221 |  | 134 | 35.5 (33.5 to 37.6) | 39.9 (0.1) | +4.4 |
| 60141 to 60161 |  | 163 | 38.3 (34.5 to 39.7) | 46.6 (0.1) | +8.3 |
| 60039 to 60029 |  | 174 | 40.6 (37.4 to 42.5) | 45.3 (0.0) | +4.8 |
| 60101 to 60121 |  | 253 | 36.6 (34.5 to 38.8) | 21.7 (0.1) | -15.0 |
| 07221 to 60101 |  | 260 | 30.1 (29.9 to 30.9) | 26.2 (0.2) | -3.9 |
| 60179 to 60159 | yes | 315 | 36.9 (34.2 to 39.1) | 45.3 (0.0) | +8.5 |
| 60029 to 60019 |  | 319 | 32.6 (31.9 to 33.8) | 14.7 (0.8) | -17.9 |
| 60011 to 60021 |  | 337 | 35.2 (32.8 to 36.9) | 22.1 (0.1) | -13.1 |
| 60021 to 60031 |  | 510 | 43.8 (41.5 to 46.6) | 32.1 (1.4) | -11.7 |
| 60161 to 60181 |  | 514 | 35.0 (31.9 to 40.0) | 42.6 (0.5) | +7.5 |
| 07369 to 07379 |  | 569 | 40.8 (36.7 to 40.8) | 54.2 (0.2) | +13.4 |
| 07359 to 07369 |  | 781 | 38.1 (35.2 to 39.8) | 46.5 (1.1) | +8.4 |
| 60051 to 60191 |  | 941 | 30.9 (29.2 to 31.1) | 18.4 (0.3) | -12.4 |
| 07361 to 07351 |  | 974 | 36.4 (35.9 to 37.7) | 20.3 (0.7) | -16.1 |
| 60199 to 60059 |  | 1428 | 29.2 (28.7 to 29.4) | 21.8 (0.7) | -7.4 |
| 07241 to 50249 |  | 1753 | 30.4 (29.7 to 31.6) | 42.8 (0.4) | +12.3 |
| 07351 to 07241 |  | 1870 | 29.7 (28.4 to 33.8) | 18.3 (0.7) | -11.4 |
| 50241 to 07249 |  | 1896 | 32.9 (31.5 to 34.9) | 25.2 (0.4) | -7.7 |
| 60191 to 50341 |  | 2091 | 25.6 (24.8 to 28.0) | 29.7 (0.5) | +4.1 |
| 50349 to 60199 |  | 2402 | 20.5 (17.3 to 22.4) | 12.8 (1.0) | -7.7 |
| 07249 to 07359 |  | 2671 | 40.3 (38.0 to 41.9) | 17.0 (0.5) | -23.3 |
| 07329 to 07319 |  | 3251 | 39.4 (33.4 to 41.5) | 36.4 (0.6) | -3.1 |

![Calibration](docs/figures/calibration.png)

Limits: speeds do not identify the origin-destination pattern, so other demand patterns could fit as well; speed
bands are bands, not measurements, and the monitor uses their midpoints; the signal plans are assumptions (see
Method); and the fit is to the medians of 6 mornings, not to any one morning.

## Method

- **Network** ([`src/sgbp/network.py`](src/sgbp/network.py)): netconvert on the committed OSM extract, left-hand
  traffic, OSM turn lanes, expressway main carriageways removed, and cropped just north of the corridor's upstream
  junction: in trial runs the Jalan Toa Payoh / MacPherson Road junction cluster produced the model's teleports.
- **Signals** ([`src/sgbp/signals.py`](src/sgbp/signals.py)): no LTA timings are public. Junctions run fixed-time
  plans with a common 120 s cycle and green splits by Webster's method for the modelled
  demand (SUMO's `tlsCycleAdaptation.py`), the same plans in every scheme. LTA's GLIDE system adjusts green time to
  demand and coordinates corridors ([LTA, 12 March 2026](https://www.lta.gov.sg/content/ltagov/en/newsroom/2026/3/media-replies/traffic-data-used-to-optimise-network-flow-while-prioritising-sa.html)); this is a demand-based
  stand-in without coordination. Pedestrian crossings get 20 s of red in a
  120 s cycle, assumed called every cycle.
- **Buses** ([`src/sgbp/buses.py`](src/sgbp/buses.py), [`src/sgbp/demand.py`](src/sgbp/demand.py)): routes from
  DataMall Bus Routes, frequencies as above, regular headways with a random phase and jitter, kerbside stops. Dwell
  is 6 s plus 2.5 s per boarding, with
  boardings per bus drawn from a Poisson distribution around the AM-peak boardings in the monitor's tap-in profile
  (`outputs/stop_profile_2026-08.csv`); both constants are assumptions.
- **Evaluation** ([`src/sgbp/evaluate.py`](src/sgbp/evaluate.py)): Simulated time 0 = 07:30. Warm-up 07:30-07:45; measurement 07:45-08:45 (inside the screen's 07:30-09:30 AM window); demand held constant; the run continues until 09:05 so that measured buses can finish. Bus corridor times give
  a mean, P90 and SD per seed; schemes are compared by paired differences across 20 seeds with
  t-intervals ([`src/sgbp/metrics.py`](src/sgbp/metrics.py)). Raw SUMO outputs are reduced to small summaries
  ([`src/sgbp/summary.py`](src/sgbp/summary.py)) and are not committed.

## Human factors and road design notes

- **Lane widths.** LTA's Code of Practice for street works related to developments sets
  3.5 m for kerb-side lanes and 3.2 m
  for inner lanes in new road reserves ([LTA Code of Practice](https://www.lta.gov.sg/content/dam/ltagov/industry_innovations/industry_matters/development_construction_resources/Street_Work_Proposals/codes_of_practice/RT-COP_V2.0_April_2019.pdf); pages in
  [`config/rules.json`](config/rules.json)). A bus lane reuses the existing kerb lane, so the schemes change its use,
  not the cross-section; the existing lane widths were not surveyed, and SUMO's default lane width does not affect
  the results.
- **Stops and signals.** Opp Boon Keng Stn (stop 60119) sits
  29 m before a signalised crossing, and
  Bef Lavender St (stop 60099)
  168 m before the Lavender Street
  stop line ([`outputs/network/corridor_stops_signals.csv`](outputs/network/corridor_stops_signals.csv)). A bus that
  dwells just before a stop line can miss the green it would have used, and green extension cannot help a bus that
  is still dwelling. No LTA standard for the distance between a stop and a junction was found in the documents used
  here.
- **Turning traffic.** Left-turning drivers have to cross into the kerb lane. LTA lets them use the dashed part of a
  bus lane, so every bus-only stretch in scheme (b) ends 30 m
  before a left turn; the tests check that no bus-only kerb lane ends in a left-turn movement.
- **Sightlines.** The same Code of Practice asks for intersection sight distance at accesses and for accesses to be
  kept away from junctions, bus stops and pedestrian crossings. The model has no driveways, so it says nothing about
  sightlines; a scheme that sends turning traffic across the kerb lane at breaks needs that check on site.
- **Head start.** In scheme (d) the kerb lane moves while the next lane still shows red. LTA uses this form of
  priority; signal visibility and lane discipline at the stop line are on-site questions the model cannot answer.

## Limitations

- One corridor, one direction and one morning hour of constant demand. No route choice or mode shift: traffic does
  not divert when a scheme slows it, and no one switches to the bus.
- The demand pattern is synthetic and fitted to speeds only; the signal plans are assumptions, not GLIDE.
- At the chosen calibration point the Woodsville Tunnel inflow is more than its boundary entries can take: in the
  baseline about 257 cars per run never enter the network (charged a lower-bound
  97 veh-h), and many more enter late. The delay on the modelled roads in the measured hour is
  244 veh-h, 18% of the 1,341 veh-h of general-traffic delay. Differences in
  general-traffic and person delay between schemes can therefore be mostly differences in that boundary queue, as
  they are for the counterfactual.
- Only scheme (d) changes the cycle at its junction (126 s against 120 s at the other signals), so that
  signal drifts against its neighbours. Its result mixes the head start with that drift; they were not tested apart.
- One demand level, 20 seeds per scheme and a single measured hour; no sensitivity runs on the
  signal cycle, dwell constants or demand pattern were made, to keep the batches short.
- Dwell parameters are assumptions; alightings are not modelled; stops are on the kerb lane, not in bays, so a
  dwelling bus blocks that lane.
- The bus lane extent comes from lane markings, which may lag the road; enforcement and illegal use of the lane are
  not modelled.
- Off the corridor, roads that have bus lanes (for example Serangoon Road and Jalan Besar) are modelled without them.
- Lane use at stop lines comes from OpenStreetMap turn-lane tags where they exist and from netconvert's defaults
  elsewhere; it was not checked against the road. This matters most for the queue jump, which rests on the modelled
  kerb lane at Lavender Street.
- The screen ranks corridors by general-traffic speed. In this model the existing lane saves buses 17.9 s on average (removing it costs 7.7 to 28.1 s), so on corridors with bus lanes the screen's bus-hours may overstate what buses lose.

## Run it

```bash
python -m venv .venv && source .venv/Scripts/activate   # Python 3.11; on Linux or macOS: source .venv/bin/activate
pip install -r requirements.txt                         # includes SUMO 1.24.0 (eclipse-sumo wheel)
export PYTHONPATH=src                                   # PowerShell: $env:PYTHONPATH = "src"
python -m sgbp                                          # offline: corridor, network, calibration, evaluation, figures, README
python -m pytest -q                                     # all tests; -m "not sumo" skips the ones that run SUMO
python scripts/mutate.py                                # mutation test of the test suite
# refresh the inputs (needs network access):
python -m sgbp.monitor fetch && python -m sgbp.fetch_osm && python -m sgbp.lane_markings
```

The full pipeline takes a few hours on a laptop, most of it the calibration grid and the evaluation runs.

## Tests

105 tests, 11 of which rebuild the networks with SUMO and run short
simulations; 105 passed at the last run ([`outputs/qa/tests.json`](outputs/qa/tests.json)).

The suite was mutation-tested with [`scripts/mutate.py`](scripts/mutate.py), which plants one deliberate bug at a time
in the metrics, corridor rule, run summaries, demand, signal plans, scheme builders, calibration and report code and
checks that a test fails. First run: 51 of 52 bugs
caught ([`outputs/qa/mutation_first_run.json`](outputs/qa/mutation_first_run.json)). After adding tests for the
survivors: 56 of 56 ([`outputs/qa/mutation.json`](outputs/qa/mutation.json)).
No mutant survives the final run.

GitHub Actions runs the tests on the committed data without downloading any
([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) and runs only short simulations: the calibration grid and the
evaluation runs are not repeated there.

## Sources and licences

Every external input, rule and reference, with retrieval dates: [`docs/sources.md`](docs/sources.md). Code: MIT
([`LICENSE`](LICENSE)); data keeps its own licence
([`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)). Map data (c) OpenStreetMap contributors, ODbL. Contains information from LTA DataMall and from
LTA Lane Marking (GEOJSON) on data.gov.sg, made available under the terms of the Singapore Open Data Licence; this
study does not imply LTA's endorsement.
