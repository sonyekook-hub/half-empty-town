"""The Half-Empty Town: one balance, checked against EPANET.

V   all water in service: pipes that flow and tanks in use (m3)
Vm  the part of it that keeps being replaced, the "moving water" (m3)
Q   water leaving, used plus leaked (m3/h)
A   average age of the water that leaves, every litre counted once (h)
G   growth of the total age stored in the system (m3 h per hour, so m3)

Exact, over any window of time:   V = Q A + G
In the long run:                  A = Vm / Q

Rebuild one row of data/long_runs.csv:      python town.py ky7 0.5
With another number of days:                python town.py ky7 0.8 365
The same with some pipes and tanks shut:    python town.py ky7 0.5 rest
"""
import json, math, os, sys, tempfile
import numpy as np
import wntr

HERE = os.path.dirname(os.path.abspath(__file__))
H = 3600.0
DAY = 24 * 3600
STOPPED = 365 * 24.0  # h. A tank or a pipe that needs longer than this to renew its water counts as stopped
NAMES = {"KL": "KL", "L-TOWN": "L-Town", "Net3": "EPANET Net3", "ky2": "Kentucky 2", "ky4": "Kentucky 4",
         "ky5": "Kentucky 5", "ky6": "Kentucky 6", "ky7": "Kentucky 7", "ky8": "Kentucky 8"}


def load(name):
    """Read a published network, the order in which its blocks empty (seed 3) and its resting plans."""
    wn = wntr.network.WaterNetworkModel(os.path.join(HERE, "networks", name + ".inp"))
    with open(os.path.join(HERE, "data", "plans.json")) as f:
        plan = json.load(f)[name]
    return wn, plan


def shrink(wn, plan, left, rest=False):
    """Empty blocks until the share `left` of them remains. With rest=True also apply the plan of that stage."""
    order = plan["order"]
    gone = set(order[: int(math.floor(len(order) * (1 - left) + 0.5))])
    for j in gone:
        for d in wn.get_node(j).demand_timeseries_list:
            d.base_value = 0.0
    stage = plan["stages"][str(left)] if rest else {"closed": [], "resting_tanks": [], "half_filled_tanks": []}
    for l in stage["closed"]:
        wn.get_link(l).initial_status = wntr.network.LinkStatus.Closed
    for t in stage["half_filled_tanks"]:  # filled to the middle of the working band only
        k = wn.get_node(t)
        k.max_level = k.min_level + (k.max_level - k.min_level) / 2
        k.init_level = min(k.init_level, k.max_level - 0.1 * (k.max_level - k.min_level))
    return [j for j in order if j not in gone], stage


def add_leaks(wn, leaks):
    """Add constant leaks, {junction: m3/h}."""
    wn.add_pattern("flat", [1.0])
    for j, q in leaks.items():
        wn.get_node(j).add_demand(q / H, "flat")


def simulate(wn, days, window, step, every=3600, dye=False):
    """Run EPANET 2.2 from fresh water (age zero everywhere) and keep the last `window` days.

    With dye=True the run follows a dye instead of age: all water inside is dyed at hour 0 and clean water comes in.
    """
    o = wn.options
    o.time.duration = int(days * DAY)
    o.time.hydraulic_timestep = 3600
    o.time.quality_timestep = int(step)
    o.time.report_timestep = int(every)
    o.time.report_start = int((days - window) * DAY)
    o.quality.parameter = "CHEMICAL" if dye else "AGE"
    o.quality.tolerance = 0.001 if dye else 0.1 if days <= 40 else 3.0  # merges neighbouring water that is nearly the same, volume times age is kept
    if dye:
        o.quality.chemical_name, o.quality.inpfile_units = "Dye", "mg/L"
        for n, k in wn.nodes():
            k.initial_quality = 0.0 if n in wn.reservoir_name_list else 1e-3  # kg/m3, which is 1 mg/L
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        return wntr.sim.EpanetSimulator(wn).run_sim(file_prefix=os.path.join(d, "town"))


def settle(wn, days=100):
    """Let the tank levels find their daily cycle, hydraulics only, and start the next run from there."""
    o = wn.options
    keep = o.quality.parameter
    o.time.duration, o.time.hydraulic_timestep = days * DAY, 3600
    o.time.report_timestep, o.time.report_start, o.quality.parameter = DAY, 0, "NONE"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        r = wntr.sim.EpanetSimulator(wn).run_sim(file_prefix=os.path.join(d, "town"))
    for n, k in wn.tanks():
        k.init_level = min(max(float(r.node["pressure"][n].iloc[-1]), k.min_level), k.max_level)
    o.quality.parameter = keep
    return wn


