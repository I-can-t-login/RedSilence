"""Named failure scenarios (the spec's test scenes), run side by side for every method on the same seed.

    PYTHONPATH=. python3 demo.py --list
    PYTHONPATH=. python3 demo.py kill false_claim stop
    PYTHONPATH=. python3 demo.py all --trace       # also writes results/traces/<scenario>/<method>.json

The traces are the per-tick frames a future visual demo will play back. The format
is documented in README.md.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from typing import Dict

from mars_swarm.harness import METHODS, Fault, Scenario, run_episode

# Task ids follow (layer, y, x) order. In the default 8 x 6 blueprint, id = (y - 7) * 8 + (x - 7).
SCENARIOS: Dict[str, tuple] = {
    "normal": ("All links up: everyone builds the blueprint",
               Scenario(outage_length=0)),
    "blackout": ("Scheduled blackouts of both links (50 of every 200 ticks)",
                 Scenario(outage_length=50)),
    "earth_cut": ("Earth link cut for most of the mission; rover radio stays up (mode A)",
                  Scenario(mode="A", outage_length=0, faults=(Fault(40, "blackout", value=True),))),
    "radio_loss": ("Earth blackouts plus 60% packet loss on rover links",
                   Scenario(mode="A", outage_length=50, loss=0.6)),
    "total_silence": ("No radio at all, ever (mode B, L = period)",
                      Scenario(outage_length=200)),
    "partition": ("Rovers {0,1} and {2,3} cannot hear each other for ticks 30-250",
                  Scenario(outage_length=0, faults=(Fault(30, "partition", value=[[0, 1], [2, 3]]),
                                                    Fault(250, "heal")))),
    "kill": ("Rover 1 dies at tick 60, then rover 0 (the foreman) at tick 150",
             Scenario(outage_length=50, faults=(Fault(60, "kill", agent=1), Fault(150, "kill", agent=0)))),
    "stuck": ("Rover 2's wheels jam at tick 60: alive and talking, but it cannot move",
              Scenario(outage_length=50, faults=(Fault(60, "stuck", agent=2),))),
    "false_claim": ("Rover 0's camera wrongly reports slot (13,11) built at tick 5",
                    Scenario(outage_length=50, faults=(Fault(5, "false_done", agent=0, value=38),))),
    "corrupt_uplink": ("An Earth uplink is corrupted in transit at tick 20 (Earth link up)",
                       Scenario(mode="A", outage_length=0, faults=(Fault(20, "corrupt_uplink"),))),
    "reboot": ("Rover 1 reboots at tick 80 and rover 3 at tick 200 (working memory lost)",
               Scenario(outage_length=50, faults=(Fault(80, "reboot", agent=1), Fault(200, "reboot", agent=3)))),
    "stop": ("Earth sends STOP at tick 150 and RESUME at tick 260 (Earth link up, mode A)",
             Scenario(mode="A", outage_length=0, faults=(Fault(150, "stop"), Fault(260, "resume")))),
    "forbidden": ("An unknown object: Earth's envelope forbids slots (9..10, 9..10)",
                  Scenario(outage_length=50, forbidden=((9, 9), (10, 9), (9, 10), (10, 10)))),
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenarios", nargs="*", default=["all"])
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--methods", nargs="+", default=list(METHODS), choices=list(METHODS))
    ap.add_argument("--trace", action="store_true", help="write per-tick traces for a visual demo")
    ap.add_argument("--out", default="results/traces")
    args = ap.parse_args(argv)

    if args.list:
        for name, (text, _) in SCENARIOS.items():
            print(f"{name:15} {text}")
        return 0
    names = list(SCENARIOS) if "all" in args.scenarios else args.scenarios
    unknown = [n for n in names if n not in SCENARIOS]
    if unknown:
        ap.error(f"unknown scenario(s): {', '.join(unknown)} (see --list)")

    cols = ["completion", "makespan", "wasted_trips", "chase_steps", "idle_ratio", "messages",
            "violations", "blocked_actions", "rejected"]
    for name in names:
        text, scenario = SCENARIOS[name]
        scenario = replace(scenario, seed=args.seed)
        print(f"\n== {name}: {text}")
        print(f"{'method':>6} " + " ".join(f"{c:>15}" for c in cols) + "  recoveries")
        for method in args.methods:
            r = run_episode(method, scenario, record=args.trace)
            cells = []
            for c in cols:
                v = r[c]
                cells.append(f"{v:>15.3f}" if isinstance(v, float) else f"{str(v):>15}")
            rec = ", ".join(f"rover {x['agent']}: task {x['task']} built after {x['built_after']}" for x in r["recoveries"])
            print(f"{method:>6} " + " ".join(cells) + ("  " + rec if rec else ""))
            if args.trace:
                folder = os.path.join(args.out, name)
                os.makedirs(folder, exist_ok=True)
                trace = dict(r.pop("trace"), summary={k: v for k, v in r.items() if k != "series"}, series=r["series"])
                with open(os.path.join(folder, f"{method}.json"), "w") as f:
                    json.dump(trace, f, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
