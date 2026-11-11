"""Transit signal priority for southbound corridor buses, through TraCI.

At each corridor junction signal (not at mid-block pedestrian crossings), a corridor bus within ``detect_m`` of
the stop line places a request, unless it is dwelling at a stop:

* green extension: its movement is green but the phase would end before the bus arrives -> the phase is held
  until the expected arrival + 2 s, if that needs at most ``max_extension_s``;
* early green: its movement is red and a conflicting green phase has run at least ``min_green_s`` -> that phase
  ends now (it still runs its yellow). This repeats for later conflicting phases while the same bus waits.

After serving a bus, a signal takes no request from another bus for 90 s (one priority event per cycle).
The expected arrival uses the bus's current speed, floored at 5 m/s.
"""
import traci

COOLDOWN_S = 90.0


class TSP:
    def __init__(self, info, cfg):
        self.cfg = cfg
        self.junctions = {s["tls"] for s in info["signals"] if s["kind"] == "junction"}
        self.corridor_edges = set(info["corridor_edges"])
        self.last_action = {}
        self.serving = {}
        self.stats = {"extensions": 0, "early_greens": 0, "extension_s": 0.0, "bus_steps_in_cooldown": 0}

    def step(self, t, conn):
        v = conn.vehicle
        tl = conn.trafficlight
        for vid in v.getIDList():
            if not vid.startswith("bus_") or v.getRoadID(vid) not in self.corridor_edges or v.isAtBusStop(vid):
                continue
            nxt = v.getNextTLS(vid)
            if not nxt:
                continue
            tls, _, dist, state = nxt[0]
            if tls not in self.junctions or dist > self.cfg["detect_m"]:
                continue
            if t - self.last_action.get(tls, -1e9) < COOLDOWN_S and self.serving.get(tls) != vid:
                self.stats["bus_steps_in_cooldown"] += 1
                continue
            eta = dist / max(v.getSpeed(vid), 5.0)
            remaining = tl.getNextSwitch(tls) - t
            if state in "Gg" and self.cfg["green_extension"]:
                need = eta + 2.0 - remaining
                if 0 < need <= self.cfg["max_extension_s"]:
                    tl.setPhaseDuration(tls, remaining + need)
                    self._acted(tls, vid, t)
                    self.stats["extensions"] += 1
                    self.stats["extension_s"] += need
            elif state in "rR" and self.cfg["early_green"]:
                cur = tl.getRedYellowGreenState(tls)
                spent = tl.getSpentDuration(tls)
                if "G" in cur or "g" in cur:
                    if spent >= self.cfg["min_green_s"] and remaining > 1.0:
                        tl.setPhaseDuration(tls, 0.5)
                        self._acted(tls, vid, t)
                        self.stats["early_greens"] += 1

    def _acted(self, tls, vid, t):
        self.last_action[tls] = t
        self.serving[tls] = vid


def run_with_tsp(args, info, cfg, label):
    traci.start(args, label=label)
    conn = traci.getConnection(label)
    ctl = TSP(info, cfg)
    end = float(args[args.index("--end") + 1])
    try:
        while conn.simulation.getMinExpectedNumber() > 0 and conn.simulation.getTime() < end:
            conn.simulationStep()
            ctl.step(conn.simulation.getTime(), conn)
    finally:
        conn.close()
    return ctl.stats
