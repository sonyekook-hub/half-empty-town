"""Follow the advice in a half-empty town: what could be shut, and what does it cost in pressure?

The rule says how much water to take out of the flow. It does not say which tank or which pipes. This script picks them in the
simplest way. A tank named below is shut first. Then it goes from the pipe that holds the most water to the one that holds the
least, shuts each one, and opens it again if a lived-in block or a tank in use would be cut off, or if a lived-in block would
fall below the lowest pressure of today. It stops when the moving water is down to the target of equation (5).

It shows one possible set. It is not a plan to carry out: fires and broken pipes are not part of the search.

python follow_advice.py        KL, no tanks. Takes seconds. Writes data/follow_advice.json
python follow_advice.py ky2    Kentucky 2, its largest tank shut first. Takes minutes. Writes data/follow_advice_ky2.json
"""
import json, math, os, sys, tempfile
import networkx as nx
import pandas as pd
import wntr
from wntr.epanet.toolkit import ENepanet
from wntr.epanet.util import EN
import town

SHUT, OPEN = 0, 1
FT, GPM = 0.3048, 0.2271247                    # EPANET reports psi and gallons per minute here
CASES = {"KL": dict(tanks=[], days=0),         # the same use every hour, so one hour is enough
         "ky2": dict(tanks=["T-3"], days=6)}   # use, pump and tank levels change all day: look at days 2 to 6
AGE = {"KL": dict(days=12, window=1, step=60), "ky2": dict(days=40, window=7, step=300)}   # how EPANET follows the water age


class Hydraulics:
    """EPANET 2.2, kept open, for a town with a share `left` of its blocks lived in."""

    def __init__(self, name, left, tanks=(), days=0, use=1.0):
        self.wn, self.plan = wn, _ = town.load(name)
        self.blocks, _ = town.shrink(wn, self.plan, left)
        for _, j in wn.junctions():
            for d in j.demand_timeseries_list:
                d.base_value *= use
        self.valves = [n for t in tanks for n in wn.get_links_for_node(t)]          # what connects the tanks that are shut
        for n in self.valves:
            wn.get_link(n).initial_status = wntr.network.LinkStatus.Closed
        if tanks:
            town.settle(wn, days=30)                                                # the other tanks find their new daily cycle
        self.days, wn.options.time.duration = days, days * town.DAY
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        f = os.path.join(self.dir.name, "town")
        wntr.network.io.write_inpfile(wn, f + ".inp", units="GPM")
        self.en = ENepanet()
        self.en.ENopen(f + ".inp", f + ".rpt", f + ".bin")
        self.en.ENopenH()
        self.pipe = {n: self.en.ENgetlinkindex(n) for n in wn.pipe_name_list}
        self.block = [self.en.ENgetnodeindex(j) for j in self.blocks]
        self.tank = {t: (self.en.ENgetnodeindex(t), math.pi / 4 * wn.get_node(t).diameter**2) for t in wn.tank_name_list if t not in tanks}

    def set(self, pipe, status):
        self.en.ENsetlinkvalue(self.pipe[pipe], EN.INITSTATUS, status)

    def run(self, floor=None):
        """Lowest pressure (psi) at a lived-in block and water in the tanks (m3). Day 1 does not count. Gives up below `floor`."""
        en, psi, water, seconds = self.en, math.inf, 0.0, 0
        try:
            en.ENinitH(0)
            while True:
                t = en.ENrunH()
                counts = t >= town.DAY or not self.days
                if counts:
                    psi = min(psi, min(en.ENgetnodevalue(j, EN.PRESSURE) for j in self.block))
                    if floor is not None and psi < floor:
                        return psi, None
                level = [(area * en.ENgetnodevalue(i, EN.PRESSURE) / 0.4333 * FT, en.ENgetnodevalue(i, EN.DEMAND) * GPM) for i, area in self.tank.values()]
                dt = en.ENnextH()
                if dt <= 0:
                    return psi, water / seconds if seconds else 0.0
                if counts:
                    seconds += dt
                    water += sum(v + q * dt / 3600 / 2 for v, q in level) * dt      # mean of the two ends of the step
        except Exception:                                                           # EPANET finds no solution with this pipe shut
            en.errcode = 0
            en.ENcloseH()
            en.ENopenH()
            return -math.inf, None

    def close(self):
        self.en.ENcloseH()
        self.en.ENclose()


def moving(G, keep, plant):
    """Volume of the pipes that still lead to somebody. Dead ends without people stand still and do not count."""
    H = nx.Graph()
    for a, b, v in G.edges(data="v"):
        H.add_edge(a, b, v=v + (H[a][b]["v"] if H.has_edge(a, b) else 0.0))
    H = H.subgraph(nx.node_connected_component(H, plant)).copy()
    ends = [n for n in H if H.degree(n) == 1 and n not in keep]
    while ends:
        n = ends.pop()
        m = next(iter(H[n]))
        H.remove_node(n)
        if H.degree(m) == 1 and m not in keep:
            ends.append(m)
    return sum(v for _, _, v in H.edges(data="v"))


