"""Baselines: R0 (no-communication greedy), B1/R1 (CBBA-style auction), B2 (stigmergy), SW (stop-and-wait).

Every baseline shares the execution layer in ``common.py``. Only the decision layer differs.
R1 is not a separate class: it is ``AuctionPolicy`` run with the blackout switched off
(see ``harness.METHODS``).
"""
from __future__ import annotations

import json
from typing import Dict, List, Optional, Tuple

from ..env import Action, Observation
from .common import UNREACHABLE, Mission, Policy


class GreedyPolicy(Policy):
    """R0, the lower bound. There is no coordination at all and no messages.

    The rover keeps its current target while it still believes the target is unfinished
    and feasible (commitment, so it doesn't oscillate). Otherwise it takes the nearest
    such task, with ties broken by task ID. The blueprint is fully known, so it never
    needs to explore.
    """

    name = "R0"

    def choose(self, obs: Observation, dist: List[int]) -> Optional[int]:
        t = self.target
        if t is not None and self.open_task(t) and self.cost(dist, obs.carrying, t) < UNREACHABLE:
            return t
        return self.nearest(obs, dist, (task.id for task in self.tasks if self.open_task(task.id)))


# A claim-table entry is (winner, bid, timestamp, released_by).
# A release is stored as winner=None and remembers who released it.
Entry = Tuple[Optional[int], Optional[int], int, Optional[int]]


class AuctionPolicy(Policy):
    """B1: a CBBA-style consensus auction, single-task version (CBAA).

    It is deliberately standard. There is no timeout on silent winners and no
    prediction of the blackout schedule. During a blackout it keeps bidding on its
    stale claim table, which is exactly the weakness the comparison is meant to show.

    Each tick:

    1. Observation: completed tasks are marked done. This always wins and is never overwritten.
    2. Merge the inbox, entry by entry:
        - "done" wins;
        - otherwise the higher (bid, -id) wins;
        - for the same winner, the newer timestamp wins;
        - a rover is the authority on its own claims.
    3. Release the held task if it was outbid, completed or became infeasible.
    4. If holding nothing, bid on the best task where my bid beats the current winner.
       The bid is -(path to finish the task via a station), fixed when bidding.
    5. Broadcast the claim table plus every known completed task.
    """

    name = "B1"

    def reset_memory(self) -> None:
        super().reset_memory()
        self.table: Dict[int, Entry] = {}
        self.held: Optional[int] = None
        self._last_sent: Dict[int, Entry] = {}

    def read_inbox(self, obs: Observation) -> None:
        super().read_inbox(obs)
        for m in obs.inbox:
            p = m.payload
            if m.sender == "earth" or not isinstance(p, dict) or p.get("k") != "B1":
                continue
            for tid in p.get("d", ()):
                if isinstance(tid, int) and 0 <= tid < len(self.tasks):
                    self.belief.mark_done(tid, obs.t, "message")
            for row in p.get("c", ()):
                try:
                    tid, w, b, ts, prev = row
                except (TypeError, ValueError):
                    continue
                if isinstance(tid, int) and 0 <= tid < len(self.tasks):
                    self._merge(tid, (w, b, ts, prev))

    def _merge(self, tid: int, incoming: Entry) -> None:
        if self.belief.done[tid]:
            return
        w, b, ts, prev = incoming
        if w == self.id:
            return  # nobody knows my own claims better than I do
        cur = self.table.get(tid)
        if w is None:  # a release by `prev`
            if cur is not None and cur[0] == prev and cur[2] <= ts:
                self.table[tid] = incoming
            return
        if cur is None:
            self.table[tid] = incoming
        elif cur[0] is None:
            if not (cur[3] == w and cur[2] >= ts):  # ignore a claim its owner already released
                self.table[tid] = incoming
        elif cur[0] == w:
            if ts > cur[2]:
                self.table[tid] = incoming
        elif (b, -w) > (cur[1], -cur[0]):
            self.table[tid] = incoming

    def choose(self, obs: Observation, dist: List[int]) -> Optional[int]:
        t = obs.t
        for tid in [k for k in self.table if self.belief.done[k]]:
            del self.table[tid]
        held = self.held
        if held is not None:
            e = self.table.get(held)
            if (self.belief.done[held] or e is None or e[0] != self.id or not self.open_task(held)
                    or self.cost(dist, obs.carrying, held) >= UNREACHABLE):
                if e is not None and e[0] == self.id:
                    self.table[held] = (None, None, t, self.id)
                self.held = None
        if self.held is None:
            best = None
            for task in self.tasks:
                tid = task.id
                if not self.open_task(tid):
                    continue
                c = self.cost(dist, obs.carrying, tid)
                if c >= UNREACHABLE:
                    continue
                bid = -c
                e = self.table.get(tid)
                if e is not None and e[0] is not None and (bid, -self.id) <= (e[1], -e[0]):
                    continue
                if best is None or (bid, -tid) > best[0]:
                    best = ((bid, -tid), tid, bid)
            if best is not None:
                self.table[best[1]] = (self.id, best[2], t, None)
                self.held = best[1]
        return self.held

    def outbox(self, obs: Observation) -> Optional[dict]:
        done = [i for i, d in enumerate(self.belief.done) if d]
        rows = {tid: e for tid, e in self.table.items() if not self.belief.done[tid]}
        msg = {"k": "B1", "d": done, "c": [[tid, *e] for tid, e in sorted(rows.items())]}
        if len(json.dumps(msg)) > self.mission.max_message_bytes - 64:
            # Bandwidth-limited: send only entries changed since the last broadcast, plus every done task.
            changed = {tid: e for tid, e in rows.items() if self._last_sent.get(tid) != e}
            msg["c"] = [[tid, *e] for tid, e in sorted(changed.items())]
        self._last_sent = dict(rows)
        return msg


