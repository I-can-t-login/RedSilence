"""Check bridge/team_env.py without opening the browser.

    python -m bridge.check [--method OURS] [--scenario normal] [--ticks 30]
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from .adapter import check_frame, check_world, load_adapter


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--method", default="OURS")
    ap.add_argument("--scenario", default="normal")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--ticks", type=int, default=30)
    a = ap.parse_args()

    adapter, msg = load_adapter()
    if adapter is None or msg:
        print("Not ready:", msg)
        return 1
    print(f"Adapter: {adapter.name}\n  methods:   {adapter.methods()}\n  scenarios: {adapter.scenarios()}")
    s = adapter.create(a.method, a.seed, a.scenario)
    world = s.world()
    problems = check_world(world)
    f = s.frame()
    problems += check_frame(f, world)
    t0 = time.perf_counter()
    for _ in range(a.ticks):
        f = s.step(1)
    dt = (time.perf_counter() - t0) / max(1, a.ticks) * 1000
    problems += check_frame(f, world)
    for cmd in ({"type": "mesh", "on": False}, {"type": "mesh", "on": True}):
        s.control(cmd)
    json.dumps(f, default=lambda o: o.tolist() if hasattr(o, "tolist") else list(o))  # must be JSON-able
    s.close()
    print(f"  {len(world.get('tasks', []))} tasks, {len(f.get('rovers', []))} rovers, tick {f.get('tick')}, {dt:.2f} ms per tick")
    if problems:
        print("Problems:")
        for p in dict.fromkeys(problems):
            print("  -", p)
        return 1
    print("All good. Start the website and the demo will go live.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
