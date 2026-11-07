"""Record a run to a file the website can play back (Proof sheet > Recorded run > Load run).

Useful as a backup for the pitch if the live environment misbehaves on the day.

    python -m bridge.record --methods OURS,B1 --scenario mesh_cut --seed 1 --ticks 600 --every 2 --out results/run.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .adapter import load_adapter


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--methods", default="OURS,B1")
    ap.add_argument("--scenario", default="normal")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--ticks", type=int, default=600)
    ap.add_argument("--every", type=int, default=2, help="keep one frame every N ticks")
    ap.add_argument("--out", default="results/run.json")
    a = ap.parse_args()

    adapter, msg = load_adapter()
    if adapter is None or msg:
        raise SystemExit(f"Not ready: {msg}")
    world, runs = None, {}
    for m in a.methods.split(","):
        s = adapter.create(m, a.seed, a.scenario)
        world = world or s.world()
        frames = [s.frame()]
        for _ in range(0, a.ticks, a.every):
            f = s.step(a.every)
            frames.append(f)
            if f.get("finished"):
                break
        runs[m] = frames
        s.close()
        print(f"{m}: {len(frames)} frames")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = {"format": "redsilence-replay/1", "scenario": a.scenario, "seed": a.seed, "world": world, "runs": runs}
    out.write_text(json.dumps(doc, separators=(",", ":"), default=lambda o: o.tolist() if hasattr(o, "tolist") else list(o)), encoding="utf-8")
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
