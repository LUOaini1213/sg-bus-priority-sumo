# Bus priority on Bendemeer Road: from a screen to a simulated scheme

> **Personal project on open data. This is a simulation study, not an LTA scheme, study, proposal or
> recommendation, and it is not affiliated with or endorsed by LTA.** The simulation is calibrated against one thing
> only: LTA DataMall traffic speed bands on {{ cal.targets }} road links over {{ choice.mornings | len }} mornings
> (RMSE {{ cal.rmse_kmh | .1f }} km/h). No traffic counts, signal timings or measured bus travel times stand behind it.

My [bus-priority screen]({{ monitor.repository }}) ranks Singapore's bus corridors by how much time buses would lose
to slow general traffic in the morning peak. This repository takes the corridor that ranks highest and most
consistently, **Bendemeer Road southbound from MOM Services Centre to Jalan Besar**, and carries it through the next
step: a scheme design and a SUMO microsimulation of the morning peak, comparing a longer bus lane, transit signal
priority and a queue jump with the road as it is, over {{ res.seeds | len }} paired random seeds.

## What came out

{{ summary_line }}

{{ findings }}

Intervals are 95% t-intervals of the seed-by-seed differences from the baseline. "No detectable change" is about the
mean over seeds and is not proof of no effect: a few seeds with stuck traffic (see Run health) widen
the intervals. Read the numbers as a comparison
between schemes inside one calibrated model, not as forecasts: the calibration and its limits are set out below.

## Choosing the corridor

Input: the screen's committed outputs at commit `{{ monitor.commit }}` of
[{{ monitor.repository }}]({{ monitor.repository }}), read from GitHub at its default-branch HEAD (files and hashes
in [`data/monitor/manifest.json`](data/monitor/manifest.json)). The screen covers
{{ screen_meta.eligible_links | ,d }} stop-to-stop bus links on {{ choice.mornings | len }} weekday mornings
({{ choice.mornings.0 }} to {{ choice.mornings | last }}). It scores each link by scheduled bus-hours lost per hour:
AM-peak buses per hour times kilometres times the difference between the inverse AM speed and the inverse night
speed, with speeds from LTA traffic speed bands.

A scheme acts on a stretch of road rather than on one stop-to-stop link, so links are first joined into corridors
([`src/sgbp/corridor.py`](src/sgbp/corridor.py); rule in [`config/corridor_rule.json`](config/corridor_rule.json),
set before the corridor ranking was first computed):

- A corridor is a chain of consecutive screened links leaving stops on the same road, following the onward link with
  the most buses, up to {{ rule.max_km | .1f }} km; it ends where speed-band coverage ends.
- Its score is the sum of its links' bus-hours lost per hour; the top {{ rule.top_k }} corridors that share no link
  are kept.
- The same corridors are scored on each morning separately and ranked among themselves.
- A corridor is stable if it is in the top {{ rule.stable_rank }} on at least {{ rule.stable_min_mornings }} of the
  {{ choice.mornings | len }} mornings, and usable if its length-weighted speed-band match ratio is at least
  {{ rule.min_match | .2f }}. The chosen corridor is the highest-scoring stable, usable one.

{{ table:corridors }}

Bendemeer Road scores {{ choice.chosen.score_bus_h_lost_per_h | .2f }} bus-hours lost per hour over
{{ choice.chosen.km | .1f }} km and is first or second among the corridors on every morning (daily ranks
{{ choice.chosen.daily_ranks | join }}); its links rank {{ choice.chosen.link_screen_ranks | join }} on the link
screen. The other stable corridor: {{ derived.stable_alternatives }}. Below the top two the order moves a lot
between mornings: the median pairwise Kendall's tau of the corridor scores is
{{ choice.median_pairwise_kendall_tau_corridor_scores | .2f }}, against
{{ stability.median_pairwise_kendall_tau | .2f }} for all links in the monitor. Single links that the monitor
lists among each morning's worst (`mornings_in_daily_top20` equal to the number of mornings), such as
{{ choice.link_level_stable_seeds.0.from_RoadName }} (screen rank {{ choice.link_level_stable_seeds.0.screen_rank }}),
are short hotspots rather than corridors; they are listed in
[`outputs/corridor/choice.json`](outputs/corridor/choice.json).

## The corridor as it is

![Study corridor](docs/figures/corridor_map.png)

