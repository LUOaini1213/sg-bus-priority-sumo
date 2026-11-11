"""Scheme (d): a queue jump with a bus head start at one corridor junction.

The junction is the corridor junction signal where baseline buses lose most time in the last 150 m before the stop
line (chosen in sgbp.evaluate from the baseline runs). On its southbound approach:

* if the kerb lane has no through movement (it is a left-turn lane), buses alone may go straight from it
  (a bus-only through connection is added: a "left turn and buses only" lane);
* a head-start phase of ``head_start_s`` seconds is inserted before the southbound green, in which only the kerb
  lane's movements are green, so a bus at the front of the kerb lane clears the junction before general
  traffic (LTA describes signal priority as giving buses "a head start").

All other phases keep the baseline's fixed-time plan (sgbp.signals); the inserted phase lengthens the cycle by
head_start_s, which is the cost to every other movement.
"""
import xml.etree.ElementTree as ET

from . import network
from .corridor_net import NET_DIR, scheme_net
from .paths import CONFIG, load_json

ADD = NET_DIR / "queue_jump.add.xml"


def connection_patch(net, approach, nxt):
    """XML for a bus-only through connection from the kerb lane, or None if one already exists."""
    lane0 = net.getEdge(approach).getLanes()[0]
    if any(c.getTo().getID() == nxt for c in lane0.getOutgoing()):
        return None
    return (f'<connections>\n  <connection from="{approach}" to="{nxt}" fromLane="0" toLane="0" '
            f'permissions="bus"/>\n</connections>\n')


def program(plans_path, tls_id):
    for tl in ET.parse(plans_path).getroot().iter("tlLogic"):
        if tl.get("id") == tls_id:
            return [(float(p.get("duration")), p.get("state")) for p in tl.iter("phase")]
    raise KeyError(tls_id)


def links(net, tls_id):
    """{(from lane, to lane): link index} for a traffic light."""
    return {(c[0].getID(), c[1].getID()): c[2] for c in net.getTLS(tls_id).getConnections()}


def remap(phases, old_links, new_links, default_from):
    """Carry each state character over to the new link indices. A link that is new follows the signal of old link
    ``default_from`` but as a yielding green ('g'): the bus going straight from the kerb lane crosses the path of
    left-turners from the next lane, which keep their priority."""
    n_new = 1 + max(new_links.values())
    out = []
    for d, st in phases:
        chars = []
        for j in range(n_new):
            key = next(k for k, v in new_links.items() if v == j)
            chars.append(st[old_links[key]] if key in old_links else st[default_from].replace("G", "g"))
        out.append((d, "".join(chars)))
    return out


def insert_head_start(phases, through, kerb, head_start_s):
    """Phases as (duration, state, minDur, maxDur). Insert a kerb-lane-only phase before the first phase in which
    every southbound through link turns green after not being green."""
    n = len(phases)
    for i in range(n):
        st, prev = phases[i][1], phases[i - 1][1]
        if all(st[k] in "Gg" for k in through) and not all(prev[k] in "Gg" for k in through):
            hs = "".join("G" if k in kerb else "r" for k in range(len(st)))
            return phases[:i] + [(head_start_s, hs, head_start_s, head_start_s)] + phases[i:], i
    raise ValueError("no phase starts the southbound green")


def build(tls_id, info, plans_path, head_start_s=None):
    cfg = load_json(CONFIG / "schemes.json")["queue_jump"]
    head_start_s = head_start_s or cfg["head_start_s"]
    sig = next(s for s in info["signals"] if s["tls"] == tls_id)
    edges = info["corridor_edges"]
    approach = sig["edge"]
    nxt = edges[edges.index(approach) + 1]
    base = network.load(scheme_net("baseline"))
    patch = connection_patch(base, approach, nxt)
    out = scheme_net("queue_jump")
    if patch:
        p = NET_DIR / "queue_jump.con.xml"
        p.write_text(patch, encoding="utf-8")
        cycle = network.NETCONVERT_OPTIONS[network.NETCONVERT_OPTIONS.index("--tls.cycle.time") + 1]
        network.netconvert(["-s", scheme_net("baseline").name, "-x", p.name, "-o", out.name,
                            "--tls.cycle.time", cycle, "--no-warnings", "true"], cwd=NET_DIR)
    else:
        out.write_bytes(scheme_net("baseline").read_bytes())
    net = network.load(out)
    old, new = links(base, tls_id), links(net, tls_id)
    thr_old = sorted(v for (a, b), v in old.items() if a.rsplit("_", 1)[0] == approach and b.rsplit("_", 1)[0] == nxt)
    phases = remap(program(plans_path, tls_id), old, new, default_from=thr_old[0])
    thr = sorted(v for (a, b), v in new.items() if a.rsplit("_", 1)[0] == approach and b.rsplit("_", 1)[0] == nxt)
    kerb = sorted(v for (a, b), v in new.items() if a == f"{approach}_0")
    new_phases, at = insert_head_start([(d, st, None, None) for d, st in phases], thr, kerb, head_start_s)
    # the queue-jump run loads this file instead of the baseline plans: every other signal keeps its plan
    root = ET.parse(plans_path).getroot()
    lines = ["<additional>"]
    for tl in root.iter("tlLogic"):
        lines.append(f'  <tlLogic id="{tl.get("id")}" type="static" programID="{tl.get("programID")}" offset="0">')
        ph = [(d, st) for d, st, _, _ in new_phases] if tl.get("id") == tls_id else \
            [(float(p.get("duration")), p.get("state")) for p in tl.iter("phase")]
        lines += [f'    <phase duration="{d:g}" state="{st}"/>' for d, st in ph]
        lines.append("  </tlLogic>")
    lines.append("</additional>")
    ADD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"tls": tls_id, "approach": approach, "bus_only_through_connection_added": bool(patch),
            "kerb_links": kerb, "through_links": thr, "inserted_before_phase": at, "head_start_s": head_start_s,
            "cycle_s": sum(p[0] for p in new_phases)}
