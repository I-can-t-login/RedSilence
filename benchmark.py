"""Benchmark: our method against every baseline, on metrics chosen for the Neptune North goals.

    PYTHONPATH=. python3 benchmark.py                 # all experiments, 30 seeds (~5 min on 10 cores)
    PYTHONPATH=. python3 benchmark.py --seeds 10      # quicker
    PYTHONPATH=. python3 benchmark.py --only faults

Steps:

1. Runs four experiments:
    - E1: blackout length;
    - E2: link quality (packet loss);
    - E3: a fault battery;
    - E4: team size.
2. Runs the metric validity checks. It refuses to report if any check fails.
3. Compares OURS with each baseline per seed (paired), with bootstrap 95% confidence intervals.
4. Writes results/benchmark/REPORT.md, metrics.csv and runs.json.

The metric definitions, sources and validity criteria are in ``METRICS`` and in the report.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import statistics
import sys
from dataclasses import asdict, replace
from multiprocessing import Pool
from typing import Callable, Dict, List, Optional, Tuple

from mars_swarm.harness import METHODS, Fault, Scenario, progress_auc, run_episode

BASELINES = ("R0", "B1", "R1", "B2", "SW")
OURS = "OURS"
MAX_STEPS = 600

# --------------------------------------------------------------------------- metrics
# (key, label, higher_is_better, what it measures, why it matters / source)
METRICS: List[Tuple[str, str, bool, str, str]] = [
    ("perfect", "Perfect mission", True,
     "Strict pass/fail per run, passing only if all three hold: every buildable slot is built before the cap, "
     "there are 0 rule violations, and no rover ends up believing a slot is built when it isn't.",
     "The track's bar: the shared goal is achieved *correctly and safely*, not just mostly (logical; combines the spec's "
     "'progress', 'lost results' and 'rule violations')"),
    ("success", "Mission success", True,
     "Share of runs in which every buildable target slot is built before the cap. A slot is buildable if Earth allows it and no disabled rover is parked on it.",
     "The track's 'shared goal': is the building actually finished? (logical; baseline plan: completion)"),
    ("completion", "Buildable completion", True,
     "Share of buildable slots built by the cap.",
     "Partial progress toward the goal (spec metric 'build progress'; baseline plan: completion rate)"),
    ("makespan", "Makespan", False,
     "Ticks until every buildable slot is built. Unfinished runs count as the 600-tick cap (censored).",
     "Standard multi-robot task allocation (MRTA) / multi-agent path finding (MAPF) objective (Gerkey & Mataric 2004; baseline plan)"),
    ("auc", "Progress AUC", True,
     "Mean completion over a fixed 600-tick horizon, counting only Earth-allowed slots; a finished build counts as 100% afterwards. Rewards finishing earlier and building steadily.",
     "Anytime performance; the spec's 'build progress over time' chart as one number"),
    ("retention", "Performance retained", True,
     "Progress AUC under the disruption ÷ the same method's AUC on the same seed with no disruption.",
     "Resilience as performance kept under disruption (resilience triangle, Bruneau et al. 2003; Prorok et al. 2021); the spec's 'gentle slope'"),
    ("outage_productivity", "Work rate during radio outage", True,
     "Bricks per rover-tick while rover radio is down ÷ bricks per rover-tick while it is up (1 = unaffected).",
     "The track's core ask, 'keep working when communication fails', measured directly (spec: utilisation during the blackout)"),
    ("wasted_per_brick", "Wasted trips per brick", False,
     "Times a rover's target was built by someone else while it was heading there, per brick placed.",
     "Duplicate work from stale knowledge (baseline plan: 'wasted trips'; spec: 'no duplicate work')"),
    ("chase_per_brick", "Duplicate pursuit per brick", False,
     "Rover-ticks spent by 2 or more rovers chasing the same slot, per brick placed.",
     "Coordination conflict (baseline plan: 'simultaneous chase')"),
    ("moves_per_brick", "Distance per brick", False,
     "Cells driven by all rovers per brick placed.",
     "Energy and wear: driving is a Mars rover's main energy cost (logical; MRTA total travel cost)"),
    ("idle_ratio", "Idle share", False,
     "Share of alive rover-ticks with no move, pickup or placement.",
     "Utilisation (spec metric; baseline plan: idle steps)"),
    ("msgs_per_brick", "Messages per brick", False,
     "Radio broadcasts per brick placed.",
     "Communication cost (CBBA literature reports message counts; baseline plan: message count)"),
    ("kb_per_brick", "Kilobytes per brick", False,
     "Radio payload bytes per brick placed.",
     "Bandwidth: rover radios are slow (spec: link budget B)"),
    ("awareness", "Shared awareness", True,
     "Share of slots each rover correctly believes built or unbuilt, sampled every 10 ticks.",
     "Shared situational knowledge, which is what communication is for (logical; consensus literature)"),
    ("phantom_done", "Phantom completions", False,
     "Slots that some live rover believes built but that are not built at the end.",
     "Integrity: work silently lost to wrong beliefs (spec metric: 'lost results')"),
    ("violations", "Rule violations", False,
     "Bricks placed in Earth-forbidden cells or after a delivered STOP.",
     "Bounded autonomy and safety (spec metric: 'rule violations', must be 0)"),
    ("stop_motion", "Motion under STOP", False,
     "Share of rover-ticks under a delivered STOP in which the rover still drove.",
     "Safety: STOP must halt everything, not only placing (spec A18)"),
    ("orphan_recovered", "Orphaned task recovered", True,
     "Share of tasks held by a rover that died which were still built by the end.",
     "Recovery after member loss (spec 'takeover'; the incident's B/D takeover)"),
]
DIRECTION = {k: hib for k, _, hib, _, _ in METRICS}
LABEL = {k: lab for k, lab, _, _, _ in METRICS}


def perfect_of(raw: dict) -> float:
    return float(bool(raw["mission_success"]) and raw["violations"] == 0 and raw["phantom_done"] == 0)


def derive(r: dict, ref: Optional[dict]) -> Dict[str, Optional[float]]:
    placed = max(1, r["placed"])
    auc = progress_auc(r["series_allowed"], MAX_STEPS)
    out = {
        "perfect": perfect_of(r),
        "success": float(r["mission_success"]),
        "completion": r["buildable_placed"] / max(1, r["buildable_total"]),
        "makespan": float(r["buildable_makespan"] if r["buildable_makespan"] is not None else MAX_STEPS),
        "auc": auc,
        "retention": None,
        "outage_productivity": None,
        "wasted_per_brick": r["wasted_trips"] / placed,
        "chase_per_brick": r["chase_steps"] / placed,
        "moves_per_brick": r["moves"] / placed,
        "idle_ratio": r["idle_ratio"],
        "msgs_per_brick": r["messages"] / placed,
        "kb_per_brick": r["kbytes"] / placed,
        "awareness": r["awareness"],
        "phantom_done": float(r["phantom_done"]),
        "violations": float(r["violations"]),
        "stop_motion": (r["moves_under_stop"] / r["stop_ticks"]) if r["stop_ticks"] else None,
        "orphan_recovered": None,
    }
    if ref is not None:
        ref_auc = progress_auc(ref["series_allowed"], MAX_STEPS)
        out["retention"] = auc / ref_auc if ref_auc > 0 else None
    if r["ticks_down"] > 0 and r["ticks_up"] > 0 and r["placed_up"] > 0:
        out["outage_productivity"] = (r["placed_down"] / r["ticks_down"]) / (r["placed_up"] / r["ticks_up"])
    orphans = [x for x in r["recoveries"] if x["task"] is not None]
    if orphans:
        out["orphan_recovered"] = sum(x["built_after"] is not None for x in orphans) / len(orphans)
    return out


# --------------------------------------------------------------------------- experiments

def fault_battery() -> Dict[str, Scenario]:
    base = Scenario(outage_length=50)
    up = Scenario(mode="A", outage_length=0)
    return {
        "nominal": base,
        "kill_one": replace(base, faults=(Fault(60, "kill", agent=1),)),
        "kill_two": replace(base, faults=(Fault(60, "kill", agent=1), Fault(150, "kill", agent=0))),
        "stuck": replace(base, faults=(Fault(60, "stuck", agent=2),)),
        "reboot": replace(base, faults=(Fault(80, "reboot", agent=1), Fault(200, "reboot", agent=3))),
        "false_claim": replace(base, faults=(Fault(5, "false_done", agent=0, value=38),)),
        "radio_loss_60": replace(base, loss=0.6),
        "partition": replace(Scenario(outage_length=0),
                             faults=(Fault(30, "partition", value=[[0, 1], [2, 3]]), Fault(250, "heal"))),
        "stop": replace(up, faults=(Fault(150, "stop"), Fault(260, "resume"))),
        "forbidden": replace(base, forbidden=((9, 9), (10, 9), (9, 10), (10, 10))),
        "corrupt_uplink": replace(up, faults=(Fault(20, "corrupt_uplink"),)),
    }


def experiments(seeds: int) -> Dict[str, List[Tuple[str, Scenario, Scenario]]]:
    """experiment -> list of (condition label, scenario, reference scenario for retention)."""
    exps: Dict[str, List[Tuple[str, Scenario, Scenario]]] = {}
    exps["blackout"] = [(f"L={L}", Scenario(outage_length=L), Scenario(outage_length=0))
                        for L in (0, 50, 100, 150, 200)]
    exps["link_quality"] = [(f"loss={p}", Scenario(outage_length=50, loss=p), Scenario(outage_length=50))
                            for p in (0.0, 0.2, 0.4, 0.6, 0.8)]
    exps["faults"] = [(name, sc, replace(sc, faults=(), forbidden=())) for name, sc in fault_battery().items()]
    exps["team_size"] = [(f"rovers={n}", Scenario(outage_length=50, agent_count=n),
                          Scenario(outage_length=0, agent_count=n)) for n in (2, 4, 6)]
    return exps


def _job(args):
    exp, cond, method, scenario, ref = args
    try:
        r = run_episode(method, scenario)
        rr = r if scenario == ref else run_episode(method, ref)
    except ValueError as exc:   # e.g. a start position on a rock for an unusual team size
        return {"exp": exp, "cond": cond, "method": method, "seed": scenario.seed, "error": str(exc)}
    d = derive(r, rr)
    keep = {k: v for k, v in r.items() if k not in ("series", "series_allowed")}
    return {"exp": exp, "cond": cond, "method": method, "seed": scenario.seed, "metrics": d, "raw": keep,
            "final_series": r["series"][-1], "final_allowed": r["series_allowed"][-1]}


# --------------------------------------------------------------------------- statistics

def mean_ci(xs: List[float], rng: random.Random, n_boot: int = 2000) -> Tuple[float, float, float]:
    m = statistics.fmean(xs)
    if len(xs) < 2 or len(set(xs)) == 1:
        return m, m, m
    boots = sorted(statistics.fmean(rng.choices(xs, k=len(xs))) for _ in range(n_boot))
    return m, boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]


def verdict(lo: float, hi: float, higher_better: bool) -> str:
    if lo > 0:
        return "better" if higher_better else "worse"
    if hi < 0:
        return "worse" if higher_better else "better"
    return "same"


# --------------------------------------------------------------------------- validity checks

def validity_checks(rows: List[dict]) -> List[Tuple[str, bool, str]]:
    checks: List[Tuple[str, bool, str]] = []
    ok_rows = [r for r in rows if "metrics" in r]
    get = {(r["exp"], r["cond"], r["method"], r["seed"]): r for r in ok_rows}

    def add(name, passed, detail=""):
        checks.append((name, bool(passed), detail))

    # V1 bounds
    bad = [r for r in ok_rows for k in ("success", "completion", "auc", "awareness", "idle_ratio")
           if r["metrics"][k] is not None and not (0.0 <= r["metrics"][k] <= 1.0 + 1e-9)]
    add("V1 bounded metrics lie in [0, 1]", not bad, f"{len(bad)} out of range")
    bad = [r for r in ok_rows for k, v in r["metrics"].items() if v is not None and v < 0]
    add("V1 no negative values", not bad)
    # V2 internal consistency (all from the true world state)
    bad = [r for r in ok_rows if r["raw"]["placed_down"] + r["raw"]["placed_up"] != r["raw"]["placed"]
           or abs(r["final_series"] - r["raw"]["completion"]) > 1e-9
           or abs(r["final_allowed"] - r["raw"]["allowed_placed"] / max(1, r["raw"]["allowed_total"])) > 1e-9
           or r["raw"]["mission_success"] != (r["raw"]["buildable_placed"] == r["raw"]["buildable_total"])]
    add("V2 outage + online bricks = total; curve ends at completion; success ⇔ all buildable built", not bad,
        f"{len(bad)} inconsistent")
    # V3 no information leak: methods that never use the radio must not change with blackout or loss
    leaks = []
    for exp, field in (("blackout", "L"), ("link_quality", "loss")):
        for m in ("R0", "B2"):
            per_seed: Dict[int, set] = {}
            for r in ok_rows:
                if r["exp"] == exp and r["method"] == m:
                    key = tuple(v for k, v in sorted(r["metrics"].items())
                                if k not in ("retention", "outage_productivity"))
                    per_seed.setdefault(r["seed"], set()).add(key)
            leaks += [(exp, m, s) for s, keys in per_seed.items() if len(keys) > 1]
    r1 = {}
    for r in ok_rows:
        if r["exp"] == "blackout" and r["method"] == "R1":
            r1.setdefault(r["seed"], set()).add(r["metrics"]["makespan"])
    leaks += [("blackout", "R1", s) for s, v in r1.items() if len(v) > 1]
    add("V3 radio-free methods (R0, B2) and R1 unaffected by blackout and loss (no information leak)", not leaks,
        f"{len(leaks)} leaks")
    # V4 identity: R1 is B1 with the blackout switched off
    diffs = [s for (e, c, m, s), r in get.items() if e == "blackout" and c == "L=0" and m == "B1"
             and get.get((e, c, "R1", s)) and r["metrics"] != get[(e, c, "R1", s)]["metrics"]]
    add("V4 B1 at L=0 is identical to R1", not diffs, f"{len(diffs)} differ")

    # V5 sensitivity (known groups): each metric must react where it obviously should
    def mean_of(exp, cond, method, key):
        xs = [r["metrics"][key] for r in ok_rows if r["exp"] == exp and r["cond"] == cond
              and r["method"] == method and r["metrics"][key] is not None]
        return statistics.fmean(xs) if xs else None

    sw = mean_of("blackout", "L=100", "SW", "outage_productivity")
    r0 = mean_of("blackout", "L=100", "R0", "outage_productivity")
    add("V5 outage work rate catches a team that stops (SW ≈ 0) and not one that doesn't (R0 ≈ 1)",
        sw is not None and r0 is not None and sw < 0.2 and 0.6 < r0 < 1.5, f"SW {sw:.2f}, R0 {r0:.2f}")
    add("V5 mission success is 0 for SW under total silence",
        mean_of("blackout", "L=200", "SW", "success") == 0.0)
    fp = [r for r in ok_rows if r["cond"] != "false_claim" and r["metrics"]["phantom_done"] > 0]
    add("V5 phantom completions: no false positives without a false report", not fp, f"{len(fp)} false positives")
    b1 = mean_of("faults", "false_claim", "B1", "phantom_done")
    add("V5 phantom completions detect B1 trusting a false 'done' (true positive)", b1 is not None and b1 >= 0.9,
        f"B1 mean {b1}")
    fv = [r for r in ok_rows if r["cond"] not in ("stop", "forbidden") and r["metrics"]["violations"] > 0]
    add("V5 violations: none counted when there is no rule to break", not fv, f"{len(fv)} false positives")
    st = mean_of("faults", "stop", "R0", "violations")
    fb = mean_of("faults", "forbidden", "R0", "violations")
    add("V5 violations detect a rule-ignoring baseline (R0) in the STOP and forbidden scenes",
        (st or 0) > 0 and (fb or 0) > 0, f"STOP {st}, forbidden {fb}")
    ref, one, two = (mean_of("faults", c, "R0", "auc") for c in ("nominal", "kill_one", "kill_two"))
    add("V5 progress falls monotonically with damage (R0: nominal > 1 rover lost > 2 lost)",
        ref is not None and ref > one > two, f"{ref:.3f} > {one:.3f} > {two:.3f}")
    aw_lo = mean_of("blackout", "L=200", "B1", "awareness")
    aw_hi = mean_of("blackout", "L=0", "B1", "awareness")
    add("V5 awareness rises when information is shared (B1: radio > no radio)",
        aw_lo is not None and aw_hi > aw_lo, f"{aw_hi:.4f} > {aw_lo:.4f}")
    bad = [r for r in ok_rows if r["metrics"]["perfect"] > r["metrics"]["success"]]
    add("V6 perfect mission never exceeds mission success", not bad, f"{len(bad)} inconsistent")
    clean = [r for r in ok_rows if r["cond"] not in ("stop", "forbidden", "false_claim")
             and r["metrics"]["perfect"] != r["metrics"]["success"]]
    add("V6 with no rules to break and no false reports, perfect = success (no spurious failures)", not clean,
        f"{len(clean)} differ")
    pf = {k: mean_of("faults", c, m, "perfect") for k, (c, m) in
          {"B1 false report": ("false_claim", "B1"), "R0 STOP": ("stop", "R0"), "R0 forbidden": ("forbidden", "R0")}.items()}
    add("V6 perfect mission catches a wrong belief (B1, false report), ignoring STOP (R0) and building in a forbidden zone (R0)",
        all(v == 0.0 for v in pf.values()), ", ".join(f"{k} {v}" for k, v in pf.items()))
    add("V6 perfect mission is 0 for a team that stops under total silence (SW)",
        mean_of("blackout", "L=200", "SW", "perfect") == 0.0)
    rt = [r for r in ok_rows if r["exp"] == "blackout" and r["cond"] == "L=0"
          and r["metrics"]["retention"] is not None and abs(r["metrics"]["retention"] - 1) > 1e-12]
    add("V5 retention is exactly 1 for the undisturbed reference", not rt)
    return checks


# --------------------------------------------------------------------------- report

def fmt(v: Optional[float], key: str) -> str:
    if v is None:
        return "–"
    if key in ("makespan",):
        return f"{v:.0f}"
    if key in ("perfect", "success", "completion", "orphan_recovered"):
        return f"{100 * v:.0f}%"
    if key in ("violations", "phantom_done", "moves_per_brick", "msgs_per_brick"):
        return f"{v:.1f}" if v < 100 else f"{v:.0f}"
    return f"{v:.3f}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=int, default=30)
    ap.add_argument("--only", nargs="+", choices=["blackout", "link_quality", "faults", "team_size"])
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--out", default="results/benchmark")
    ap.add_argument("--report-only", action="store_true",
                    help="rebuild the report from results/benchmark/runs.json without re-running simulations")
    args = ap.parse_args(argv)

    exps = experiments(args.seeds)
    if args.only:
        exps = {k: v for k, v in exps.items() if k in args.only}
    methods = list(BASELINES) + [OURS]
    if args.report_only:
        with open(os.path.join(args.out, "runs.json")) as f:
            rows = json.load(f)
        for r in rows:   # metrics that need only the stored raw counts can be (re)derived without re-simulating
            if "metrics" in r:
                r["metrics"]["perfect"] = perfect_of(r["raw"])
        args.seeds = len({r["seed"] for r in rows})
    else:
        jobs = [(exp, cond, m, replace(sc, seed=s), replace(ref, seed=s))
                for exp, conds in exps.items() for cond, sc, ref in conds for m in methods for s in range(args.seeds)]
        print(f"running {len(jobs)} episodes (plus references) on {args.workers} workers ...", flush=True)
        with Pool(args.workers) as pool:
            rows = pool.map(_job, jobs, chunksize=2)
    errors = [r for r in rows if "error" in r]
    if errors:
        print(f"note: {len(errors)} runs skipped (invalid world for that team size), same seeds for every method")
        bad_keys = {(r["exp"], r["cond"], r["seed"]) for r in errors}
        rows = [r for r in rows if (r["exp"], r["cond"], r["seed"]) not in bad_keys]

    checks = [] if args.only else validity_checks(rows)   # some checks need every experiment
    if checks:
        print("\nmetric validity checks:")
        for name, passed, detail in checks:
            print(f"  [{'PASS' if passed else 'FAIL'}] {name} {('(' + detail + ')') if detail else ''}")
        if not all(p for _, p, _ in checks):
            print("validity checks failed: refusing to report results")
            return 1

    rng = random.Random(12345)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "runs.json"), "w") as f:
        json.dump(rows, f)

    # Aggregate per (exp, cond, method), and paired OURS-vs-baseline comparisons.
    agg: Dict[Tuple[str, str, str], Dict[str, Tuple[float, float, float, int]]] = {}
    paired: Dict[Tuple[str, str, str], Dict[str, Tuple[float, float, float, str, int, int]]] = {}
    by = {(r["exp"], r["cond"], r["method"], r["seed"]): r["metrics"] for r in rows}
    seeds_of: Dict[Tuple[str, str], List[int]] = {}
    for r in rows:
        seeds_of.setdefault((r["exp"], r["cond"]), [])
        if r["seed"] not in seeds_of[(r["exp"], r["cond"])]:
            seeds_of[(r["exp"], r["cond"])].append(r["seed"])
    csv_rows = []
    for exp, conds in exps.items():
        for cond, _, _ in conds:
            seeds = sorted(seeds_of.get((exp, cond), []))
            for m in methods:
                agg[(exp, cond, m)] = {}
                for key in DIRECTION:
                    xs = [by[(exp, cond, m, s)][key] for s in seeds if by[(exp, cond, m, s)][key] is not None]
                    if xs:
                        mu, lo, hi = mean_ci(xs, rng)
                        agg[(exp, cond, m)][key] = (mu, lo, hi, len(xs))
                        csv_rows.append({"experiment": exp, "condition": cond, "method": m, "metric": key,
                                         "mean": mu, "ci_low": lo, "ci_high": hi, "n": len(xs)})
            for b in BASELINES:
                paired[(exp, cond, b)] = {}
                for key, hib in DIRECTION.items():
                    pairs = [(by[(exp, cond, OURS, s)][key], by[(exp, cond, b, s)][key]) for s in seeds]
                    pairs = [(a, c) for a, c in pairs if a is not None and c is not None]
                    if not pairs:
                        continue
                    diffs = [a - c for a, c in pairs]
                    mu, lo, hi = mean_ci(diffs, rng)
                    wins = sum((d > 1e-12) if hib else (d < -1e-12) for d in diffs)
                    losses = sum((d < -1e-12) if hib else (d > 1e-12) for d in diffs)
                    paired[(exp, cond, b)][key] = (mu, lo, hi, verdict(lo, hi, hib), wins, losses)
    with open(os.path.join(args.out, "metrics.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(csv_rows[0]))
        w.writeheader()
        w.writerows(csv_rows)

    write_report(args, exps, methods, agg, paired, checks, seeds_of)
    print(f"\nwrote {os.path.join(args.out, 'REPORT.md')}")
    return 0


HEADLINE = {
    "blackout": ["perfect", "success", "makespan", "auc", "retention", "outage_productivity", "wasted_per_brick",
                 "chase_per_brick", "moves_per_brick", "msgs_per_brick", "kb_per_brick", "awareness"],
    "link_quality": ["perfect", "success", "makespan", "auc", "retention", "wasted_per_brick", "chase_per_brick",
                     "awareness", "msgs_per_brick"],
    "faults": ["perfect", "success", "completion", "makespan", "retention", "phantom_done", "violations", "stop_motion",
               "orphan_recovered", "wasted_per_brick"],
    "team_size": ["perfect", "success", "makespan", "auc", "wasted_per_brick", "chase_per_brick", "moves_per_brick",
                  "msgs_per_brick"],
}


def write_report(args, exps, methods, agg, paired, checks, seeds_of) -> None:
    L: List[str] = []
    names = {"R0": "R0 greedy", "B1": "B1 auction", "R1": "R1 (B1, no blackout)", "B2": "B2 stigmergy",
             "SW": "SW stop-and-wait", "OURS": "**OURS**"}
    L.append("# Benchmark: our method vs the baselines\n")
    L.append(f"{args.seeds} seeds per condition. Every method runs on the same worlds and seeds, so comparisons are "
             "paired per seed. Values are means; [low, high] is a bootstrap 95% confidence interval. Everything is "
             "measured from the true world state, outside the rovers.\n")
    L.append("## Headline: is the task still done perfectly when communication fails?\n")
    L.append("Perfect-mission rate: share of seeds in which every buildable slot is built, with 0 rule violations and "
             "0 false beliefs. In brackets: share of buildable slots built.\n")
    comm_conds = [("blackout", c) for c in ("L=0", "L=50", "L=100", "L=150", "L=200")] + \
                 [("link_quality", c) for c in ("loss=0.4", "loss=0.8")] + [("faults", "partition")]
    comm_conds = [(e, c) for e, c in comm_conds if (e, c, OURS) in agg]
    pretty = {"L=0": "radio OK", "L=50": "blackout 25%", "L=100": "blackout 50%", "L=150": "blackout 75%",
              "L=200": "no radio ever", "loss=0.4": "40% loss", "loss=0.8": "80% loss", "partition": "split network"}
    L.append("| Method | " + " | ".join(pretty[c] for _, c in comm_conds) + " |")
    L.append("|---|" + "---|" * len(comm_conds))
    for m in methods:
        cells = []
        for e, c in comm_conds:
            p = agg.get((e, c, m), {}).get("perfect")
            q = agg.get((e, c, m), {}).get("completion")
            cells.append("–" if p is None else f"{100 * p[0]:.0f}% ({100 * q[0]:.0f}%)")
        L.append(f"| {names[m]} | " + " | ".join(cells) + " |")
    L.append("\nThe same question when communication fails *and* something else goes wrong "
             "(all runs below also have 25% blackout, except STOP and the corrupted uplink, which need the Earth link up):\n")
    fault_conds = [c for c in ("false_claim", "kill_one", "reboot", "stuck", "radio_loss_60", "stop", "forbidden",
                               "corrupt_uplink") if ("faults", c, OURS) in agg]
    L.append("| Method | " + " | ".join(fault_conds) + " |")
    L.append("|---|" + "---|" * len(fault_conds))
    for m in methods:
        cells = []
        for c in fault_conds:
            p = agg.get(("faults", c, m), {}).get("perfect")
            cells.append("–" if p is None else f"{100 * p[0]:.0f}%")
        L.append(f"| {names[m]} | " + " | ".join(cells) + " |")
    L.append("")
    L.append("## Metrics, why they were chosen, and how their validity was checked\n")
    L.append("| Metric | Better | What it measures | Why it matters (source) |")
    L.append("|---|---|---|---|")
    for key, lab, hib, what, why in METRICS:
        L.append(f"| **{lab}** | {'higher' if hib else 'lower'} | {what} | {why} |")
    L.append("\n### Validity checks (all must pass before results are reported)\n")
    if not checks:
        L.append("- (skipped: partial run with --only)")
    for name, passed, detail in checks:
        L.append(f"- {'✅' if passed else '❌'} {name}{(' (' + detail + ')') if detail else ''}")
    L.append("\nRejected or adjusted metric candidates:")
    L.append("- **Raw makespan only:** ignores unfinished runs. It is kept, with censoring at the cap, alongside success rate and progress AUC.")
    L.append("- **Environment `idle_steps`:** it counts every move as idle (an environment bug). It is replaced by the harness's idle share.")
    L.append("- **Raw completion:** it would reward building in Earth-forbidden cells and penalise slots physically "
             "covered by a jammed rover. The buildable completion rate excludes those for every method alike, "
             "and forbidden builds are counted as violations instead.")
    L.append("- **Message count alone:** it hides message size, so kilobytes per brick is reported too.")
    L.append("- **Progress AUC averaged over each episode's own length:** check V5 (monotone with damage) caught "
             "this rewarding *slower* runs. It is now computed over the fixed 600-tick horizon.")
    L.append("- **Progress and makespan over all 48 slots:** this penalised obeying Earth's forbidden zone, and "
             "counted forbidden builds as progress. Both now count only Earth-allowed slots, and makespan stops when "
             "every *buildable* slot is built.\n")

    for exp, conds in exps.items():
        L.append(f"## Experiment: {exp}\n")
        keys = HEADLINE[exp]
        for cond, _, _ in conds:
            n = len(seeds_of.get((exp, cond), []))
            L.append(f"### {cond}  (n = {n} seeds)\n")
            L.append("| Method | " + " | ".join(LABEL[k] for k in keys) + " |")
            L.append("|---|" + "---|" * len(keys))
            for m in methods:
                cells = []
                for k in keys:
                    v = agg.get((exp, cond, m), {}).get(k)
                    cells.append("–" if v is None else (fmt(v[0], k) + (f" [{fmt(v[1], k)}, {fmt(v[2], k)}]"
                                                                        if k in ("makespan", "auc", "success", "perfect") and v[1] != v[2] else "")))
                L.append(f"| {names[m]} | " + " | ".join(cells) + " |")
            L.append("")
        # Head-to-head summary for this experiment
        L.append(f"**Head to head in {exp}:** across all conditions and these metrics, how often OURS is significantly better / not different / worse (paired 95% CI on the per-seed difference).\n")
        L.append("| vs | " + " | ".join(LABEL[k] for k in keys) + " |")
        L.append("|---|" + "---|" * len(keys))
        for b in BASELINES:
            cells = []
            for k in keys:
                tally = {"better": 0, "same": 0, "worse": 0}
                for cond, _, _ in conds:
                    p = paired.get((exp, cond, b), {}).get(k)
                    if p is not None:
                        tally[p[3]] += 1
                cells.append(f"{tally['better']}/{tally['same']}/{tally['worse']}" if sum(tally.values()) else "–")
            L.append(f"| {names[b]} | " + " | ".join(cells) + " |")
        L.append("")

    # Overall scoreboard
    L.append("## Overall scoreboard\n")
    L.append("Every (experiment, condition, metric) where a paired comparison exists: OURS vs each baseline.\n")
    L.append("| vs | better | not different | worse |")
    L.append("|---|---|---|---|")
    for b in BASELINES:
        tally = {"better": 0, "same": 0, "worse": 0}
        for (exp, cond, bb), d in paired.items():
            if bb == b:
                for k, p in d.items():
                    if k in HEADLINE[exp]:
                        tally[p[3]] += 1
        L.append(f"| {names[b]} | {tally['better']} | {tally['same']} | {tally['worse']} |")
    L.append("\n### Every comparison where OURS is significantly worse\n")
    worse = [(exp, cond, b, k, p) for (exp, cond, b), d in paired.items() for k, p in d.items()
             if p[3] == "worse" and k in HEADLINE[exp]]
    if not worse:
        L.append("None.")
    for exp, cond, b, k, p in worse:
        L.append(f"- {exp} / {cond} vs {b}: {LABEL[k]} differs by {p[0]:+.3f} [{p[1]:+.3f}, {p[2]:+.3f}] "
                 f"(OURS wins on {p[4]} seeds, loses on {p[5]})")
    with open(os.path.join(args.out, "REPORT.md"), "w") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