def measure(wn, blocks, stage=None, days=10, window=6, step=60, every=3600, mains=(), leaks=None):
    """Return both sides of the balance over the last `window` days of a run that starts with fresh water.

    mains: pipes that only carry water from one reservoir to another. They are not part of the town.
    step:  time step for water age in seconds. Long steps are wrong in Kentucky 5, see section 5 of the notebook.
    """
    r = simulate(wn, days, window, step, every)
    leaks, stage = leaks or {}, stage or {"closed": [], "resting_tanks": []}
    out = sorted(set(blocks) | set(leaks))
    dem, qual = r.node["demand"], r.node["quality"]
    t0, t1 = dem.index[0], dem.index[-1]
    w = slice(t0, t1 - 1)
    mid = lambda x: (x.iloc[:-1].to_numpy() + x.iloc[1:].to_numpy()) / 2   # mean of each interval between two reports
    q = dem.loc[w, out].to_numpy() * H                                     # m3/h leaving at each point
    a = mid(qual[out]) / H                                                 # h
    use = q - np.array([leaks.get(j, 0.0) for j in out])
    Q = float(q.sum(axis=1).mean())
    A = float((q * a).sum() / q.sum())
    taps = float((use * a).sum() / use.sum())
    flow = r.link["flowrate"].loc[w].abs().mean() * H
    skip = set(stage["closed"]) | set(mains)
    volume = {n: math.pi / 4 * p.diameter**2 * p.length for n, p in wn.pipes()
              if n not in skip and p.initial_status != wntr.network.LinkStatus.Closed}
    pipes, tanks = sum(volume.values()), {}
    stopped_pipes = sum(v for n, v in volume.items() if v > STOPPED * flow[n])
    for n, k in wn.tanks():
        if n in stage["resting_tanks"]:
            continue
        area = math.pi / 4 * k.diameter**2
        level, inflow = r.node["pressure"][n], float(dem.loc[w, n].clip(lower=0).mean()) * H
        v = area * float(mid(level).mean())
        tanks[n] = dict(volume=v, lowest=area * float(level.min()), renew=v / inflow if inflow > 1e-3 else math.inf,
                        age=float(qual.loc[w, n].mean()) / H)
    V = pipes + sum(t["volume"] for t in tanks.values())
    stopped = stopped_pipes + sum(t["volume"] for t in tanks.values() if t["renew"] > STOPPED)

    def stored(t):
        """Total age in the system at time t, in m3 h."""
        m = sum(v * r.link["quality"].at[t, n] for n, v in volume.items())
        m += sum(math.pi / 4 * wn.get_node(n).diameter ** 2 * r.node["pressure"].at[t, n] * qual.at[t, n] for n in tanks)
        return float(m) / H

    G = (stored(t1) - stored(t0)) / ((t1 - t0) / H)
    old = float((use * (a > 72)).sum() / use.sum())
    each = use.sum(axis=0)
    by_block = {j: float((use[:, i] * a[:, i]).sum() / each[i]) for i, j in enumerate(out) if each[i] > 0}
    return dict(V=V, pipes=pipes, tanks=tanks, stopped=stopped, stopped_pipes=stopped_pipes, moving=V - stopped, Q=Q, rule=(V - stopped) / Q, A=A,
                taps=taps, G=G, gap=(Q * A + G) / V - 1, older_than_3_days=old, by_block=by_block)


def inventory(wn, days, step=300, dye=False):
    """Volume times quality, added up over all pipes and tanks at the end of each day.

    Stored age in m3 h, or with dye=True the volume in m3 that was inside at hour 0 and has not left yet.
    """
    r = simulate(wn, days, days, step, every=DAY, dye=dye)
    scale = 1e-3 if dye else H
    m = sum(math.pi / 4 * p.diameter**2 * p.length * r.link["quality"][n] for n, p in wn.pipes())
    m += sum(math.pi / 4 * k.diameter**2 * r.node["pressure"][n] * r.node["quality"][n] for n, k in wn.tanks())
    return (m / scale).rename(index=lambda t: int(t // DAY))


# Days each network runs, starting from fresh water: full town, half empty, half empty with some pipes and tanks shut.
# At least five times the renewal time of the slowest tank that still moves.
DAYS = {"KL": (30, 30, 30), "L-TOWN": (40, 40, 40), "Net3": (60, 40, 40), "ky2": (90, 90, 90), "ky4": (40, 100, 40),
        "ky5": (30, 365, 30), "ky6": (40, 100, 40), "ky7": (150, 40, 40), "ky8": (100, 100, 100)}


def long_run(name, left, rest=False, days=None):
    """One row of data/long_runs.csv."""
    wn, plan = load(name)
    blocks, stage = shrink(wn, plan, left, rest)
    days = days or DAYS[name][0 if left == 1 else 2 if rest else 1]
    # Time step for water age, s. Kentucky 5 needs short steps, see section 5 of the notebook. The three networks with the
    # slowest tanks have no such loops, and data/steps.csv shows that 15 minutes change their balance by 0.02% at most.
    step = {"ky5": 60, "ky2": 900, "ky4": 900, "ky8": 900}.get(name, 300)
    every = 300 if name in ("L-TOWN", "Net3") else 3600  # s. How often EPANET reports. These two change within the hour
    m = measure(wn, blocks, stage, days=days, window=10 if days < 40 else 14, step=step, every=every, mains=plan["transfer_mains"])
    return dict(m, days=days)


if __name__ == "__main__":
    name, left = sys.argv[1], float(sys.argv[2])
    m = long_run(name, left, "rest" in sys.argv[3:], next((int(a) for a in sys.argv[3:] if a.isdigit()), None))
    print(f"{NAMES[name]}, {left:.0%} of blocks, {m['days']} days. Rule: {m['moving']:.0f} m3 / {m['Q']:.1f} m3/h = {m['rule']:.2f} h. EPANET: {m['A']:.2f} h.")
    print(f"    Stopped: {m['stopped']:.0f} m3. Exact balance: V = {m['V']:.0f} m3, Q A + G = {m['Q'] * m['A']:.0f} + {m['G']:.0f} = {m['Q'] * m['A'] + m['G']:.0f} m3")