class StopAndWaitPolicy(AuctionPolicy):
    """SW: today's practice. With no Earth contact for a few ticks, park and wait (B1 otherwise)."""

    name = "SW"
    EARTH_TIMEOUT = 3

    def execute(self, obs: Observation, dist: List[int], target: Optional[int]) -> Action:
        if obs.t - self.last_earth > self.EARTH_TIMEOUT:
            return Action.STAY
        return super().execute(obs, dist, target)


class StigmergyPolicy(Policy):
    """B2: indirect coordination through the structure itself (TERMES-inspired). It sends no messages.

    **Offline compile.** Every rover derives the same global build order from the
    blueprint: layer first, then a serpentine sweep over the rows.

    **Online.** Head for the first slot in that order that this rover has not *seen*
    built and whose dependencies it has seen built. When it arrives and sees the slot
    already built, it moves on to the next.

    **Fallback, as the baseline plan allows.** This environment has no markers and
    no climbable structure, and placed slots stay walkable. So the one-way traffic
    loop reduces to "first unbuilt slot in the global order + the shared give-way
    rule". Rovers therefore queue at a shared build front, which is the expected weakness.
    """

    name = "B2"

    def __init__(self, agent_id: int, mission: Mission, **options):
        rows: Dict[Tuple[int, int], List] = {}
        for task in mission.tasks:
            rows.setdefault((task.slot.layer, task.slot.y), []).append(task)
        order: List[int] = []
        for i, key in enumerate(sorted(rows)):
            row = sorted(rows[key], key=lambda tk: tk.slot.x, reverse=bool(i % 2))
            order.extend(tk.id for tk in row)
        self.order = tuple(order)
        super().__init__(agent_id, mission, **options)

    def choose(self, obs: Observation, dist: List[int]) -> Optional[int]:
        for tid in self.order:
            if self.open_task(tid) and self.cost(dist, obs.carrying, tid) < UNREACHABLE:
                return tid
        return None
