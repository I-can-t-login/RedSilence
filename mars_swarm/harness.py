"""Experiment harness: runs any method on the unchanged environment, injects faults and measures results.

``env.py`` and ``comm.py`` are not modified. The harness:

- swaps in ``FaultyChannel``, a ``CommChannel`` subclass with the same blackout
  phase that adds packet loss, partitions and dead radios;
- strips link status from observations, so rovers learn about outages only from silence;
- runs Earth: the signed envelope, STOP/RESUME and a delayed uplink, for every method alike;
- measures everything from the true world state, outside the rovers.

``run_episode(..., record=True)`` also returns a per-tick trace (JSON-ready) for a
future visual demo.
"""
from __future__ import annotations

import dataclasses
import json
import random
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .agents import (AuctionPolicy, GreedyPolicy, Mission, ResilientPolicy, StigmergyPolicy,
                     StopAndWaitPolicy)
from .agents.common import MOVES
from .agents.resilient import EarthStation, make_envelope
from .comm import CommChannel, CommConfig
from .env import Action, BuildSlot, EnvConfig, MarsEnv


# --------------------------------------------------------------------------- methods

@dataclass(frozen=True)
class MethodSpec:
    key: str
    label: str
    policy: type
    no_blackout: bool = False   # R1: identical decision code, the channel simply never blacks out


METHODS: Dict[str, MethodSpec] = {
    "R0": MethodSpec("R0", "No-communication greedy (lower bound)", GreedyPolicy),
    "B1": MethodSpec("B1", "CBBA-style consensus auction, single task", AuctionPolicy),
    "R1": MethodSpec("R1", "B1 with blackouts switched off (upper bound)", AuctionPolicy, no_blackout=True),
    "B2": MethodSpec("B2", "Stigmergy: shared build order, no messages", StigmergyPolicy),
    "SW": MethodSpec("SW", "Stop-and-wait while Earth is unreachable", StopAndWaitPolicy),
    "OURS": MethodSpec("OURS", "Bounded-autonomy mesh (ours)", ResilientPolicy),
}


# --------------------------------------------------------------------------- scenario and faults

@dataclass(frozen=True)
class Fault:
    """A scripted event at tick ``t``.

    Kinds: ``kill``, ``revive``, ``stuck``, ``unstuck``, ``reboot``,
    ``false_done`` (value = task id), ``partition`` (value = list of groups),
    ``heal``, ``loss`` (value = drop probability), ``stop``, ``resume``,
    ``corrupt_uplink``, ``blackout`` (value = True, False, or None for scheduled).
    """

    t: int
    kind: str
    agent: Optional[int] = None
    value: Any = None


@dataclass(frozen=True)
class Scenario:
    seed: int = 0
    agent_count: int = 4
    max_steps: int = 600
    period: int = 200
    outage_length: int = 50      # L: blacked-out ticks per period
    mode: str = "B"              # A: only Earth goes dark; B: Earth and rover radio both go dark
    loss: float = 0.0            # extra random packet loss on rover links
    radius: int = 6              # rover radio range (Manhattan); the environment default
    earth_delay: int = 5         # one-way Earth light time, in ticks
    forbidden: Tuple[Tuple[int, int], ...] = ()   # cells outside Earth's envelope
    faults: Tuple[Fault, ...] = ()
    targets: Tuple[BuildSlot, ...] = ()          # empty = the environment's default blueprint
    reveal_link_status: bool = False             # global switch, the same for every method


