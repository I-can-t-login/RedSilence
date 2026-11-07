"""The contract between the website and an environment.

The website never imports the environment. server.py asks an EnvAdapter for sessions, and each
session hands back plain dicts ("world" once, "frame" every step). Field reference: INTEGRATION.md.
"""
from __future__ import annotations

import importlib
import traceback


class EnvSession:
    """One running world: one method, one seed, one scenario. The website opens two at once."""

    def world(self) -> dict:
        """Static map, sent once: size, terrain rows, blueprint tasks, depot, beacons, rovers."""
        raise NotImplementedError("world()")

    def frame(self) -> dict:
        """The current state, without advancing time."""
        raise NotImplementedError("frame()")

    def step(self, n: int) -> dict:
        """Advance n ticks and return frame(). Collect events from all n ticks into frame['events']."""
        raise NotImplementedError("step()")

    def control(self, cmd: dict) -> dict | None:
        """Apply a failure button, e.g. {"type": "mesh", "on": False}. May return a fresh frame."""
        raise NotImplementedError("control()")

    def close(self) -> None:
        """Free resources when the browser resets or leaves."""


class EnvAdapter:
    name = "Environment"

    def ready(self) -> bool:
        """Return True once create() works. Until then the website shows 'Waiting for the environment'."""
        return False

    def methods(self) -> list:
        """Method keys this environment can run, e.g. ["OURS", "B1", "R1", "B2", "R0", "SW", "NB"]."""
        return []

    def scenarios(self) -> list:
        """Scenario keys (strings) or {"key", "name", "watch"} dicts. Keys from web/js/config.js get their labels for free."""
        return []

    def create(self, method: str, seed: int, scenario: str) -> EnvSession:
        raise NotImplementedError("create()")


def load_adapter():
    """Import bridge.team_env.TeamEnvAdapter. Returns (adapter or None, message for the website)."""
    try:
        mod = importlib.import_module("bridge.team_env")
        adapter = mod.TeamEnvAdapter()
    except Exception as e:  # missing dependency, syntax error, ...
        traceback.print_exc()
        return None, f"bridge/team_env.py could not be loaded: {type(e).__name__}: {e}"
    try:
        if not adapter.ready():
            return adapter, "bridge/team_env.py is not filled in yet (ready() returns False)."
    except Exception as e:
        return adapter, f"bridge/team_env.py ready() failed: {e}"
    return adapter, None


# ---------------------------------------------------------------- validation helpers
def check_world(w: dict) -> list[str]:
    p = []
    for k in ("w", "h", "tasks"):
        if k not in w:
            p.append(f"world is missing '{k}'")
    if "terrain" in w and len(w["terrain"]) != w.get("h"):
        p.append("world['terrain'] should have h rows")
    for t in w.get("tasks", [])[:3]:
        for k in ("id", "x", "y", "kind"):
            if k not in t:
                p.append(f"task is missing '{k}': {t}")
    return p


def check_frame(f: dict, world: dict | None = None) -> list[str]:
    p = []
    for k in ("tick", "rovers"):
        if k not in f:
            p.append(f"frame is missing '{k}'")
    if "cells" not in f and "built" not in f:
        p.append("frame needs 'cells' (list, one entry per task: 0 empty, 1 placed, 2 bonded) or 'built' (dict task id -> state)")
    if world and isinstance(f.get("cells"), list) and len(f["cells"]) != len(world.get("tasks", [])):
        p.append("len(frame['cells']) should equal len(world['tasks'])")
    for r in f.get("rovers", [])[:2]:
        for k in ("id", "x", "y"):
            if k not in r:
                p.append(f"rover is missing '{k}': {r}")
    m = f.get("metrics", {})
    if m and "progress" not in m:
        p.append("metrics should include 'progress' (0..1) for the progress chart")
    return p
