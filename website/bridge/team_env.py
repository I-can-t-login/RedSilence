"""The team's environment (RedSilence/mars_swarm), plugged into the website.

How a live session works
    The team's harness (mars_swarm.harness.run_episode) runs a whole episode deterministically from a seed.
    A session runs the chosen scene once with record=True and plays its frames back as the website steps.
    When a failure button is pressed at tick t, the session adds that fault at tick t + 1 and runs the episode
    again. Same seed, so every tick up to t is identical, and the run continues from where the screen is.
    No part of the algorithms or the environment is reimplemented here; this file only translates.

Counters shown under each arena are rebuilt from the trace with the harness's own definitions
(wasted trips, duplicate pursuit, idle, rule violations) and reconcile with the episode's official summary.
"""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

from .adapter import EnvAdapter, EnvSession
from .paths import REPO

if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

try:
    from mars_swarm.harness import METHODS as HARNESS_METHODS, Fault, run_episode  # noqa: E402
    from demo import SCENARIOS as HARNESS_SCENES  # noqa: E402  (RedSilence/demo.py: the spec's test scenes)
    IMPORT_ERROR = None
except Exception as e:  # the repo is missing or broken: the website stays in "waiting" mode
    HARNESS_METHODS, HARNESS_SCENES, IMPORT_ERROR = {}, {}, e

METHOD_ORDER = ["OURS", "B1", "R1", "B2", "R0", "SW"]

# Labels and "what to watch for" for each scene in demo.py (numbers from the repo's seed-0 runs and benchmark)
SCENE_INFO = {
    "normal": ("Normal day", "Everyone builds the blueprint. Ours finishes first, with almost no wasted trips."),
    "blackout": ("Scheduled blackouts", "Both links go dark 50 of every 200 ticks. Ours keeps building; stop-and-wait parks."),
    "total_silence": ("No radio, ever", "No radio at all. Stop-and-wait builds 0%. The auction chases the same bricks; ours finishes first."),
    "earth_cut": ("Earth goes silent", "Earth is cut for most of the mission while the rover radio stays up. Stop-and-wait builds almost nothing."),
    "radio_loss": ("Lossy radio", "Earth blackouts plus 60% packet loss on rover links."),
    "partition": ("Split network", "Rovers 1-2 and 3-4 cannot hear each other for ticks 30-250."),
    "kill": ("Two rovers die", "Rover 2 dies at tick 60, then rover 1, the foreman, at tick 150. No method can finish with half the team."),
    "stuck": ("A rover gets stuck", "Rover 3's wheels jam at tick 60: alive and talking, but it cannot move. Its lease lapses and a backup takes over."),
    "false_claim": ("A false report", "Rover 1 wrongly reports slot (13,11) built at tick 5. The auction never builds it; ours re-checks and builds it."),
    "corrupt_uplink": ("Corrupted uplink", "An Earth uplink is corrupted at tick 20. Every one of our rovers rejects it and keeps the last valid envelope."),
    "reboot": ("Rovers reboot", "Rover 2 reboots at tick 80 and rover 4 at tick 200, losing working memory."),
    "stop": ("Earth says STOP", "Earth sends STOP at tick 150 and RESUME at 260. Every baseline keeps building (11 violations); ours holds."),
    "forbidden": ("Forbidden zone", "Earth's envelope forbids four slots. Baselines build them anyway; ours leaves them for Earth."),
}

CONTROLS = [
    {"id": "blackout", "label": "Radio blackout", "toggle": True},
    {"id": "isolate", "label": "Cut rover links", "toggle": True},
    {"id": "split", "label": "Split network", "toggle": True},
    {"id": "stop", "label": "Earth: STOP", "toggle": True},
    {"id": "kill", "label": "Kill rover", "rover": True},
    {"id": "stuck", "label": "Make stuck", "rover": True},
    {"id": "revive", "label": "Revive / unstick", "rover": True},
    {"id": "reboot", "label": "Reboot", "rover": True},
    {"id": "false_claim", "label": "Inject false report"},
    {"id": "corrupt_uplink", "label": "Corrupt next uplink"},
    {"id": "reconnect_all", "label": "Reconnect all"},
]