- **Road.** A dual carriageway with {{ derived.typical_lanes }} southbound lanes over
  {{ derived.typical_lanes_share | pct0 }} of its length: {{ lane.corridor_length_m | .0f }} m of road sections,
  {{ derived.stop_to_stop_m | .0f }} m between the first stop, MOM Services Centre ({{ choice.chosen.stops.0 }}), and the last, Hoa Nam Building
  on Jalan Besar ({{ choice.chosen.stops | last }}).
  The network comes from OpenStreetMap (`osm_base` {{ osm.osm_base | date }}), built with SUMO netconvert for
  left-hand traffic: {{ net.edges }} edges and {{ net.traffic_lights }} signals in the study area.
- **Signals on the corridor.** {{ derived.n_junctions }} junction signals ({{ derived.junction_names }}) and
  {{ derived.n_crossings }} signalised pedestrian crossings, which OSM tags `crossing=traffic_signals`
  ({{ net.midblock_crossings_retagged }} such mid-block crossings in the study area).
- **Buses.** {{ bus.services_modelled }} service-directions run in the model. AM-peak buses per hour per service are
  recovered from the monitor's per-link totals by non-negative least squares (largest error on a study-area link:
  {{ bus.frequency_fit.max_abs_err_bph_study_area | .2f }} buses/h). The corridor carries up to
  {{ derived.max_corridor_bph | .0f }} scheduled buses per hour.
- **Existing bus lane.** LTA's Lane Marking layer (data.gov.sg, last updated {{ lta.last_updated_at | date }}) shows a
  continuous yellow bus-lane line (code L) on {{ lane.existing_bus_lane_m | .0f }} m of the southbound kerb lane and
  dashed breaks (A1) on {{ lane.existing_dashed_breaks_A1_m | .0f }} m. Yellow means a part-day lane:
  {{ rules.bus_lanes.part_day_hours }} ([LTA]({{ rules.bus_lanes.url }})). The simulated morning is inside those
  hours, so the baseline runs with the lane in force. OpenStreetMap does not map this lane.

## Schemes

All schemes share the network geometry, demand, buses and signal plans; each changes one thing. The plans below are
the scheme-design deliverable: lane allocation, length, hours, junctions and stops.

| Scheme | What changes | Kerb lane bus-only |
|---|---|---|
| Counterfactual | the existing bus lane removed (not a proposal; shows what the lane does) | none |
| Baseline | the road as marked today | {{ lane.existing_bus_lane_m | .0f }} m |
| (b) Bus lane extended | kerb lane bus-only wherever the carriageway has at least {{ sch.extended_bus_lane.min_lanes }} lanes, from the first such section to the {{ derived.last_junction }} stop line, with {{ sch.extended_bus_lane.break_before_left_turn_m | .0f }} m dashed breaks before every left turn | {{ lane.extended_bus_lane_m | .0f }} m |
| (c) Transit signal priority | at {{ derived.junction_names }}: green extension of up to {{ sch.tsp.max_extension_s }} s, or an early end to a conflicting green after {{ sch.tsp.min_green_s }} s, for buses within {{ sch.tsp.detect_m | .0f }} m; one request per cycle; none at pedestrian crossings | as baseline |
| (b)+(c) | both | {{ lane.extended_bus_lane_m | .0f }} m |
| (d) Queue jump | at {{ res.queue_jump_junction.name }}: {{ derived.queue_jump_desc }} | as baseline |

Bus lane hours follow LTA's part-day lanes ({{ rules.bus_lanes.part_day_hours }}); a full-day lane
({{ rules.bus_lanes.full_day_hours }}) would not change the simulated morning. During operating hours only buses,
cyclists and emergency vehicles may use the lane, and drivers who need to turn may use its dashed part
([LTA, Bus Priority Schemes, updated {{ rules.bus_lanes.page_last_updated }}]({{ rules.bus_lanes.url }})). LTA
describes its signal priority as giving buses a head start; scheme (d) takes that form.

![Baseline](docs/figures/scheme_baseline.png)
![Extended bus lane](docs/figures/scheme_bus_lane_extended.png)
![Transit signal priority](docs/figures/scheme_tsp.png)
![Queue jump](docs/figures/scheme_queue_jump.png)

The counterfactual and the combined scheme are drawn in [`docs/figures/`](docs/figures/).

## Results

