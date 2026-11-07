"""Shared execution layer used by every method (baselines and ours).

Only the decision layer differs between methods: which task to pursue and what to
broadcast. Everything in this file is identical for all of them, so any
difference in results comes from the coordination strategy alone:

- the task pool,
- the private belief,
- the BFS path planner,
- the fetch-and-place executor,
- the movement and yield rules.

Red line: a policy only ever sees its own ``Observation`` (which carries its
inbox and the tick) plus the static ``Mission`` briefing. It never receives
the environment object, so it cannot read the true global state.
"""
from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

from ..comm import Position, distance
from ..env import Action, BuildSlot, MarsEnv, Observation

DELTAS = ((Action.UP, (0, -1)), (Action.DOWN, (0, 1)), (Action.LEFT, (-1, 0)), (Action.RIGHT, (1, 0)))
MOVES = frozenset(a for a, _ in DELTAS)
UNREACHABLE = 10 ** 6


# --------------------------------------------------------------------------- tasks

@dataclass(frozen=True)
class Task:
    """One build slot. IDs follow (layer, y, x) order and break every tie."""

    id: int
    slot: BuildSlot
    deps: Tuple[int, ...]

    @property
    def pos(self) -> Position:
        return self.slot.position


def build_tasks(targets: Iterable[BuildSlot]) -> Tuple[Task, ...]:
    slots = sorted(set(targets), key=lambda s: (s.layer, s.y, s.x))
    index = {s: i for i, s in enumerate(slots)}
    return tuple(Task(index[s], s, (index[BuildSlot(s.x, s.y, 0)],) if s.layer == 1 else ())
                 for s in slots)


@dataclass(frozen=True)
class Mission:
    """Static pre-mission briefing. It is the same for every rover and never changes during a run."""

    width: int
    height: int
    team: Tuple[int, ...]
    stations: Tuple[Position, ...]
    tasks: Tuple[Task, ...]
    sense_radius: int
    seed: int
    max_message_bytes: int

    @classmethod
    def from_env(cls, env: MarsEnv) -> "Mission":
        c = env.config
        return cls(c.width, c.height, tuple(env.agent_ids), tuple(env.stations),
                   build_tasks(env.targets), c.visibility_radius, c.seed, c.comm.max_message_bytes)


# --------------------------------------------------------------------------- belief

class Belief:
    """A rover's private picture of the world: known rocks and which tasks it believes are done.

    "Done" is monotonic: once a task is believed done it never reverts. The baselines
    use this as their whole world model. Our method keeps its own evidence log and
    uses this class only for rocks.
    """

    def __init__(self, mission: Mission):
        n = len(mission.tasks)
        self.tasks = mission.tasks
        self.done = [False] * n
        self.when = [-1] * n
        self.source = [""] * n
        self.rocks: set = set()
        self.version = 0
        self.task_at = {t.slot: t.id for t in mission.tasks}

    def observe(self, obs: Observation) -> List[int]:
        if not obs.visible_rocks <= self.rocks:
            self.rocks |= obs.visible_rocks
            self.version += 1
        newly = []
        for slot in obs.visible_placed:
            tid = self.task_at.get(slot)
            if tid is not None and not self.done[tid]:
                self.mark_done(tid, obs.t, "seen")
                newly.append(tid)
        return newly

    def mark_done(self, tid: int, t: int, source: str) -> None:
        if not self.done[tid]:
            self.done[tid] = True
            self.when[tid] = t
            self.source[tid] = source

    def feasible(self, tid: int) -> bool:
        """Not done, and every dependency done *in this rover's belief* (not in truth)."""
        return not self.done[tid] and all(self.done[d] for d in self.tasks[tid].deps)


# --------------------------------------------------------------------------- planning