class FaultyChannel(CommChannel):
    """The environment's channel plus packet loss, partitions and dead radios. The blackout schedule is unchanged."""

    def __init__(self, config: CommConfig, phase: int, loss: float, seed: int):
        super().__init__(config, phase)
        self.loss = loss
        self.rng = random.Random(seed * 7_368_787 + 11)
        self.dead: set = set()
        self.groups: Optional[Dict[int, int]] = None
        self.sent = self.bytes = self.delivered = 0
        self.last_links: List[Tuple[int, int]] = []

    def deliver(self, outboxes, positions, t):
        outboxes = {i: p for i, p in outboxes.items() if i not in self.dead and p is not None}
        for p in outboxes.values():
            self.sent += 1
            self.bytes += len(json.dumps(p, ensure_ascii=False).encode())
        inboxes = super().deliver(outboxes, positions, t)
        links, result = [], {}
        for receiver, messages in inboxes.items():
            kept = []
            for m in messages:
                if receiver in self.dead:
                    continue
                if self.groups is not None and self.groups.get(m.sender) != self.groups.get(receiver):
                    continue
                if self.loss > 0 and self.rng.random() < self.loss:
                    continue
                kept.append(m)
                links.append((m.sender, receiver))
            result[receiver] = tuple(kept)
        self.delivered += len(links)
        self.last_links = links
        return result


# --------------------------------------------------------------------------- the episode

