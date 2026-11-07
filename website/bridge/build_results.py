"""Build results/results.json for the website from the team's benchmark output (RedSilence/results).

    python -m bridge.build_results

Sources: results/benchmark/metrics.csv (benchmark.py, 30 seeds, paired, bootstrap CIs),
results/summary.csv (evaluate.py) and results/traces/blackout/*.json (seed-0 runs, for the timeline).
"""
from __future__ import annotations

import csv
import datetime
import json
from pathlib import Path

from .paths import REPO as REPO_ROOT, SITE as ROOT

REPO = REPO_ROOT / "results"
OUT = ROOT / "results" / "results.json"
METHODS = ["OURS", "B1", "R1", "B2", "R0", "SW"]


def main() -> None:
    rows = list(csv.DictReader(open(REPO / "benchmark" / "metrics.csv", encoding="utf-8")))
    M = {(r["experiment"], r["condition"], r["method"], r["metric"]): float(r["mean"]) for r in rows}
    get = lambda e, c, m, k: M.get((e, c, m, k))

    headline = [
        {"label": "Wasted trips per brick, no radio", "ours": get("blackout", "L=200", "OURS", "wasted_per_brick"),
         "baseline": get("blackout", "L=200", "B1", "wasted_per_brick"), "baseline_label": "auction", "format": "dec2", "note": "16x fewer"},
        {"label": "Ticks to finish, no radio", "ours": get("blackout", "L=200", "OURS", "makespan"),
         "baseline": get("blackout", "L=0", "R1", "makespan"), "baseline_label": "auction, perfect radio", "format": "int", "note": "lower is better"},
        {"label": "Perfect missions after a false report", "ours": get("faults", "false_claim", "OURS", "perfect"),
         "baseline": get("faults", "false_claim", "B1", "perfect"), "baseline_label": "auction", "format": "pct", "note": "30 seeds"},
        {"label": "Rule violations under Earth STOP", "ours": get("faults", "stop", "OURS", "violations"),
         "baseline": get("faults", "stop", "B1", "violations"), "baseline_label": "auction", "format": "dec1", "note": "every baseline ~11"},
    ]

    Ls = [0, 50, 100, 150, 200]
    losses = [0.0, 0.2, 0.4, 0.6, 0.8]
    sweeps = [
        {"id": "loss", "title": "Wasted trips per brick vs packet loss", "sub": "Rover-link packet loss p, mean of 30 seeds (benchmark)",
         "x_label": "Packet loss on rover links", "x_format": "pct", "y_label": "Wasted trips per brick", "y_format": "dec2", "x": losses,
         "series": {m: [get("link_quality", f"loss={p}", m, "wasted_per_brick") for p in losses] for m in METHODS}},
        {"id": "blackout", "title": "Ticks to finish vs blackout length", "sub": "Both links dark L of every 200 ticks; unfinished runs count as the 600-tick cap",
         "x_label": "Blackout length L (ticks per 200)", "y_label": "Ticks to finish", "y_format": "int", "x": Ls,
         "series": {m: [get("blackout", f"L={L}", m, "makespan") for L in Ls] for m in METHODS}},
    ]
    # fault scenes are categories, so they go in a table rather than a line chart
    fault_scenes = [("false_claim", "False report"), ("kill_one", "1 rover killed"), ("stuck", "Jammed rover"),
                    ("stop", "Earth STOP"), ("forbidden", "Forbidden zone"), ("reboot", "Rover reboots")]
    faults_table = {"caption": "Perfect missions when something else goes wrong (share of 30 seeds: every brick built, 0 violations, 0 false beliefs)",
                    "columns": [label for _, label in fault_scenes],
                    "rows": [{"method": m, "values": [get("faults", c, m, "perfect") for c, _ in fault_scenes]} for m in METHODS]}

    timeline_x, timeline, bands = None, {}, []
    for m in METHODS:
        tr = json.loads((REPO / "traces" / "blackout" / f"{m}.json").read_text(encoding="utf-8"))
        s = tr["series"]
        xs = list(range(0, 600, 5))
        timeline[m] = [s[t] if t < len(s) else s[-1] for t in xs]
        timeline_x = xs
        if m == "OURS":
            down, start = [not f["local"] for f in tr["frames"]], None
            for t, d in enumerate(down):
                if d and start is None:
                    start = t
                if not d and start is not None:
                    bands.append({"start": start, "end": t, "label": "blackout"}); start = None
            if start is not None:
                bands.append({"start": start, "end": None, "label": "blackout"})

    summary = {(r["method"], int(r["L"])): r for r in csv.DictReader(open(REPO / "summary.csv", encoding="utf-8"))}
    table = []
    for m in METHODS:
        r = summary[(m, 200)]
        table.append({"method": m, "completion": float(r["completion"]), "makespan": float(r["makespan"]),
                      "wasted": float(r["wasted_trips"]), "dup_chase": float(r["chase_steps"]), "idle_pct": float(r["idle_ratio"]),
                      "records": float(r["messages"]), "violations": None, "lost": None})

    doc = {
        "format": "redsilence-results/1",
        "source": "mars_swarm benchmark, 30 seeds per condition",
        "generated": datetime.date.today().isoformat(),
        "headline": headline,
        "timeline": {"title": "Build progress over time", "sub": "Scheduled blackouts of both links (50 of every 200 ticks), seed 0",
                     "x_label": "Tick", "y_label": "% of blueprint built", "y_format": "pct", "x": timeline_x, "series": timeline, "bands": bands},
        "sweeps": sweeps,
        "table": table,
        "table_caption": "No radio ever (L = 200), mean of 30 seeds (evaluate.py). Wasted trips, duplicate chases and radio records are totals per run.",
        "faults_table": faults_table,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print(f"wrote {OUT}")
    for h in headline:
        print(f"  {h['label']}: ours {h['ours']}, {h['baseline_label']} {h['baseline']}")


if __name__ == "__main__":
    main()