class Planner:
    """Breadth-first distance fields on the 4-connected grid.

    Every move costs the same, so BFS gives the same paths as A* with a Manhattan
    heuristic. One field from the rover per tick, plus cached fields from each
    station, give every task cost by lookup. No per-task search is needed.
    """

    def __init__(self, mission: Mission):
        self.w, self.h = mission.width, mission.height

    def field(self, source: Position, blocked) -> List[int]:
        w, h = self.w, self.h
        dist = [UNREACHABLE] * (w * h)
        dist[source[1] * w + source[0]] = 0
        queue = deque([source])
        while queue:
            x, y = queue.popleft()
            nd = dist[y * w + x] + 1
            for _, (dx, dy) in DELTAS:
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h:
                    k = ny * w + nx
                    if dist[k] == UNREACHABLE and (nx, ny) not in blocked:
                        dist[k] = nd
                        queue.append((nx, ny))
        return dist

    def path(self, dist: List[int], goal: Position) -> List[Position]:
        """Cells from the next step up to the goal, by walking the field backwards."""
        w, h = self.w, self.h
        d = dist[goal[1] * w + goal[0]]
        if d >= UNREACHABLE or d == 0:
            return []
        cells = [goal]
        cur = goal
        while d > 1:
            for _, (dx, dy) in DELTAS:
                nx, ny = cur[0] + dx, cur[1] + dy
                if 0 <= nx < w and 0 <= ny < h and dist[ny * w + nx] == d - 1:
                    cur = (nx, ny)
                    break
            d -= 1
            cells.append(cur)
        cells.reverse()
        return cells


def direction(a: Position, b: Position) -> Action:
    dx, dy = b[0] - a[0], b[1] - a[1]
    for action, delta in DELTAS:
        if delta == (dx, dy):
            return action
    return Action.STAY