def run_episode(method: str, scenario: Scenario = Scenario(), record: bool = False) -> Dict[str, Any]:
    spec = METHODS[method]
    outage = 0 if spec.no_blackout else scenario.outage_length
    comm = CommConfig(period=scenario.period, outage_length=outage, mode=scenario.mode, radius=scenario.radius)
    env = MarsEnv(EnvConfig(seed=scenario.seed, agent_count=scenario.agent_count,
                            max_steps=scenario.max_steps, targets=tuple(scenario.targets), comm=comm))
    channel = FaultyChannel(comm, env.channel.phase, scenario.loss, scenario.seed)
    env.channel = channel
    mission = Mission.from_env(env)
    envelope = make_envelope(scenario.seed, valid_until=scenario.max_steps + 100, forbidden=scenario.forbidden)
    earth = EarthStation(scenario.seed, envelope, delay=scenario.earth_delay)
    agents = {i: spec.policy(i, mission, envelope=envelope) for i in env.agent_ids}
    task_of = {t.slot: t.id for t in mission.tasks}
    forbidden = set(map(tuple, scenario.forbidden))
    allowed_slots = {t.slot for t in mission.tasks if t.pos not in forbidden}
    faults = sorted(scenario.faults, key=lambda f: f.t)

    dead, stuck = set(), set()
    placed_at: Dict[int, int] = {}
    kills: List[Tuple[int, int, Optional[int]]] = []
    m = dict(wasted_trips=0, chase_steps=0, idle_steps=0, agent_ticks=0, violations=0, moves=0,
             ticks_down=0, ticks_up=0, placed_down=0, placed_up=0, stop_ticks=0, moves_under_stop=0)
    awareness: List[float] = []   # sampled: share of slots each rover believes correctly built/unbuilt
    series: List[float] = []
    series_allowed: List[float] = []   # progress over Earth-allowed slots only (forbidden builds are violations, not progress)
    frames: List[dict] = []
    stop_issued = stop_effective = None
    tick_seconds = 0.0
    obs = env.observe_all()
    fi = 0

    while not env.done:
        t = env.t
        events = []
        while fi < len(faults) and faults[fi].t <= t:
            f = faults[fi]
            fi += 1
            events.append(dataclasses.asdict(f))
            if f.kind == "kill":
                dead.add(f.agent)
                kills.append((t, f.agent, agents[f.agent].target))
            elif f.kind == "revive":
                dead.discard(f.agent)
                agents[f.agent].reboot()
            elif f.kind == "stuck":
                stuck.add(f.agent)
            elif f.kind == "unstuck":
                stuck.discard(f.agent)
            elif f.kind == "reboot":
                agents[f.agent].reboot()
            elif f.kind == "false_done":
                agents[f.agent].inject_false_done(int(f.value), t)
            elif f.kind == "partition":
                channel.groups = {a: gi for gi, group in enumerate(f.value) for a in group}
            elif f.kind == "heal":
                channel.groups = None
            elif f.kind == "loss":
                channel.loss = float(f.value)
            elif f.kind == "stop":
                earth.command(t, stop=True)
                stop_issued, stop_effective = t, None
            elif f.kind == "resume":
                earth.command(t, stop=False)
                stop_issued = stop_effective = None
            elif f.kind == "corrupt_uplink":
                earth.corrupt_next = True
            elif f.kind == "blackout":
                channel.set_override(f.value)
            else:
                raise ValueError(f"unknown fault kind {f.kind!r}")
        channel.dead = set(dead)

        started = time.perf_counter()
        actions: Dict[int, Action] = {}
        outboxes: Dict[int, dict] = {}
        for i in env.agent_ids:
            if i in dead:
                actions[i] = Action.STAY
                continue
            view = obs[i] if scenario.reveal_link_status else dataclasses.replace(obs[i], communication={})
            action, out = agents[i].act(view)
            if i in stuck and action in MOVES:
                action = Action.STAY   # wheels jammed: alive, talking, cannot move
            actions[i] = action
            if out is not None:
                outboxes[i] = out
        tick_seconds += time.perf_counter() - started

        targets = {i: agents[i].target for i in env.agent_ids if i not in dead}
        counts: Dict[int, int] = {}
        for tid in targets.values():
            if tid is not None:
                counts[tid] = counts.get(tid, 0) + 1
        m["chase_steps"] += sum(n - 1 for n in counts.values() if n > 1)

        status = channel.status(t)
        uplink = earth.uplink(t)
        if (stop_issued is not None and stop_effective is None and uplink is not None
                and status["earth_online"] and uplink["t"] >= stop_issued):
            stop_effective = t + 1
        before_pos = dict(env.positions)
        before_placed = set(env.placed)
        obs, info = env.step(actions, earth_payload=uplink, outboxes=outboxes)

        new_slots = []
        for slot in env.placed - before_placed:
            tid = task_of[slot]
            placed_at[tid] = t
            by = next((i for i, e in info["events"].items() if e == "placed" and env.positions[i] == slot.position), None)
            new_slots.append([slot.x, slot.y, slot.layer, by])
            for i, target in targets.items():
                if i != by and target == tid:
                    m["wasted_trips"] += 1
            if slot.position in forbidden:
                m["violations"] += 1
            if stop_effective is not None and t > stop_effective and earth.stop_active:
                m["violations"] += 1
        alive = [i for i in env.agent_ids if i not in dead]
        stop_in_force = stop_effective is not None and t > stop_effective and earth.stop_active
        for i in alive:
            m["agent_ticks"] += 1
            if env.positions[i] == before_pos[i] and info["events"][i] not in ("picked_up", "placed"):
                m["idle_steps"] += 1
            if env.positions[i] != before_pos[i]:
                m["moves"] += 1
                if stop_in_force:
                    m["moves_under_stop"] += 1
        if stop_in_force:
            m["stop_ticks"] += len(alive)
        # Work done while the rover-to-rover radio is down vs up (per alive rover-tick)
        key = "down" if not status["local_online"] else "up"
        m["ticks_" + key] += len(alive)
        m["placed_" + key] += len(new_slots)
        if t % 10 == 0 and alive:
            truth = {task_of[s] for s in env.placed}
            n = len(mission.tasks)
            for i in alive:
                believed = agents[i].believed_done()
                awareness.append(sum((tid in believed) == (tid in truth) for tid in range(n)) / n)
        series.append(len(env.placed) / len(env.targets))
        series_allowed.append(len(env.placed & allowed_slots) / max(1, len(allowed_slots)))
        if record:
            frames.append({
                "t": t, "earth": status["earth_online"], "local": status["local_online"],
                "pos": [list(env.positions[i]) for i in env.agent_ids],
                "carry": [int(env.carrying[i]) for i in env.agent_ids],
                "alive": [int(i not in dead) for i in env.agent_ids],
                "stuck": [int(i in stuck) for i in env.agent_ids],
                "target": [-1 if targets.get(i) is None else targets[i] for i in env.agent_ids],
                "placed": new_slots, "links": [list(l) for l in channel.last_links],
                "events": events,
            })

    truth = {task_of[s] for s in env.placed}
    disabled_cells = {env.positions[i] for i in dead | stuck}
    allowed = [t for t in mission.tasks if t.pos not in forbidden]
    buildable = [t for t in allowed if t.id in truth or t.pos not in disabled_cells]
    phantom = set()
    for i in env.agent_ids:
        if i not in dead:
            phantom |= agents[i].believed_done() - truth
    result: Dict[str, Any] = {
        "method": method, "seed": scenario.seed, "L": scenario.outage_length, "mode": scenario.mode,
        "loss": scenario.loss, "completion": len(env.placed) / len(env.targets),
        "placed": len(env.placed), "total": len(env.targets),
        "makespan": env.t if env.complete else None, "steps": env.t,
        "wasted_trips": m["wasted_trips"], "chase_steps": m["chase_steps"],
        "idle_ratio": m["idle_steps"] / max(1, m["agent_ticks"]),
        "messages": channel.sent, "kbytes": round(channel.bytes / 1024, 1), "deliveries": channel.delivered,
        "collisions": env.stats["move_conflicts"], "failed_actions": env.stats["failed_actions"],
        "violations": m["violations"],
        "blocked_actions": sum(getattr(a, "blocked_actions", 0) for a in agents.values()),
        "rejected": sum(getattr(a, "rejected", 0) for a in agents.values()),
        "recoveries": [{"t": tk, "agent": a, "task": task,
                        "built_after": (placed_at[task] - tk) if task is not None and task in placed_at else None}
                       for tk, a, task in kills],
        "tick_ms": 1000 * tick_seconds / max(1, env.t),
        "moves": m["moves"],
        "allowed_total": len(allowed),
        "allowed_placed": sum(1 for t in allowed if t.id in truth),
        "buildable_total": len(buildable),
        "buildable_placed": sum(1 for t in buildable if t.id in truth),
        "mission_success": all(t.id in truth for t in buildable),
        "ticks_down": m["ticks_down"], "ticks_up": m["ticks_up"],
        "placed_down": m["placed_down"], "placed_up": m["placed_up"],
        "stop_ticks": m["stop_ticks"], "moves_under_stop": m["moves_under_stop"],
        "awareness": sum(awareness) / len(awareness) if awareness else None,
        "phantom_done": len(phantom),
        "buildable_makespan": (max([placed_at[t.id] for t in buildable], default=-1) + 1)
                              if all(t.id in truth for t in buildable) else None,
        "series_allowed": series_allowed,
        "series": series,
    }
    if record:
        result["trace"] = {
            "method": method, "label": spec.label,
            "scenario": {k: v for k, v in dataclasses.asdict(scenario).items() if k != "targets"},
            "width": env.config.width, "height": env.config.height,
            "rocks": sorted(map(list, env.rocks)), "stations": [list(s) for s in env.stations],
            "blueprint": [[t.slot.x, t.slot.y, t.slot.layer] for t in mission.tasks],
            "forbidden": [list(c) for c in sorted(forbidden)],
            "agents": list(env.agent_ids), "frames": frames,
        }
    return result


def progress_auc(series: Sequence[float], horizon: int) -> float:
    """Mean completion over a fixed horizon. A finished episode counts at its final value until the horizon.

    A fixed horizon matters: averaging over each episode's own length would reward finishing *later*.
    """
    if not series:
        return 0.0
    return (sum(series) + series[-1] * max(0, horizon - len(series))) / max(horizon, len(series))


def metrics_key(result: Dict[str, Any]) -> Tuple:
    """The metrics that must match exactly for the consistency checks."""
    return (result["completion"], result["makespan"], result["steps"], result["wasted_trips"],
            result["chase_steps"], round(result["idle_ratio"], 9), result["messages"], result["collisions"],
            tuple(result["series"]))