Each seed has the same cars, departure times, buses and dwell times in every scheme, so schemes are compared seed by
seed. Bus corridor time runs from leaving stop {{ choice.chosen.stops.0 }} to arriving at stop
{{ choice.chosen.stops | last }}, dwell at the stops in between included, for services that serve all of the
corridor's stops. Each cell gives the mean over {{ res.seeds | len }} seeds and, below it, the paired difference from
the baseline with its 95% CI.

{{ table:results }}

Files: per seed [`outputs/results/per_seed.csv`](outputs/results/per_seed.csv); summary
[`outputs/results/summary.json`](outputs/results/summary.json). Baseline buses take
{{ res.results.baseline.bus_tt_mean_s.mean | .0f }} s on average, {{ derived.baseline_bus_kmh | .1f }} km/h with dwell.

![Paired differences](docs/figures/results_paired_differences.png)

**Where buses lose time.** Delay beyond free-flow running, excluding dwell, by corridor edge
([`outputs/results/bus_edge_delay.csv`](outputs/results/bus_edge_delay.csv)), and in the last
{{ evalcfg.approach_window_m }} m before each signal in the baseline
([`outputs/results/junction_bus_delay.csv`](outputs/results/junction_bus_delay.csv)):

{{ table:junctions }}

![Bus delay profile](docs/figures/bus_delay_profile.png)

**Side effects.** Queues on the side-road approaches to the two junctions, from lane-area detectors that cover each
approach back from its stop line for about {{ evalcfg.side_approach_m }} m (whole road sections; lengths in the
table; [`outputs/results/side_roads.csv`](outputs/results/side_roads.csv)):

{{ table:side_roads }}

**Person delay.** Bus and car delay (vehicle-hours over all modelled trips that start in the measured hour), weighted
by occupancy. No official Singapore car-occupancy figure was found, so the table uses a range. For buses, a
Ministry of Transport written reply gives peak loads as a share of capacity without stating the capacity per bus
([MOT, {{ rules.bus_load.date }}]({{ rules.bus_load.url }})), so passengers per bus are a range too. The
break-even column is the bus load at which a scheme's change in person delay is zero
([`outputs/results/person_delay_sensitivity.csv`](outputs/results/person_delay_sensitivity.csv)).

{{ table:person }}

**Run health.** Over all evaluation runs: {{ res.runs.teleports_total }} teleports (SUMO removing a stuck vehicle),
{{ res.runs.cars_not_inserted_total }} cars that never entered the network (charged a lower-bound delay up to the
end of the run) and {{ res.runs.buses_incomplete_total }} corridor buses that missed a planned corridor stop: re-running those runs shows
every one missed stop {{ derived.missed_stop_ids }}, just before a signalised crossing
([`outputs/results/buses_missing_a_stop.csv`](outputs/results/buses_missing_a_stop.csv), from
[`scripts/missed_stops.py`](scripts/missed_stops.py)). The bus corridor times leave out {{ derived.missed.n }} of them that
serve the whole corridor and did reach its last stop, all slow ({{ derived.missed.by_scheme }}; the baseline mean rests on
{{ derived.base_bus_n }} buses). Putting their times back changes no conclusion. The differences in mean bus corridor
time (s) become: {{ derived.missed.text }}.

## Calibration

There are no public traffic counts for these roads, so general traffic is a synthetic origin-destination pattern
between the network's boundary roads with three free rates: veh/h per lane on major and on minor boundary roads, and
the total inflow to Bendemeer Road's through carriageway from Woodsville Tunnel, which feeds the corridor's four-lane
section. They were fitted on a grid ([`config/calibration.json`](config/calibration.json), {{ cal.seeds | len }}
seeds per point) to the screen's own AM speeds on every screened link with both stops in the model:
{{ cal.targets }} links, {{ cal.corridor_targets }} of them on the corridor. Simulated speed is the car space-mean
speed over the same stop-to-stop path in the measured hour.

- Chosen: {{ cal.q_major_veh_per_h_per_lane | .0f }} veh/h per lane (major), {{ cal.q_minor_veh_per_h_per_lane | .0f }}
  veh/h per lane (minor) and {{ cal.q_feed_veh_per_h | ,.0f }} veh/h from Woodsville Tunnel; about
  {{ cal.car_trips_per_run_mean | ,.0f }} car trips per run.