class Executor:
    """Low-level movement shared by every method.

    Rules, identical for all methods:

    - If the next cell is occupied, wait.
    - Detour: when blocked, the higher ID re-plans around the other rovers (the lower
      ID waits, and detours itself after 5 blocked ticks) and follows that detour
      for a few steps.
    - If a move fails while a lower-ID rover is close, the higher ID gives way.
    - Making way: a stalled rover next to a lower-ID rover that has not moved
      for 2 ticks steps aside, away from it. Idle rovers make way for anyone.
      Because IDs form a total order, this clears head-on jams in one-lane
      corridors and dead-end pockets.
    - Deadlock breaker (spec A13.4): after 6 blocked ticks, back off to the nearest
      open cell (one with at least 3 free neighbours, so outside any corridor), wait a
      random 1-3 ticks from the seeded generator, then plan again.
    - With nothing to do, park away from stations, the build site and narrow corridors.
    """

    REPLAN_AFTER = 3
    JIGGLE_AFTER = 6
    DETOUR_TICKS = 6
    DETOUR_SLACK = 6

    def __init__(self, agent_id: int, planner: Planner, rng: random.Random):
        self.id = agent_id
        self.planner = planner
        self.rng = rng
        self.stall = 0
        self.failed_moves = 0   # consecutive move attempts that went nowhere (reset only by moving)
        self.detour_path: List[Position] = []
        self.last_pos: Optional[Position] = None
        self.last_action = Action.STAY
        self.move_failed = False
        self.path: List[Position] = []
        self.seen: Dict[int, Tuple[Position, int]] = {}   # visible rover -> (position, tick it got there)
        self.backoff: Optional[Position] = None
        self.backoff_wait = 0
        self.parking: FrozenSet[Position] = frozenset()

    def note_outcome(self, obs: Observation) -> None:
        moved = self.last_pos is not None and obs.position != self.last_pos
        self.move_failed = self.last_action in MOVES and not moved
        if moved:
            self.stall = 0
            self.failed_moves = 0
        elif self.move_failed:
            self.stall += 1
            self.failed_moves += 1
        self.last_pos = obs.position
        for j, p in obs.visible_agents:
            prev = self.seen.get(j)
            if prev is None or prev[0] != p:
                self.seen[j] = (p, obs.t)

    def make_way(self, obs: Observation, blocked, idle: bool) -> Optional[Action]:
        """Step aside for an adjacent, motionless rover with right of way (lower ID, or anyone if I am idle)."""
        pos = obs.position
        if self.stall < 2 and not (idle and self.last_action == Action.STAY):
            return None
        others = {p for _, p in obs.visible_agents}
        for j, p in sorted(obs.visible_agents):
            if distance(p, pos) != 1 or obs.t - self.seen.get(j, (p, obs.t))[1] < 2:
                continue
            if not (idle or (j < self.id and p not in self.parking)):
                continue   # a parked rover always moves for others, so a working rover never yields to one
            best = None
            for action, (dx, dy) in DELTAS:
                q = (pos[0] + dx, pos[1] + dy)
                if (0 <= q[0] < self.planner.w and 0 <= q[1] < self.planner.h
                        and q not in blocked and q not in others):
                    key = (distance(q, p), -len([1 for o in others if distance(o, q) == 1]))
                    if best is None or key > best[0]:
                        best = (key, action)
            if best is not None:
                return best[1]
        return None

    def toward(self, obs: Observation, goal: Position, dist: List[int], blocked, inbound: bool = False) -> Action:
        """One step toward ``goal``. ``inbound`` means empty-handed and heading to a station.

        An inbound rover gives way to anyone, so outgoing traffic leaves first.
        """
        pos = obs.position
        others = {p for _, p in obs.visible_agents}
        if self.backoff is not None:
            step = self._backing_off(obs, blocked, others)
            if step is not None:
                return step
        if self.move_failed:
            if self.stall >= self.JIGGLE_AFTER:   # clashing again and again: break the symmetry at random
                if self._start_backoff(obs, blocked, others):
                    return self._backing_off(obs, blocked, others) or Action.STAY
                return self.jiggle(obs, blocked, others)
            if any(j < self.id and distance(p, pos) <= 2 for j, p in obs.visible_agents):
                self.stall += 1   # a simultaneous move clashed: the higher ID gives way to the lower ID
                return Action.STAY
        if self.detour_path:   # keep following a detour already chosen, so it isn't recomputed in lockstep
            nxt = self.detour_path[0]
            if distance(nxt, pos) == 1 and nxt not in others and nxt not in blocked:
                self.detour_path.pop(0)
                self.path = [nxt] + self.detour_path
                return direction(pos, nxt)
            self.detour_path = []
        path = self.planner.path(dist, goal)
        blocker = next((j for j, p in obs.visible_agents if path and p == path[0]), None)
        # Detour first: the higher ID routes around (the lower ID waits briefly, then detours as a fallback),
        # as long as the detour costs at most a few extra steps.
        if blocker is not None and ((blocker < self.id and self.stall >= 1) or self.stall >= self.REPLAN_AFTER + 2):
            around = self.planner.path(self.planner.field(pos, set(blocked) | others), goal)
            if around and (not path or len(around) <= len(path) + self.DETOUR_SLACK):
                self.detour_path = around[1:self.DETOUR_TICKS]
                self.path = around
                return direction(pos, around[0])
        self.path = path
        if not path:
            self.stall += 1
            return Action.STAY
        if path[0] not in others:
            return direction(pos, path[0])
        # Blocked with no cheap way round: step aside in a corridor, back off if it lasts, or wait.
        aside = self.make_way(obs, blocked, idle=inbound)
        if aside is not None:
            return aside
        if self.stall >= self.JIGGLE_AFTER:
            if self._start_backoff(obs, blocked, others):
                return self._backing_off(obs, blocked, others) or Action.STAY
            return self.jiggle(obs, blocked, others)
        self.stall += 1
        return Action.STAY

    def _start_backoff(self, obs: Observation, blocked, others) -> bool:
        field = self.planner.field(obs.position, set(blocked) | others)
        w, best = self.planner.w, None
        for y in range(self.planner.h):
            for x in range(w):
                d = field[y * w + x]
                if 2 <= d < UNREACHABLE and (best is None or (d, (x, y)) < best) and self._open((x, y), blocked):
                    best = (d, (x, y))
        if best is None:
            return False
        self.backoff, self.backoff_wait, self.stall = best[1], self.rng.randint(1, 3), 0
        return True

    def _backing_off(self, obs: Observation, blocked, others) -> Optional[Action]:
        if obs.position == self.backoff:
            if self.backoff_wait > 0:
                self.backoff_wait -= 1
                return Action.STAY
            self.backoff = None
            return None
        path = self.planner.path(self.planner.field(obs.position, set(blocked) | others), self.backoff)
        if not path:
            self.backoff = None
            return None
        return direction(obs.position, path[0])

    def jiggle(self, obs: Observation, blocked, others) -> Action:
        x, y = obs.position
        free = [a for a, (dx, dy) in DELTAS
                if 0 <= x + dx < self.planner.w and 0 <= y + dy < self.planner.h
                and (x + dx, y + dy) not in blocked and (x + dx, y + dy) not in others]
        return self.rng.choice(free) if free else Action.STAY

    def idle(self, obs: Observation, dist: List[int], parking: FrozenSet[Position], blocked) -> Action:
        """With nothing to do, go to the nearest parking cell, away from the stations and the build site."""
        aside = self.make_way(obs, blocked, idle=True)
        if aside is not None:
            return aside
        if obs.position in parking and self._open(obs.position, blocked):
            return Action.STAY
        others = {p for _, p in obs.visible_agents}
        w = self.planner.w
        best = None
        for q in parking:
            d = dist[q[1] * w + q[0]]
            if (d < UNREACHABLE and q not in others and q not in blocked and (best is None or (d, q) < best)
                    and self._open(q, blocked)):
                best = (d, q)
        if best is None:
            return Action.STAY
        return self.toward(obs, best[1], dist, blocked)

    def _open(self, q: Position, blocked) -> bool:
        """A cell with at least 3 free neighbours, so a parked rover never plugs a corridor."""
        free = sum(1 for _, (dx, dy) in DELTAS
                   if 0 <= q[0] + dx < self.planner.w and 0 <= q[1] + dy < self.planner.h
                   and (q[0] + dx, q[1] + dy) not in blocked)
        return free >= 3


