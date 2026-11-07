"""Evaluation pipeline: methods x blackout length L x seeds, with automatic consistency checks.

    PYTHONPATH=. python3 evaluate.py                      # full sweep: 30 seeds, L = 0 50 100 150 200
    PYTHONPATH=. python3 evaluate.py --seeds 5 --L 0 100  # quick run
    PYTHONPATH=. python3 evaluate.py --mode A --loss 0.6  # Earth-only blackouts plus 60% radio loss

Every method uses the same seeds and the same worlds. Rendering is off, and runs are spread
across CPU cores. Writes results/runs.json (every run, including the completion time series)
and results/summary.csv. Exits with code 1 if a consistency check fails.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import sys
from dataclasses import replace
from multiprocessing import Pool
from typing import Dict, List, Tuple

from mars_swarm.harness import METHODS, Scenario, metrics_key, progress_auc, run_episode

INVARIANT = ("R0", "R1", "B2")   # these must not depend on L


def _job(args) -> dict:
    method, scenario = args
    result = run_episode(method, scenario)
    result["auc"] = progress_auc(result["series"], scenario.max_steps)
    return result


def summarise(rows: List[dict], max_steps: int) -> List[dict]:
    groups: Dict[Tuple[str, int], List[dict]] = {}
    for r in rows:
        groups.setdefault((r["method"], r["L"]), []).append(r)
    out = []
    for (method, L), rs in sorted(groups.items(), key=lambda kv: (list(METHODS).index(kv[0][0]), kv[0][1])):
        def mean(key):
            return statistics.fmean(r[key] for r in rs)
        spans = [r["makespan"] if r["makespan"] is not None else max_steps for r in rs]
        out.append({
            "method": method, "L": L, "runs": len(rs),
            "completed": sum(r["makespan"] is not None for r in rs),
            "completion": round(mean("completion"), 4),
            "makespan": round(statistics.fmean(spans), 1),
            "makespan_sd": round(statistics.pstdev(spans), 1),
            "progress_auc": round(mean("auc"), 4),
            "wasted_trips": round(mean("wasted_trips"), 2),
            "chase_steps": round(mean("chase_steps"), 1),
            "idle_ratio": round(mean("idle_ratio"), 3),
            "messages": round(mean("messages"), 1),
            "kbytes": round(mean("kbytes"), 1),
            "collisions": round(mean("collisions"), 1),
            "tick_ms": round(mean("tick_ms"), 3),
        })
    return out


def consistency(rows: List[dict], Ls: List[int]) -> List[str]:
    """The baseline plan's automatic checks. Returns a list of failures (empty = all passed)."""
    failures = []
    by = {(r["method"], r["L"], r["seed"]): r for r in rows}
    methods = sorted({r["method"] for r in rows})
    seeds = {m: sorted({r["seed"] for r in rows if r["method"] == m}) for m in methods}
    if len({tuple(s) for s in seeds.values()}) > 1:
        failures.append("methods were not run on the same seed set")
    for m in INVARIANT:
        if m not in methods:
            continue
        for seed in seeds[m]:
            keys = {metrics_key(by[(m, L, seed)]) for L in Ls}
            if len(keys) > 1:
                failures.append(f"{m} changes with L on seed {seed} (information leak?)")
    if "B1" in methods and "R1" in methods and 0 in Ls:
        for seed in seeds["B1"]:
            if metrics_key(by[("B1", 0, seed)]) != metrics_key(by[("R1", 0, seed)]):
                failures.append(f"B1 != R1 at L=0 on seed {seed}")
    if "B1" in methods and "R1" in methods:
        for L in Ls:
            b1 = [by[("B1", L, s)]["auc"] for s in seeds["B1"]]
            r1 = [by[("R1", L, s)]["auc"] for s in seeds["R1"]]
            if statistics.fmean(r1) < statistics.fmean(b1) - 1e-9:
                failures.append(f"R1 worse than B1 at L={L} (mean progress {statistics.fmean(r1):.4f} < {statistics.fmean(b1):.4f})")
    return failures


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--methods", nargs="+", default=list(METHODS), choices=list(METHODS))
    ap.add_argument("--L", nargs="+", type=int, default=[0, 50, 100, 150, 200], help="blackout ticks per period")
    ap.add_argument("--seeds", type=int, default=30)
    ap.add_argument("--period", type=int, default=200)
    ap.add_argument("--mode", default="B", choices=["A", "B"])
    ap.add_argument("--loss", type=float, default=0.0)
    ap.add_argument("--max-steps", type=int, default=600)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--out", default="results")
    args = ap.parse_args(argv)

    base = Scenario(period=args.period, mode=args.mode, loss=args.loss, max_steps=args.max_steps)
    jobs = [(m, replace(base, seed=s, outage_length=L)) for m in args.methods for L in args.L for s in range(args.seeds)]
    print(f"running {len(jobs)} episodes on {args.workers} workers ...", flush=True)
    with Pool(args.workers) as pool:
        rows = pool.map(_job, jobs, chunksize=4)

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "runs.json"), "w") as f:
        json.dump(rows, f)
    summary = summarise(rows, args.max_steps)
    with open(os.path.join(args.out, "summary.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)

    cols = ["method", "L", "completed", "completion", "makespan", "progress_auc", "wasted_trips",
            "chase_steps", "idle_ratio", "messages", "tick_ms"]
    print(" ".join(f"{c:>12}" for c in cols))
    for s in summary:
        print(" ".join(f"{s[c]:>12}" for c in cols))

    failures = consistency(rows, args.L)
    print("\nconsistency checks:", "PASS" if not failures else "FAIL")
    for msg in failures:
        print("  -", msg)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