def follow(name, floor, target):
    """Return the pipes to shut and, after each of them, the moving water (m3) and the lowest pressure (psi)."""
    h = Hydraulics(name, 0.5, **CASES[name])
    wn, plant = h.wn, h.wn.reservoir_name_list[0]
    keep = set(h.blocks) | set(wn.reservoir_name_list) | set(h.tank)
    volume = {n: math.pi / 4 * p.diameter**2 * p.length for n, p in wn.pipes()}
    G = nx.MultiGraph()
    for n, l in wn.links():
        if n not in h.valves:
            G.add_edge(l.start_node_name, l.end_node_name, key=n, v=volume.get(n, 0.0))
            if n not in volume:
                keep |= {l.start_node_name, l.end_node_name}                        # pumps stay
    psi, tanks = h.run()
    shut, left = [], moving(G, keep, plant) + tanks
    path = [(left, psi)]
    for n in sorted(volume, key=lambda n: -volume[n]):
        a, b = wn.get_link(n).start_node_name, wn.get_link(n).end_node_name
        if left <= target:
            break
        if not G.has_edge(a, b, key=n):
            continue
        G.remove_edge(a, b, key=n)
        if keep <= nx.node_connected_component(G, plant):
            h.set(n, SHUT)
            psi, tanks = h.run(floor)
            if psi >= floor:
                now = moving(G, keep, plant) + tanks
                if now >= target - 40:                                              # 40 m3: do not shoot far past the target
                    shut.append(n)
                    left = now
                    path.append((left, psi))
                    continue
            h.set(n, OPEN)
        G.add_edge(a, b, key=n, v=volume[n])
    h.close()
    return shut, path, h.valves


def lowest_pressure(name, left, shut=(), tanks=(), use=1.0):
    """Lowest pressure (psi) at a lived-in block. With use=1.25 every block uses a quarter more than in the file."""
    h = Hydraulics(name, left, tanks, CASES[name]["days"], use)
    for n in shut:
        h.set(n, SHUT)
    psi, _ = h.run()
    h.close()
    return psi


def water_age(name, shut, valves=()):
    """Both sides of the balance (see town.measure) for the half-empty town with these pipes shut."""
    wn, plan = town.load(name)
    blocks, _ = town.shrink(wn, plan, 0.5)
    closed = [*valves, *shut]
    for n in closed:
        wn.get_link(n).initial_status = wntr.network.LinkStatus.Closed
    return town.measure(wn, blocks, {"closed": closed, "resting_tanks": CASES[name]["tanks"]}, mains=plan["transfer_mains"], **AGE[name])


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "KL"
    R = pd.read_csv(os.path.join(town.HERE, "data", "long_runs.csv")).query("file == @name").set_index("blocks_left")
    today, half = R.loc[1.0], R.loc[0.5]
    # equation (5): the moving water has to shrink like the supply
    target = (today.V_pipes_m3 + today.V_tanks_m3 - today.stopped_m3) * half.Q_m3_per_h / today.Q_m3_per_h
    floor = math.floor(10 * lowest_pressure(name, 1.0)) / 10                         # nobody below the lowest pressure of today
    print(f"target {target:.0f} m3 of moving water, no lived-in block under {floor} psi")
    shut, path, valves = follow(name, floor, target)
    print(f"{len(shut)} pipes shut, moving water {path[0][0]:.0f} -> {path[-1][0]:.0f} m3, lowest pressure {path[0][1]:.1f} -> {path[-1][1]:.1f} psi")
    m = water_age(name, shut, valves)
    wait = sorted(m["by_block"].values())
    print(f"{town.NAMES[name]} after that. Rule: {m['moving']:.0f} m3 / {m['Q']:.1f} m3/h = {m['rule']:.2f} h. EPANET: {m['A']:.2f} h.")
    after = {"moving_m3": m["moving"], "Q_m3_per_h": m["Q"], "rule_h": m["rule"], "epanet_h": m["A"], "hours_in_tanks": sum(t["volume"] for t in m["tanks"].values()) / m["Q"],
             "one_block_in_ten_waits_longer_than_h": wait[int(0.9 * len(wait))], "slowest_block_h": wait[-1]}
    out = "follow_advice.json" if name == "KL" else f"follow_advice_{name}.json"
    with open(os.path.join(town.HERE, "data", out), "w") as f:
        json.dump({"tanks": CASES[name]["tanks"], "valves": valves, "floor_psi": floor, "target_m3": round(target, 1), "shut": shut,
                   "path_m3_psi": [[round(v, 1), round(p, 2)] for v, p in path], "after": {k: round(float(v), 4) for k, v in after.items()}}, f)