# --------------------------------------------------------------------------- policy base

class Policy:
    """Base class: shared fetch-and-place execution. Subclasses implement the decision layer.

    The hooks are ``read_inbox``, ``choose`` and ``outbox``, plus optionally
    ``place_action`` and ``blocked``. ``act`` receives only the rover's own
    Observation.
    """

    name = "base"

    def __init__(self, agent_id: int, mission: Mission, **options):
        self.id = agent_id
        self.mission = mission
        self.tasks = mission.tasks
        self.options = options
        self.planner = Planner(mission)
        self.tasks_at: Dict[Position, List[int]] = {}
        for t in mission.tasks:
            self.tasks_at.setdefault(t.pos, []).append(t.id)
        busy = [t.pos for t in mission.tasks] + list(mission.stations)
        self.parking = frozenset((x, y) for x in range(mission.width) for y in range(mission.height)
                                 if all(distance((x, y), b) >= 2 for b in busy))
        self.reset_memory()

    # Volatile memory: everything here is lost on a reboot.
    def reset_memory(self) -> None:
        self.rng = random.Random(self.mission.seed * 1_000_003 + self.id)
        self.belief = Belief(self.mission)
        self.executor = Executor(self.id, self.planner, self.rng)
        self.executor.parking = self.parking
        self.target: Optional[int] = None
        self.occupied: set = set()
        self._station_wait = 0
        self.last_earth = 0
        self._fields_key = None
        self._fields: List[List[int]] = []

    def reboot(self) -> None:
        self.reset_memory()

    def believed_done(self) -> set:
        """For evaluation only (never used by other rovers): the tasks this rover believes are built."""
        return {i for i, d in enumerate(self.belief.done) if d}

    def inject_false_done(self, tid: int, t: int) -> None:
        """Fault injection: this rover's sensor wrongly reports task ``tid`` as built."""
        self.belief.mark_done(tid, t, "sensor-error")

    # ------------------------------------------------------------ main loop
    def act(self, obs: Observation) -> Tuple[Action, Optional[dict]]:
        self.executor.note_outcome(obs)
        self.occupied = self.occupied_tasks(obs)
        self.belief.observe(obs)
        self.read_inbox(obs)
        dist = self.planner.field(obs.position, self.blocked())
        self.target = self.choose(obs, dist)
        action = self.execute(obs, dist, self.target)
        self.executor.last_action = action
        return action, self.outbox(obs)

    # ------------------------------------------------------------ hooks
    def read_inbox(self, obs: Observation) -> None:
        for m in obs.inbox:
            if m.sender == "earth":
                self.last_earth = obs.t

    def choose(self, obs: Observation, dist: List[int]) -> Optional[int]:
        raise NotImplementedError

    def outbox(self, obs: Observation) -> Optional[dict]:
        return None

    def blocked(self):
        return self.belief.rocks

    def place_action(self, obs: Observation, tid: int) -> Action:
        return Action.PLACE

    # ------------------------------------------------------------ shared helpers
    PARKED_TICKS = 10

    def occupied_tasks(self, obs: Observation) -> set:
        """Tasks whose cell holds a rover that hasn't moved for 10+ ticks (jammed, dead or parked).

        Every method skips these until the cell clears.
        """
        out = set()
        for j, p in obs.visible_agents:
            if p in self.tasks_at and obs.t - self.executor.seen.get(j, (p, obs.t))[1] >= self.PARKED_TICKS:
                out.update(self.tasks_at[p])
        return out

    def open_task(self, tid: int) -> bool:
        """Believed unfinished, dependencies met, and not physically occupied."""
        return self.belief.feasible(tid) and tid not in self.occupied

    def station_fields(self) -> List[List[int]]:
        key = self.fields_key()
        if key != self._fields_key:
            blocked = self.blocked()
            self._fields = [self.planner.field(s, blocked) for s in self.mission.stations]
            self._fields_key = key
        return self._fields

    def fields_key(self):
        return self.belief.version

    def cost(self, dist: List[int], carrying: bool, tid: int) -> int:
        """Path length to finish the task: straight there if carrying, else via the best station."""
        w = self.mission.width
        x, y = self.tasks[tid].pos
        if carrying:
            return dist[y * w + x]
        best = UNREACHABLE
        for (sx, sy), f in zip(self.mission.stations, self.station_fields()):
            c = dist[sy * w + sx] + f[y * w + x]
            if c < best:
                best = c
        return best

    def best_station(self, dist: List[int], tid: int) -> Optional[Position]:
        w = self.mission.width
        x, y = self.tasks[tid].pos
        best, choice = UNREACHABLE, None
        for (sx, sy), f in zip(self.mission.stations, self.station_fields()):
            c = dist[sy * w + sx] + f[y * w + x]
            if c < best:
                best, choice = c, (sx, sy)
        return choice

    def nearest(self, obs: Observation, dist: List[int], candidates: Iterable[int]) -> Optional[int]:
        best = None
        for tid in candidates:
            c = self.cost(dist, obs.carrying, tid)
            if c < UNREACHABLE and (best is None or (c, tid) < best):
                best = (c, tid)
        return None if best is None else best[1]

    STATION_WAIT_DISTANCE = 3
    STATION_WAIT_MAX = 10

    def _wait_for_station(self, obs: Observation, station) -> bool:
        """Station etiquette: let rovers out before going in. Wait 3+ cells away while the station is busy."""
        busy = (distance(obs.position, station) >= self.STATION_WAIT_DISTANCE
                and any(distance(p, station) <= self.STATION_WAIT_DISTANCE - 1 for _, p in obs.visible_agents))
        self._station_wait = self._station_wait + 1 if busy else 0
        return busy and self._station_wait <= self.STATION_WAIT_MAX

    def execute(self, obs: Observation, dist: List[int], target: Optional[int]) -> Action:
        """The fetch-and-place state machine.

        idle → go to station → pickup → go to slot → place → idle. A carried
        brick is kept when the target changes.
        """
        blocked = self.blocked()
        if target is None:
            return self.executor.idle(obs, dist, self.parking, blocked)
        task = self.tasks[target]
        if not obs.carrying:
            station = self.best_station(dist, target)
            if station is None:
                return Action.STAY
            if obs.position == station:
                return Action.PICKUP
            if self._wait_for_station(obs, station):
                return self.executor.make_way(obs, blocked, idle=True) or Action.STAY
            return self.executor.toward(obs, station, dist, blocked, inbound=True)
        if obs.position == task.pos:
            return self.place_action(obs, target)
        return self.executor.toward(obs, task.pos, dist, blocked)
