"""Small deterministic 2-D construction environment."""
from __future__ import annotations

import random
from dataclasses import dataclass
from enum import Enum
from typing import Dict, Iterable, List, Mapping, Optional, Set, Tuple

from .comm import CommChannel, CommConfig, Position, distance


class Action(str, Enum):
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"
    STAY = "stay"
    PICKUP = "pickup"
    PLACE = "place"

    @classmethod
    def parse(cls, value: "Action | str") -> "Action":
        if isinstance(value, cls):
            return value
        try:
            return cls(value.lower())
        except (AttributeError, ValueError) as exc:
            raise ValueError(f"unknown action: {value!r}") from exc


@dataclass(frozen=True, order=True)
class BuildSlot:
    x: int
    y: int
    layer: int = 0

    @property
    def position(self) -> Position:
        return (self.x, self.y)


@dataclass(frozen=True)
class EnvConfig:
    width: int = 20
    height: int = 20
    agent_count: int = 4
    max_steps: int = 600
    visibility_radius: int = 6
    rocks: frozenset[Position] = frozenset()
    stations: Tuple[Position, ...] = ((1, 1), (18, 18))
    targets: Tuple[BuildSlot, ...] = ()
    seed: int = 0
    comm: CommConfig = CommConfig()


@dataclass(frozen=True)
class Observation:
    agent_id: int
    t: int
    position: Position
    carrying: bool
    blueprint: Tuple[BuildSlot, ...]
    visible_rocks: frozenset[Position]
    visible_agents: Tuple[Tuple[int, Position], ...]
    visible_placed: frozenset[BuildSlot]
    inbox: Tuple[object, ...]
    communication: Mapping[str, bool]