- All {{ cal.targets }} links: RMSE {{ cal.rmse_kmh | .1f }} km/h, MAE {{ cal.mae_kmh | .1f }} km/h, bias
  {{ cal.bias_kmh | +.1f }} km/h, correlation {{ cal.corr_sim_obs | .2f }}; {{ cal.share_in_daily_range | pct0 }} of
  links inside their observed range over the {{ choice.mornings | len }} mornings.
- The {{ cal.corridor_targets }} corridor links: RMSE {{ cal.corridor_rmse_kmh | .1f }} km/h, bias
  {{ cal.corridor_bias_kmh | +.1f }} km/h.
- {{ cal_boundary }}

The model was calibrated three times and only the last design is used; all three are kept. The first, with
gap-actuated signals and no separate corridor inflow, fitted the network best but left the corridor much faster than
observed, so it understated the congestion that bus priority is meant to bypass. The second added the corridor inflow
and Webster plans and was stopped part-way: Webster's method gave Lavender Street a very short green at its junction
with Bendemeer Road, and Lavender Street links ran far slower than observed. The third adds a minimum green of
{{ asm.signals.min_main_green_s }} s on every main phase.

{{ table:designs }}

Link by link at the chosen point ([`outputs/calibration/links_at_chosen.csv`](outputs/calibration/links_at_chosen.csv)):

{{ table:calibration }}

![Calibration](docs/figures/calibration.png)

Limits: speeds do not identify the origin-destination pattern, so other demand patterns could fit as well; speed
bands are bands, not measurements, and the monitor uses their midpoints; the signal plans are assumptions (see
Method); and the fit is to the medians of {{ choice.mornings | len }} mornings, not to any one morning.

## Method

- **Network** ([`src/sgbp/network.py`](src/sgbp/network.py)): netconvert on the committed OSM extract, left-hand
  traffic, OSM turn lanes, expressway main carriageways removed, and cropped just north of the corridor's upstream
  junction: in trial runs the Jalan Toa Payoh / MacPherson Road junction cluster produced the model's teleports.
