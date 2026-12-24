# The Half-Empty Town

How much water should a shrinking town stop storing?

A town loses part of its water use. Its pipes and tanks stay. Water waits longer and loses its disinfectant. This model says how much pipe and tank volume to take out of service, so that the people who stay get water as fresh as today.

**The rule.** Average water age = moving water ÷ flow. So take out the same share of the moving water as the share of supply that left.

**Does it work?** In two half-empty networks I shut tanks and pipes until that share was reached. The average age came back to today's: from 12.4 to 6.5 hours in KL, and from 52.9 to 28.6 hours in Kentucky 2. No lived-in block fell below today's lowest pressure.

**What changes the answer.** Where the leaks are. With 40% leaks and half the use gone, the share is 30% if leaks are spread like use, and 50% if they sit beside the plant.

## What was changed in the network files

The Kentucky files measure tank levels from the ground. Run them as they are, and EPANET counts a column of water down to the ground, which makes the water look much older. The water is in the band between the lowest and the highest level. In 17 of the 21 tanks that band holds a usual tank size, 0.2, 0.25, 0.5 or 1 million gallons, within 2%. So `make_networks.py` lifts the zero of each tank by 90% of its lowest level and moves the pump controls with it. Hydraulic heads do not change. Two tanks of Net3 are treated the same way, and Net3's pump timetable repeats every day. The files in `networks/` are the changed ones.

## Look at it without code

Open `half_empty_town.xlsx`, sheet Town, and change the yellow cells. Or read `half_empty_town.pdf`. The notebook `half_empty_town.ipynb` also shows all its results without running.

## Run it

Python 3.10 or newer.

```
pip install -r requirements.txt
jupyter notebook half_empty_town.ipynb
```

Run all cells. It takes a few minutes. Section 4 should print:

```
KL, 100% of blocks. Rule: 7920 m3 / 1211.9 m3/h = 6.53 h. EPANET: 6.52 h.
    Stopped: 6 m3. Exact balance: V = 7925 m3, Q A + G = 7902 + 21 = 7923 m3
KL, 50% of blocks. Rule: 7870 m3 / 633.6 m3/h = 12.42 h. EPANET: 12.42 h.
    Stopped: 55 m3. Exact balance: V = 7925 m3, Q A + G = 7868 + 58 = 7926 m3
Kentucky 7, 50% of blocks. Rule: 6756 m3 / 129.8 m3/h = 52.03 h. EPANET: 52.02 h.
    Stopped: 8895 m3. Exact balance: V = 15651 m3, Q A + G = 6755 + 8895 = 15650 m3
```

One row of the table of long runs, without the notebook:

```
python town.py ky7 0.5
```

The names are `KL`, `L-TOWN`, `Net3` and `ky2`, `ky4` to `ky8`. The second number is the share of blocks still lived in. A third one sets the days, as in `python town.py ky7 0.8 365`. Most rows take seconds. The ones that simulate a year take some minutes.

## What is here

| File | What it is |
|---|---|
| `half_empty_town.pdf` | the report: eight pages, and one page with the proofs in full |
| `half_empty_town.ipynb` | the notebook. Runs EPANET live and draws every figure |
| `half_empty_town.xlsx` | the calculator for a utility |
| `town.py` | loads a network, empties it, runs EPANET, returns both sides of the balance |
| `make_networks.py` | makes the files in `networks/` from the published ones |
| `follow_advice.py` | does what the rule says in KL and in Kentucky 2 (`python follow_advice.py ky2`): picks what to shut until the share is reached, and nobody falls below today's lowest pressure |
| `networks/` | all nine networks, ready to run |
| `data/plans.json` | the order in which blocks empty (seed 3), and the pipes and tanks shut at each stage |
| `data/states.csv` | 131 states, each run for ten days from fresh water and from tanks at the age they would settle to. Made with EPANET 2.2 compiled for the browser |
| `data/long_runs.csv`, `data/long_run_tanks.csv` | the nine networks, full and half empty, and four stages in between: volumes, flows and the rule. Water age from EPANET after 30 to 365 days (no run for Kentucky 5 at 50%). The second file has every tank |
| `data/stages.csv` | eight stages of emptying for each network with tanks, from hydraulics alone |
| `data/steps.csv` | effect of the time step on water age |
| `data/who_leaves.csv`, `data/leaks.csv` | who leaves first, and how much leaks |
| `data/same_volume.csv` | KL, half empty: five random sets of closed pipes (seeds 1 to 5) that leave the same water moving |
| `data/follow_advice.json`, `data/follow_advice_ky2.json` | what `follow_advice.py` shut, with the moving water and the lowest pressure after each pipe |
| `data/follow_advice_ky2.csv` | Kentucky 2 today, half empty with nothing done, and after the advice |
| `data/break_it.csv`, `data/leak_place.csv`, `data/follow_advice.csv`, `data/follow_advice_blocks.csv` | written by the notebook: assumptions broken on purpose, the same leak in two places, and KL before and after the advice, in total and block by block |

Units are in the column names: `_m3` cubic metres, `_h` hours, `_m3_per_h` cubic metres per hour. Shares run from 0 to 1. `blocks_left` is the share of blocks still lived in. `pipes` is `open`, or `resting` when some pipes and tanks are shut. A tank counts as stopped when it needs more than a year to renew its water. In `states.csv` the line is 60 days, because a tank that slow hardly takes part in a ten-day run.

Averages here count every litre once. Phantom Water, my companion project about EPANET, counts every tap once, so the same network gives slightly different hours there.

## Assumptions

Listed in section 1 of the notebook and on page 2 of the report. The ones that matter most: water enters with age zero, leaks do not shrink when people leave, the forecast is about water use and not about people, and age stands in for quality.

## Sources and reused work

Networks: Jolly, Lothes, Bryson and Ormsbee, *Research Database of Water Distribution System Models*, 2014, https://doi.org/10.1061/(asce)wr.1943-5452.0000352, from the KIOS EPANET-Benchmarks collection. KL: after Kang and Lansey, 2012. L-Town: KIOS, BattLeDIM 2020. Net3: US EPA, the copy that comes with WNTR. The rule is Little's law (1961) and the mean residence time result of Danckwerts (1953) and Spalding (1958).

The sets of closed pipes and tanks in `data/plans.json` come from my companion project Smallwater, written in the same week for another challenge. Here they only serve as test cases for the ten-day runs. They are not plans to carry out.

Claude (Anthropic) helped to write the code and the text, to work out the proofs and to review the entry for mistakes. How the numbers were checked is in section 11 of the notebook.

MIT license for the code. Network files belong to their authors.