class MarsEnv:
    """Synchronous environment; all agents act against the same pre-step state."""

    def __init__(self, config: Optional[EnvConfig] = None):
        self.config = config or EnvConfig()
        self._validate_config()
        self._rng = random.Random(self.config.seed)
        self.targets = self._make_targets()
        self.rocks = self._make_rocks()
        self.stations = tuple(self.config.stations)
        self.agent_ids = tuple(range(self.config.agent_count))
        self.channel = CommChannel(self.config.comm, phase=self._rng.randrange(self.config.comm.period))
        self.reset()

    def _validate_config(self) -> None:
        c = self.config
        if c.width < 3 or c.height < 3 or c.agent_count < 1 or c.max_steps < 1:
            raise ValueError("invalid dimensions, agent count, or step limit")
        if c.visibility_radius < 0:
            raise ValueError("visibility_radius must be nonnegative")
        for p in c.stations:
            if not self._inside(p):
                raise ValueError(f"station outside map: {p}")
        for s in c.targets:
            if s.layer not in (0, 1) or not self._inside(s.position):
                raise ValueError(f"invalid target slot: {s}")

    def _inside(self, p: Position) -> bool:
        return 0 <= p[0] < self.config.width and 0 <= p[1] < self.config.height

    def _make_targets(self) -> Tuple[BuildSlot, ...]:
        if self.config.targets:
            result = tuple(sorted(set(self.config.targets)))
        else:
            # A compact 8 x 6 footprint with a deterministic upper layer.
            result = tuple(BuildSlot(x, y, 0) for y in range(7, 13) for x in range(7, 15))
            # First iteration uses a single-layer 48-slot blueprint.
        if not result:
            raise ValueError("blueprint must contain at least one slot")
        by_position: Dict[Position, Set[int]] = {}
        for slot in result:
            by_position.setdefault(slot.position, set()).add(slot.layer)
        for pos, layers in by_position.items():
            if 1 in layers and 0 not in layers:
                raise ValueError(f"upper layer lacks base at {pos}")
        return result

    def _make_rocks(self) -> frozenset[Position]:
        if self.config.rocks:
            rocks = set(self.config.rocks)
        else:
            reserved = set(self.config.stations) | {s.position for s in self.targets}
            reserved |= {(1, 2), (2, 1), (self.config.width - 2, self.config.height - 1)}
            candidates = [
                (x, y) for y in range(self.config.height) for x in range(self.config.width)
                if (x, y) not in reserved and (x + y) % 7 == 0
            ]
            self._rng.shuffle(candidates)
            rocks = set(candidates[:18])
        if any(not self._inside(p) for p in rocks):
            raise ValueError("rock outside map")
        if rocks & set(self.config.stations) or rocks & {s.position for s in self.targets}:
            raise ValueError("rock overlaps station or target")
        return frozenset(rocks)

    def reset(self) -> Dict[int, Observation]:
        starts = ((1, 1), (1, 2), (2, 1), (2, 2), (self.config.width - 2, 1),
                  (self.config.width - 2, 2), (1, self.config.height - 2),
                  (2, self.config.height - 2))
        if self.config.agent_count > len(starts):
            raise ValueError("agent_count exceeds supported deterministic starts")
        if any(p in self.rocks for p in starts[:self.config.agent_count]):
            raise ValueError("start overlaps rock")
        self.t = 0
        self.positions = {i: starts[i] for i in self.agent_ids}
        self.carrying = {i: False for i in self.agent_ids}
        self.placed: Set[BuildSlot] = set()
        self.inboxes = {i: () for i in self.agent_ids}
        self.stats = {"move_conflicts": 0, "duplicate_place_attempts": 0,
                      "failed_actions": 0, "idle_steps": 0}
        self.done = False
        return self.observe_all()

    @property
    def complete(self) -> bool:
        return len(self.placed) == len(self.targets)

    def _visible(self, p: Position) -> bool:
        return distance(p, self.positions[self._observing_agent]) <= self.config.visibility_radius

    def observe(self, agent_id: int) -> Observation:
        if agent_id not in self.positions:
            raise KeyError(agent_id)
        self._observing_agent = agent_id
        p = self.positions[agent_id]
        visible_agents = tuple(sorted((i, q) for i, q in self.positions.items()
                                      if i != agent_id and distance(p, q) <= self.config.visibility_radius))
        return Observation(agent_id, self.t, p, self.carrying[agent_id], self.targets,
                           frozenset(q for q in self.rocks if distance(p, q) <= self.config.visibility_radius),
                           visible_agents,
                           frozenset(s for s in self.placed if distance(p, s.position) <= self.config.visibility_radius),
                           tuple(self.inboxes[agent_id]), self.channel.status(self.t))

    def observe_all(self) -> Dict[int, Observation]:
        return {i: self.observe(i) for i in self.agent_ids}

    def _slot_at(self, p: Position) -> Optional[BuildSlot]:
        candidates = [s for s in self.targets if s.position == p and s not in self.placed]
        if not candidates:
            return None
        candidates.sort(key=lambda s: s.layer)
        slot = candidates[0]
        if slot.layer == 1 and BuildSlot(slot.x, slot.y, 0) not in self.placed:
            return None
        return slot

    def step(self, actions: Mapping[int, Action | str], earth_payload: object = None,
             outboxes: Optional[Mapping[int, object]] = None):
        if self.done:
            raise RuntimeError("episode is already done")
        parsed = {i: Action.parse(actions.get(i, Action.STAY)) for i in self.agent_ids}
        unknown = set(actions) - set(self.agent_ids)
        if unknown:
            raise ValueError(f"unknown agent IDs: {sorted(unknown)}")
        old_positions = dict(self.positions)
        next_inboxes = self.channel.deliver(outboxes or {}, old_positions, self.t)
        if earth_payload is not None:
            earth = self.channel.deliver_earth(earth_payload, self.agent_ids, self.t)
            next_inboxes = {i: next_inboxes[i] + earth[i] for i in self.agent_ids}
        proposed = dict(old_positions)
        deltas = {Action.UP: (0, -1), Action.DOWN: (0, 1), Action.LEFT: (-1, 0), Action.RIGHT: (1, 0)}
        for i, action in parsed.items():
            if action in deltas:
                dx, dy = deltas[action]
                q = (old_positions[i][0] + dx, old_positions[i][1] + dy)
                if self._inside(q) and q not in self.rocks:
                    proposed[i] = q
        destinations: Dict[Position, List[int]] = {}
        for i, q in proposed.items():
            destinations.setdefault(q, []).append(i)
        conflicts = {i for ids in destinations.values() if len(ids) > 1 for i in ids}
        for i, q in proposed.items():
            if i in conflicts or any(old_positions[i] == proposed[j] and old_positions[j] == q
                                      for j in self.agent_ids if j != i):
                proposed[i] = old_positions[i]
        # A rejected mover blocks its old cell: propagate rejections to a fixed point.
        while True:
            blocked = {i for i in self.agent_ids if any(
                proposed[i] == proposed[j] for j in self.agent_ids if i != j)}
            changed = False
            for i in blocked:
                if proposed[i] != old_positions[i]:
                    proposed[i] = old_positions[i]
                    changed = True
            conflicts.update(blocked)
            if not changed:
                break
        self.stats["move_conflicts"] += len(conflicts)
        self.positions = proposed
        events = {i: "" for i in self.agent_ids}
        place_attempts: Dict[BuildSlot, List[int]] = {}
        for i, action in parsed.items():
            if action == Action.PICKUP:
                if not self.carrying[i] and self.positions[i] in self.stations:
                    self.carrying[i] = True; events[i] = "picked_up"
                else:
                    self.stats["failed_actions"] += 1; events[i] = "pickup_failed"
            elif action == Action.PLACE:
                slot = self._slot_at(self.positions[i])
                if self.carrying[i] and slot is not None:
                    place_attempts.setdefault(slot, []).append(i)
                else:
                    self.stats["failed_actions"] += 1; events[i] = "place_failed"
        for slot, ids in place_attempts.items():
            if len(ids) > 1:
                self.stats["duplicate_place_attempts"] += len(ids) - 1
            winner = min(ids)
            self.placed.add(slot); self.carrying[winner] = False; events[winner] = "placed"
            for i in ids:
                if i != winner:
                    self.stats["failed_actions"] += 1; events[i] = "duplicate_place"
        for i in self.agent_ids:
            if not events[i] or (parsed[i] == Action.STAY and not events[i]):
                self.stats["idle_steps"] += 1
        self.t += 1
        self.inboxes = next_inboxes
        self.done = self.complete or self.t >= self.config.max_steps
        info = {"events": events, "placed": len(self.placed), "total_targets": len(self.targets),
                "complete": self.complete, "done": self.done, "stats": dict(self.stats),
                "blackout": self.channel.status(self.t)["blackout"]}
        return self.observe_all(), info

    def render_ascii(self) -> str:
        chars = []
        placed = {(s.position, s.layer) for s in self.placed}
        for y in range(self.config.height):
            row = []
            for x in range(self.config.width):
                p = (x, y)
                agents = [str(i) for i, q in self.positions.items() if q == p]
                if agents: ch = agents[0] if len(agents) == 1 else "X"
                elif p in self.rocks: ch = "#"
                elif p in self.stations: ch = "S"
                elif any(s.position == p and s.layer == 1 for s in self.placed): ch = "2"
                elif any(s.position == p and s.layer == 0 for s in self.placed): ch = "1"
                elif any(s.position == p for s in self.targets): ch = "."
                else: ch = " "
                row.append(ch)
            chars.append("".join(row))
        return "\n".join(chars)