- **Signals** ([`src/sgbp/signals.py`](src/sgbp/signals.py)): no LTA timings are public. Junctions run fixed-time
  plans with a common {{ asm.signals.max_cycle_s }} s cycle and green splits by Webster's method for the modelled
  demand (SUMO's `tlsCycleAdaptation.py`), the same plans in every scheme. LTA's GLIDE system adjusts green time to
  demand and coordinates corridors ([LTA, {{ rules.signals.date }}]({{ rules.signals.url }})); this is a demand-based
  stand-in without coordination. Pedestrian crossings get {{ asm.midblock_crossing.vehicle_red_s }} s of red in a
  {{ asm.midblock_crossing.cycle_s }} s cycle, assumed called every cycle.
- **Buses** ([`src/sgbp/buses.py`](src/sgbp/buses.py), [`src/sgbp/demand.py`](src/sgbp/demand.py)): routes from
  DataMall Bus Routes, frequencies as above, regular headways with a random phase and jitter, kerbside stops. Dwell
  is {{ asm.bus.dwell_dead_time_s | .0f }} s plus {{ asm.bus.dwell_per_boarding_s | .1f }} s per boarding, with
  boardings per bus drawn from a Poisson distribution around the AM-peak boardings in the monitor's tap-in profile
  (`outputs/stop_profile_2026-08.csv`); both constants are assumptions.
- **Evaluation** ([`src/sgbp/evaluate.py`](src/sgbp/evaluate.py)): {{ asm.simulation.note }} Bus corridor times give
  a mean, P90 and SD per seed; schemes are compared by paired differences across {{ res.seeds | len }} seeds with
  t-intervals ([`src/sgbp/metrics.py`](src/sgbp/metrics.py)). Raw SUMO outputs are reduced to small summaries
  ([`src/sgbp/summary.py`](src/sgbp/summary.py)) and are not committed.

## Human factors and road design notes

- **Lane widths.** LTA's Code of Practice for street works related to developments sets
  {{ rules.lane_widths.kerb_side_lane_m | .1f }} m for kerb-side lanes and {{ rules.lane_widths.inner_lane_m | .1f }} m
  for inner lanes in new road reserves ([LTA Code of Practice]({{ rules.lane_widths.url }}); pages in
  [`config/rules.json`](config/rules.json)). A bus lane reuses the existing kerb lane, so the schemes change its use,
  not the cross-section; the existing lane widths were not surveyed, and SUMO's default lane width does not affect
  the results.
- **Stops and signals.** {{ layout.near_crossing.name }} (stop {{ layout.near_crossing.stop }}) sits
  {{ layout.near_crossing.distance_to_next_stop_line_m | .0f }} m before a signalised crossing, and
  {{ layout.near_junction.name }} (stop {{ layout.near_junction.stop }})
  {{ layout.near_junction.distance_to_next_stop_line_m | .0f }} m before the {{ layout.near_junction.next_signal }}
  stop line ([`outputs/network/corridor_stops_signals.csv`](outputs/network/corridor_stops_signals.csv)). A bus that
  dwells just before a stop line can miss the green it would have used, and green extension cannot help a bus that
  is still dwelling. No LTA standard for the distance between a stop and a junction was found in the documents used
  here.
- **Turning traffic.** Left-turning drivers have to cross into the kerb lane. LTA lets them use the dashed part of a
  bus lane, so every bus-only stretch in scheme (b) ends {{ sch.extended_bus_lane.break_before_left_turn_m | .0f }} m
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
  baseline about {{ derived.base_not_inserted_cars | .0f }} cars per run never enter the network (charged a lower-bound
  {{ derived.base_not_inserted_delay | .0f }} veh-h), and many more enter late. The delay on the modelled roads in the measured hour is
  {{ derived.base_on_road_delay | .0f }} veh-h, {{ derived.base_on_road_share | pct0 }} of the {{ derived.base_car_delay | ,.0f }} veh-h of general-traffic delay. Differences in
  general-traffic and person delay between schemes can therefore be mostly differences in that boundary queue, as
  they are for the counterfactual.
- Only scheme (d) changes the cycle at its junction ({{ res.queue_jump_junction.cycle_s | .0f }} s against {{ asm.signals.max_cycle_s }} s at the other signals), so that
  signal drifts against its neighbours. Its result mixes the head start with that drift; they were not tested apart.
- One demand level, {{ res.seeds | len }} seeds per scheme and a single measured hour; no sensitivity runs on the
  signal cycle, dwell constants or demand pattern were made, to keep the batches short.
- Dwell parameters are assumptions; alightings are not modelled; stops are on the kerb lane, not in bays, so a
  dwelling bus blocks that lane.
- The bus lane extent comes from lane markings, which may lag the road; enforcement and illegal use of the lane are
  not modelled.
- Off the corridor, roads that have bus lanes (for example Serangoon Road and Jalan Besar) are modelled without them.
- Lane use at stop lines comes from OpenStreetMap turn-lane tags where they exist and from netconvert's defaults
  elsewhere; it was not checked against the road. This matters most for the queue jump, which rests on the modelled
  kerb lane at {{ res.queue_jump_junction.name }}.
- {{ limitation_screen }}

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

{{ qa.tests.total }} tests, {{ qa.tests.sumo_tests }} of which rebuild the networks with SUMO and run short
simulations; {{ qa.tests.passed }} passed at the last run ([`outputs/qa/tests.json`](outputs/qa/tests.json)).

The suite was mutation-tested with [`scripts/mutate.py`](scripts/mutate.py), which plants one deliberate bug at a time
in the metrics, corridor rule, run summaries, demand, signal plans, scheme builders, calibration and report code and
checks that a test fails. First run: {{ qa.mutation_first_run.killed }} of {{ qa.mutation_first_run.valid }} bugs
caught ([`outputs/qa/mutation_first_run.json`](outputs/qa/mutation_first_run.json)). After adding tests for the
survivors: {{ qa.mutation.killed }} of {{ qa.mutation.valid }} ([`outputs/qa/mutation.json`](outputs/qa/mutation.json)).
{{ mutation_survivors }}

GitHub Actions runs the tests on the committed data without downloading any
([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) and runs only short simulations: the calibration grid and the
evaluation runs are not repeated there.

## Sources and licences

Every external input, rule and reference, with retrieval dates: [`docs/sources.md`](docs/sources.md). Code: MIT
([`LICENSE`](LICENSE)); data keeps its own licence
([`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)). Map data (c) OpenStreetMap contributors, ODbL. Contains information from LTA DataMall and from
LTA Lane Marking (GEOJSON) on data.gov.sg, made available under the terms of the Singapore Open Data Licence; this
study does not imply LTA's endorsement.