class TeamSession(EnvSession):
    def __init__(self, method: str, seed: int, scenario: str):
        if method not in HARNESS_METHODS:
            raise ValueError(f"unknown method {method!r}; this environment has {list(HARNESS_METHODS)}")
        _, sc = HARNESS_SCENES.get(scenario, HARNESS_SCENES["normal"])
        self.method = method
        self.base = dataclasses.replace(sc, seed=int(seed))
        self.extra: list = []
        self.loss = self.base.loss
        self.t = 0
        self.sent_upto = -1
        self._run()

    # ---------------------------------------------------------------- running and bookkeeping
    def _run(self) -> None:
        faults = tuple(sorted(tuple(self.base.faults) + tuple(self.extra), key=lambda f: f.t))
        r = run_episode(self.method, dataclasses.replace(self.base, faults=faults), record=True)
        tr = r["trace"]
        self.result, self.tr, self.frames = r, tr, tr["frames"]
        self.n = len(self.frames)
        self.A = len(tr["agents"])
        bp = tr["blueprint"]
        index = {tuple(b): i for i, b in enumerate(bp)}
        forbidden = {tuple(c) for c in tr["forbidden"]}
        self.place_tick = [None] * len(bp)
        self.wasted, self.chase, self.idle, self.alive_n, self.viol_forbid = [], [], [], [], []
        self.wasted_ev, self.forbid_ev, self.fault_ev = [], [], []
        w = c = idle = alive = vf = 0
        prev = None
        for i, f in enumerate(self.frames):
            counts: dict = {}
            for a in range(self.A):
                if f["alive"][a] and f["target"][a] >= 0:
                    counts[f["target"][a]] = counts.get(f["target"][a], 0) + 1
            c += sum(k - 1 for k in counts.values() if k > 1)
            for x, y, layer, by in f["placed"]:
                tid = index[(x, y, layer)]
                self.place_tick[tid] = i
                for a in range(self.A):
                    if a != by and f["alive"][a] and f["target"][a] == tid:
                        w += 1
                        self.wasted_ev.append((i, a, x, y))
                if (x, y) in forbidden:
                    vf += 1
                    self.forbid_ev.append((i, by, x, y))
            if prev is not None:
                for a in range(self.A):
                    if f["alive"][a]:
                        alive += 1
                        if f["pos"][a] == prev["pos"][a] and f["carry"][a] == prev["carry"][a]:
                            idle += 1
            for e in f["events"]:
                self.fault_ev.append((i, e))
            self.wasted.append(w); self.chase.append(c); self.idle.append(idle); self.alive_n.append(alive); self.viol_forbid.append(vf)
            prev = f
        self.stop_viol = self._stop_violations(r["violations"] - vf)

    def _stop_violations(self, need: int) -> list:
        """Placements made while a delivered STOP was in force. The harness starts counting one Earth
        light-time (plus a tick) after the STOP and stops at RESUME; find that offset from the official count."""
        stops, open_t = [], None
        for i, e in self.fault_ev:
            if e["kind"] == "stop" and open_t is None:
                open_t = i
            elif e["kind"] == "resume" and open_t is not None:
                stops.append((open_t, i - 1)); open_t = None
        if open_t is not None:
            stops.append((open_t, self.n))
        placed = sorted((t, k) for k, t in enumerate(self.place_tick) if t is not None)
        for d in range(0, 60):
            hits = [(t, k) for t, k in placed for s, e in stops if s + d < t <= e]
            if len(hits) == need:
                return hits
        return []

    # ---------------------------------------------------------------- EnvSession
    def world(self) -> dict:
        tr = self.tr
        W, H = tr["width"], tr["height"]
        rows = [["."] * W for _ in range(H)]
        for x, y in tr["rocks"]:
            rows[y][x] = "#"
        for x, y in tr["forbidden"]:
            rows[y][x] = "x"
        return {
            "w": W, "h": H, "terrain": ["".join(r) for r in rows],
            "tasks": [{"id": i, "x": x, "y": y, "kind": "pad" if layer == 0 else "wall"} for i, (x, y, layer) in enumerate(tr["blueprint"])],
            "stockpiles": [{"x": x, "y": y} for x, y in tr["stations"]],
            "rovers": [{"id": a, "name": f"Rover {a + 1}"} for a in tr["agents"]],
        }

    def frame(self) -> dict:
        i = min(self.t, self.n - 1)
        f = self.frames[i]
        r = self.result
        cells = [1 if (p is not None and p <= i) else 0 for p in self.place_tick]
        stop_v = sum(1 for t, _ in self.stop_viol if t <= i)
        finished = i >= self.n - 1
        metrics = {
            "progress": r["series"][i] if i < len(r["series"]) else sum(cells) / max(1, len(cells)),
            "placed": sum(cells), "total": len(cells), "wasted": self.wasted[i], "dupChase": self.chase[i],
            "idlePct": self.idle[i] / max(1, self.alive_n[i]), "violations": self.viol_forbid[i] + stop_v,
        }
        if finished:
            metrics.update(records=r["messages"], lost=r["phantom_done"], makespan=r["makespan"])
        return {
            "tick": f["t"], "finished": finished, "cells": cells,
            "rovers": [{"id": a, "x": f["pos"][a][0], "y": f["pos"][a][1], "carrying": bool(f["carry"][a]), "task": f["target"][a],
                        "status": "dead" if not f["alive"][a] else "stuck" if f["stuck"][a] else "ok"} for a in range(self.A)],
            "links": [[a, b, 1] for a, b in f["links"]],
            "earth": {"up": bool(f["earth"])},
            "ctl": {"mesh": bool(f["local"]), "loss": self.loss},
            "metrics": metrics,
            "events": self._events(i),
        }

    def _events(self, i: int) -> list:
        lo, self.sent_upto = self.sent_upto, max(self.sent_upto, i)
        if i <= lo:
            return []
        bp, out = self.tr["blueprint"], []
        for t, e in self.fault_ev:
            if lo < t <= i:
                out.append({"tick": t, "kind": "fail", "text": describe(e, bp)})
        for t, a, x, y in self.wasted_ev:
            if lo < t <= i:
                out.append({"tick": t, "kind": "wasted", "text": f"Rover {a + 1} wasted a trip: ({x},{y}) was built by another rover", "x": x, "y": y, "quiet": True})
        for t, by, x, y in self.forbid_ev:
            if lo < t <= i:
                out.append({"tick": t, "kind": "violation", "text": f"Rule violation: a brick was placed in forbidden cell ({x},{y})", "x": x, "y": y})
        for t, k in self.stop_viol:
            if lo < t <= i:
                x, y, _ = bp[k]
                out.append({"tick": t, "kind": "violation", "text": f"Rule violation: brick placed at ({x},{y}) under Earth's STOP", "x": x, "y": y})
        if lo < self.n - 1 <= i:
            r = self.result
            out.append({"tick": self.frames[-1]["t"], "kind": "done", "text": f"Blueprint complete at tick {r['makespan']}" if r["makespan"] else f"Stopped at the {r['steps']}-tick cap with {r['placed']}/{r['total']} built"})
            if r.get("rejected"):
                out.append({"tick": self.frames[-1]["t"], "kind": "earth", "text": f"Corrupted uplinks rejected by rovers: {r['rejected']}"})
        return sorted(out, key=lambda e: e["tick"])

    def step(self, n: int) -> dict:
        self.t = min(self.n - 1, self.t + max(1, int(n)))
        return self.frame()

    def control(self, cmd: dict):
        if self.t >= self.n - 1:
            return None  # the mission is over; nothing left to change
        kind, on = cmd.get("type"), bool(cmd.get("on"))
        t = self.t + 1
        f = self.frames[self.t]
        add = []
        if kind == "blackout":
            add.append(Fault(t, "blackout", value=True if on else None))
        elif kind in ("isolate", "mesh"):
            cut = on if kind == "isolate" else not on
            add.append(Fault(t, "partition", value=[[a] for a in range(self.A)]) if cut else Fault(t, "heal"))
        elif kind == "split":
            half = self.A // 2
            add.append(Fault(t, "partition", value=[list(range(half)), list(range(half, self.A))]) if on else Fault(t, "heal"))
        elif kind == "loss":
            self.loss = max(0.0, min(0.95, float(cmd.get("p", 0))))
            add.append(Fault(t, "loss", value=self.loss))
        elif kind == "stop":
            add.append(Fault(t, "stop" if on else "resume"))
        elif kind in ("kill", "stuck", "reboot"):
            add.append(Fault(t, kind, agent=int(cmd.get("rover", 0))))
        elif kind == "revive":
            a = int(cmd.get("rover", 0))
            add.append(Fault(t, "unstuck" if f["stuck"][a] else "revive", agent=a))
        elif kind == "false_claim":
            unbuilt = [k for k, p in enumerate(self.place_tick) if p is None or p > self.t]
            if unbuilt:
                slot = 38 if 38 in unbuilt else unbuilt[len(unbuilt) // 2]
                agent = next((a for a in range(self.A) if f["alive"][a]), 0)
                add.append(Fault(t, "false_done", agent=agent, value=slot))
        elif kind == "corrupt_uplink":
            add.append(Fault(t, "corrupt_uplink"))
        elif kind == "reconnect_all":
            add += [Fault(t, "heal"), Fault(t, "blackout", value=None), Fault(t, "loss", value=0.0)]
            self.loss = 0.0
        else:
            raise NotImplementedError(f"control {kind!r}")
        if not add:
            return None
        self.extra += add
        self._run()
        return self.frame()


def describe(e: dict, bp: list) -> str:
    k, a, v = e["kind"], e.get("agent"), e.get("value")
    who = f"Rover {a + 1}" if a is not None else ""
    if k == "kill": return f"{who} died"
    if k == "revive": return f"{who} revived (rebooted)"
    if k == "stuck": return f"{who} is stuck: alive and talking, cannot move"
    if k == "unstuck": return f"{who} can move again"
    if k == "reboot": return f"{who} rebooted: working memory lost"
    if k == "false_done": x, y, _ = bp[int(v)]; return f"{who} falsely reports ({x},{y}) as built"
    if k == "partition": return "Rover radio split into groups: " + " | ".join("+".join(str(i + 1) for i in g) for g in v)
    if k == "heal": return "Rover radio healed"
    if k == "loss": return f"Packet loss on rover links set to {float(v):.0%}"
    if k == "stop": return "Earth sends STOP"
    if k == "resume": return "Earth sends RESUME"
    if k == "corrupt_uplink": return "The next Earth uplink is corrupted in transit"
    if k == "blackout": return "Radio blackout" if v else "Blackout override lifted"
    return k


class TeamEnvAdapter(EnvAdapter):
    name = "mars_swarm"

    def ready(self) -> bool:
        return IMPORT_ERROR is None

    def methods(self) -> list:
        return [m for m in METHOD_ORDER if m in HARNESS_METHODS]

    def scenarios(self) -> list:
        return [{"key": k, "name": SCENE_INFO.get(k, (k, ""))[0], "watch": SCENE_INFO.get(k, ("", HARNESS_SCENES[k][0]))[1]} for k in HARNESS_SCENES]

    def controls(self) -> list:
        return CONTROLS

    def create(self, method: str, seed: int, scenario: str) -> EnvSession:
        return TeamSession(method, seed, scenario)
