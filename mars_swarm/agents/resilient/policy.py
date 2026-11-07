"""Our method: a bounded-autonomy mesh that keeps building when communication fails.

This implements "Implementation spec", A1–A18, mapped onto this environment:

| Spec | Here |
|---|---|
| A1 control loop | `act`: no step ever waits for a message; actions are written to the log before acting |
| A2 evidence log | `records.EvidenceLog`, a grow-only CRDT; cell states are worked out from the evidence |
| A3 gossip | summary exchange, priorities, sending P0/P1 twice, store-and-forward, message age |
| A4 task choice | score = layer priority + pre-assignment bonus - path cost - crowding |
| A5 leases | clock-free: others' deadline = receive time + (L - age) + margin; renewed only on progress |
| A6 clashes and backups | Lamport tie-break; rendezvous-hash backups with a cascade delay |
| A7 suspicion | phi-accrual on heartbeat send times (including relayed heartbeats) |
| A8 foreman | lowest healthy ID in the connected group; Hungarian plan for idle rovers; advisory, expires |
| A9 preparation | signed envelope at start; deterministic per-rover first task strips |
| A10 ghosts | silent teammates are walked along their last announced path; used for crowding |
| A11 safe to place | supports first (load-bearing supports must be VERIFIED); look before placing |
| A13 movement | the shared executor (identical for every method) |
| A15 reboot | the flash log survives; incarnation goes up; quarantine; releases; "rejoined" |
| A16 safety check | `place_action`: envelope, zones, budget, STOP, isolation, supports |
| A17 witnesses | load-bearing supports need block observations from 2 different rovers |
| A18 STOP and isolation | sticky Earth STOP, spread at P0; undoable-only after 200 ticks with no contact |

Not modelled, because this environment has no such features: energy and night (A12),
hazards and scouts (A14), and beacons. Placed slots stay walkable, so the
flood-fill no-trapping check of A11 can never fail here and is skipped.
"""
from __future__ import annotations

import json
from typing import Dict, List, Optional, Tuple

from ...comm import distance
from ...env import Action, Observation
from ..common import UNREACHABLE, Mission, Policy
from .coordination import HeartbeatStats, hrw_order, hungarian, partition
from .earth import ENVELOPE_FIELDS
from .records import (BUILT, CLAIM, CONTROL, EARTH, OBS_BLOCK, OBS_EMPTY, P1, PLACED, RELEASE, REJOIN,
                      S_EMPTY, S_PLACED, S_RECHECK, S_VERIFIED, EvidenceLog, Key, Rec, key_for, sign, verify)


class Peer:
    __slots__ = ("hb", "inc", "stuck", "carrying", "pos", "task", "path", "quarantine")

    def __init__(self):
        self.hb = HeartbeatStats()
        self.inc, self.stuck, self.carrying = 0, False, False
        self.pos: Optional[Tuple[int, int]] = None
        self.task, self.path, self.quarantine = -1, [], False


def _ints(v, n: int) -> bool:
    return isinstance(v, list) and len(v) == n and all(isinstance(x, int) and not isinstance(x, bool) for x in v)


class ResilientPolicy(Policy):
    name = "OURS"

    # Parameters (spec starting values, scaled to this environment where noted)
    LINK_BUDGET = 20        # B: at most this many records per message
    HEARTBEAT_EVERY = 2     # h
    RESEND_AFTER = 2        # P0/P1 records are sent a second time this many ticks later
    REPEAT_GUARD = 3        # don't repeat a record to the neighbourhood within this many ticks
    MARGIN = 5              # lease margin
    PROGRESS_WINDOW = 10    # k: renew only if progress was made within this window
    LEASE_MIN, LEASE_MAX = 20, 90   # L = 1.5 x expected task time + margin, clamped (trips here are 10-40 ticks)
    CASCADE = 15            # extra wait for each step down the backup order
    PHI_THRESHOLD = 8.0
    SIGMA_FLOOR = 1.0
    GROUP_WINDOW = 10       # g
    PLAN_LIFETIME = 10      # p
    PLAN_EVERY = 5
    PLAN_CANDIDATES = 10
    OWN_BONUS = 10          # A9.3: prefer this rover's own pre-assigned strip
    CROWD_WEIGHT = 3        # b in A4
    CROWD_RADIUS = 3
    LAYER_PRIORITY = (20, 10)
    GHOST_HORIZON = 60
    PATH_ANNOUNCE = 8
    STUCK_AFTER = 8
    ISOLATION = 200         # d (A18)

    def __init__(self, agent_id: int, mission: Mission, envelope: Optional[dict] = None, **options):
        self.keys = {r: key_for(mission.seed, r) for r in mission.team}
        self.earth_key = key_for(mission.seed, EARTH)
        self.hrw = [hrw_order(t.id, mission.team) for t in mission.tasks]
        self.assigned = partition(mission.tasks, mission.team)
        self.load_bearing = frozenset(d for t in mission.tasks for d in t.deps)
        # --- flash storage: survives a reboot
        self.log = EvidenceLog(len(mission.tasks))
        self.inc, self.seq = 1, 0
        self.envelope: Optional[dict] = None
        self.forbidden = frozenset()
        self.placements = 0
        self.rejected = 0           # records or uplinks that failed a signature or format check
        self.blocked_actions = 0    # actions refused by the safety check
        self.block_reasons: Dict[str, int] = {}
        self.pending_reboot = False
        super().__init__(agent_id, mission, **options)
        if envelope is not None:
            self._accept_envelope(envelope)

    # ------------------------------------------------------------------ memory
    def reset_memory(self) -> None:
        """Working memory, lost on a reboot. The evidence log, keys and envelope survive."""
        super().reset_memory()
        self.lamport = self.log.max_lamport
        self.peers: Dict[int, Peer] = {}
        self.neighbors: Dict[int, Tuple[int, Dict]] = {}
        self.sent_at: Dict[Key, int] = {}
        self.resend: List[Tuple[int, Key]] = []
        self.fresh: List[Key] = []
        self.claim: Optional[Tuple[int, int, int, int]] = None   # (task, L, renewed_at, first_lamport)
        self.progress_best, self.progress_t = UNREACHABLE, 0
        self.plan: Optional[Tuple[int, int, int, Dict[int, int]]] = None  # (foreman, lamport, expires, assignments)
        self.plan_out: Optional[list] = None
        self.last_plan_t = -10 ** 9
        self.last_contact: Optional[int] = None
        self.stuck = False
        self.quarantine_until: Optional[int] = None
        self.heard_since_reboot = True
        self.inspect: Optional[int] = None
        self.cooldown: Dict[int, int] = {}   # task -> tick before which I won't re-claim it (lease lapsed without progress)
        self._stop_cache = (-1, False)

    def reboot(self) -> None:
        self.inc += 1
        self.seq = 0
        self.reset_memory()
        self.pending_reboot = True

    def believed_done(self) -> set:
        return {i for i, st in enumerate(self.log.state) if st in BUILT}

    def inject_false_done(self, tid: int, t: int) -> None:
        """Fault injection: this rover's camera wrongly reports a block. The record is honest and signed."""
        self._record(OBS_BLOCK, tid, None, t)

    # ------------------------------------------------------------------ A1 control loop
    def act(self, obs: Observation) -> Tuple[Action, Optional[dict]]:
        t = obs.t
        self.executor.note_outcome(obs)
        self.occupied = self.occupied_tasks(obs)
        if self.last_contact is None:
            self.last_contact = t
        if self.pending_reboot:
            self._rejoin(t)
        self.belief.observe(obs)          # rocks only; cell states come from the evidence log
        self._sense(obs)                  # 1. sense
        self._receive(obs)                # 2. receive and check
        self._check_self(obs)             # 3-4. team picture and self-check
        dist = self.planner.field(obs.position, self.blocked())
        self._plan_as_foreman(obs, dist)  # 3. A8
        self._maintain_lease(obs, dist)   # 5. keep own leases honest
        self.target = self._choose(obs, dist)   # 6. choose or continue
        self.executor.path = []
        action = self.execute(obs, dist, self.target)   # 7-9. plan path, safety check, write then act
        self.executor.last_action = action
        return action, self._outbox(obs)  # 10. communicate

    # ------------------------------------------------------------------ records
    def _record(self, kind: str, task: int, extra, t: int) -> Rec:
        self.seq += 1
        self.lamport += 1
        rec = Rec(self.id, self.inc, self.seq, kind, task, self.lamport, extra, "", 0, t)
        rec.sig = sign(self.keys[self.id], rec.body())
        self.log.add(rec)
        self.fresh.append(rec.key)
        if rec.prio <= P1:
            self.resend.append((t + self.RESEND_AFTER, rec.key))  # send critical records twice
        return rec

    def _ingest(self, wire, t: int) -> None:
        try:
            rec = Rec.from_wire(wire, t)
        except (ValueError, TypeError):
            self.rejected += 1
            return
        if rec.key in self.log:
            return  # duplicate check before the signature check: each record is verified once
        key = self.earth_key if rec.origin == EARTH else self.keys.get(rec.origin)
        if not verify(key, rec.body(), rec.sig):
            self.rejected += 1
            return
        if (rec.kind == CONTROL) != (rec.origin == EARTH):   # only Earth may stop the team
            self.rejected += 1
            return
        if (rec.kind == CLAIM and not _ints(rec.extra, 2)) or (rec.kind == CONTROL and not _ints(rec.extra, 2)):
            self.rejected += 1
            return
        self.log.add(rec)
        if rec.lamport > self.lamport:
            self.lamport = rec.lamport

    # ------------------------------------------------------------------ 1. sense (A2: record only what matters)
    def _sense(self, obs: Observation) -> None:
        t, pos, seen = obs.t, obs.position, obs.visible_placed
        if self.inspect is not None:
            tid, self.inspect = self.inspect, None
            if self.tasks[tid].slot in seen and not obs.carrying:
                self.placements += 1
                self._record(OBS_BLOCK, tid, None, t)       # inspect after placing
        radius = self.mission.sense_radius
        for task in self.tasks:
            if distance(task.pos, pos) > radius:
                continue
            state = self.log.state[task.id]
            if task.slot in seen:
                if state == S_EMPTY or state == S_RECHECK:
                    self._record(OBS_BLOCK, task.id, None, t)
                elif (state == S_PLACED and task.id in self.load_bearing
                      and self.id not in self.log.witnesses(task.id)):
                    self._record(OBS_BLOCK, task.id, None, t)   # A17: act as a witness
            elif state in BUILT:
                self._record(OBS_EMPTY, task.id, None, t)       # contradiction -> RE-CHECK

    # ------------------------------------------------------------------ 2. receive
    def _receive(self, obs: Observation) -> None:
        t = obs.t
        for m in obs.inbox:
            p = m.payload
            if m.sender == "earth":
                self._uplink(p, t)
                continue
            if (not isinstance(p, dict) or p.get("k") != self.name or m.sender not in self.keys
                    or m.sender == self.id):
                continue
            self.last_contact = t
            self.heard_since_reboot = True
            for row in [p.get("h")] + list(p.get("b") or ()):
                self._beat(row, t)
            summary = {}
            for row in p.get("s") or ():
                if _ints(row, 3):
                    summary[(row[0], row[1])] = row[2]
            self.neighbors[m.sender] = (t, summary)
            for wire in p.get("r") or ():
                self._ingest(wire, t)
            plan = p.get("p")
            if isinstance(plan, list) and len(plan) == 4 and plan[0] == m.sender:
                self._plan_in(plan, t)

    def _beat(self, row, t: int) -> None:
        """A heartbeat, direct (age 0) or relayed. Send time = arrival - age - 1 tick of transit."""
        if not isinstance(row, list) or len(row) != 10 or not _ints(row[:8], 8) or not isinstance(row[8], list):
            return
        rover, age, inc, stuck, carrying, x, y, task = row[:8]
        if rover == self.id or rover not in self.keys:
            return
        peer = self.peers.setdefault(rover, Peer())
        if not peer.hb.beat(t - age - 1):
            return
        path = row[8]
        peer.inc, peer.stuck, peer.carrying = inc, bool(stuck), bool(carrying)
        peer.pos, peer.task, peer.quarantine = (x, y), task, bool(row[9])
        peer.path = [(path[i], path[i + 1]) for i in range(0, len(path) - 1, 2)]

    def _uplink(self, p, t: int) -> None:
        if not isinstance(p, dict) or p.get("k") != "E":
            return
        env, recs = p.get("env"), p.get("recs") or []
        if not verify(self.earth_key, [p.get("t"), env, recs], p.get("sig")):
            self.rejected += 1   # corrupted uplink: keep the last valid envelope
            return
        self.last_earth = t
        if isinstance(env, dict):
            self._accept_envelope(env)
        for wire in recs:
            self._ingest(wire, t)

    def _accept_envelope(self, env: dict) -> bool:
        body = {k: env.get(k) for k in ENVELOPE_FIELDS}
        if not verify(self.earth_key, body, env.get("sig")):
            self.rejected += 1
            return False
        if self.envelope is not None and body["v"] <= self.envelope["v"]:
            return False
        self.envelope = body
        self.forbidden = frozenset((c[0], c[1]) for c in body["forbidden"])
        return True

    def _plan_in(self, plan: list, t: int) -> None:
        foreman, lam, life, rows = plan
        try:
            assignments = {int(r): int(tid) for r, tid in rows}
            expires = t + int(life) - 1
        except (TypeError, ValueError):
            return
        if self.plan is None or self.plan[2] <= t or foreman != self.plan[0] or lam >= self.plan[1]:
            self.plan = (foreman, lam, expires, assignments)

    # ------------------------------------------------------------------ 3-4. team picture and self-check
    def _check_self(self, obs: Observation) -> None:
        if obs.visible_agents:
            self.last_contact = obs.t   # seeing a teammate also counts as contact
        self.stuck = self.executor.failed_moves >= self.STUCK_AFTER

    def _suspected(self, r: int, t: int) -> bool:
        if r == self.id:
            return False
        peer = self.peers.get(r)
        return peer is None or peer.hb.phi(t, self.SIGMA_FLOOR, 3 * self.HEARTBEAT_EVERY) > self.PHI_THRESHOLD

    def _healthy(self, r: int, t: int) -> bool:
        if r == self.id:
            return not self.stuck and self.quarantine_until is None
        peer = self.peers.get(r)
        return peer is not None and not peer.stuck and not peer.quarantine and not self._suspected(r, t)

    def _group(self, t: int) -> List[int]:
        group = [self.id] + [r for r, p in self.peers.items()
                             if p.hb.last_send is not None and t - p.hb.last_send < self.GROUP_WINDOW]
        return sorted(group)

    def _foreman(self, t: int) -> int:
        for r in self._group(t):
            if self._healthy(r, t):
                return r
        return self.id

    def _stop_active(self) -> bool:
        n = len(self.log.control)
        if self._stop_cache[0] != n:
            latest = max(self.log.control, key=lambda r: (r.extra[0], r.seq), default=None)
            self._stop_cache = (n, bool(latest is not None and latest.extra[1]))
        return self._stop_cache[1]

    def _isolated(self, t: int) -> bool:
        return len(self.mission.team) > 1 and t - self.last_contact > self.ISOLATION

    def _parked(self, t: int) -> bool:
        return len(self.mission.team) > 1 and t - self.last_contact > 2 * self.ISOLATION

    # ------------------------------------------------------------------ A5/A6 leases, clashes, backups
    def _claims(self, tid: int, t: int, exclude: Optional[int]):
        """Each origin's latest claim or release on the task; returns (active, expired) as (first_lamport, origin, deadline)."""
        latest: Dict[int, Rec] = {}
        for r in self.log.by_task[tid]:
            if (r.kind == CLAIM or r.kind == RELEASE) and r.origin != exclude:
                cur = latest.get(r.origin)
                if cur is None or r.order > cur.order:
                    latest[r.origin] = r
        active, expired = [], []
        for origin, r in latest.items():
            if r.kind != CLAIM:
                continue
            lease, first = r.extra
            deadline = r.arrived + (lease - r.age0) + self.MARGIN   # others start counting later, plus a margin
            (active if t < deadline else expired).append((first, origin, deadline))
        return active, expired

    def _supports_ok(self, tid: int) -> bool:
        return all(self.log.state[d] == S_VERIFIED for d in self.tasks[tid].deps)

    def _takeable(self, tid: int, t: int, who: int) -> bool:
        """Could rover `who` claim this task now, as far as I can tell?"""
        if self.log.state[tid] in BUILT or self.tasks[tid].pos in self.forbidden or not self._supports_ok(tid):
            return False
        if tid in self.occupied or (who == self.id and self.cooldown.get(tid, -1) > t):
            return False
        active, expired = self._claims(tid, t, exclude=who)
        if active:
            return False
        if expired:
            # Only the backup takes over. The next one in rendezvous order waits CASCADE ticks longer, and so on.
            deadline = max(d for _, _, d in expired)
            holders = {o for _, o, _ in expired}
            eligible = [r for r in self.hrw[tid] if r not in holders and (r == who or self._healthy(r, t))]
            if who not in eligible or t < deadline + eligible.index(who) * self.CASCADE:
                return False
        return True

    def _lease_len(self, cost: int) -> int:
        return max(self.LEASE_MIN, min(self.LEASE_MAX, int(1.5 * (cost + 2)) + self.MARGIN))

    def _claim(self, tid: int, cost: int, t: int) -> None:
        lease = self._lease_len(cost)
        first = self.lamport + 1
        self._record(CLAIM, tid, [lease, first], t)
        self.claim = (tid, lease, t, first)
        self.progress_best, self.progress_t = cost, t

    def _release(self, t: int) -> None:
        if self.claim is not None:
            self._record(RELEASE, self.claim[0], None, t)
            self.claim = None

    def _maintain_lease(self, obs: Observation, dist: List[int]) -> None:
        if self.claim is None:
            return
        t = obs.t
        tid, lease, renewed, first = self.claim
        cost = self.cost(dist, obs.carrying, tid)
        if t >= renewed + lease:
            self.cooldown[tid] = t + lease // 2   # lapsed without progress: let someone else try first
        if (self.log.state[tid] in BUILT or self.stuck or self._stop_active() or t >= renewed + lease
                or cost >= UNREACHABLE or self.tasks[tid].pos in self.forbidden or not self._supports_ok(tid)
                or tid in self.occupied
                or any((f, o) < (first, self.id) for f, o, _ in self._claims(tid, t, self.id)[0])):
            self._release(t)   # done, stuck, stopped, expired by my own clock, infeasible, occupied, or lost a clash
            return
        if cost < self.progress_best:
            self.progress_best, self.progress_t = cost, t
        if t - renewed >= lease // 2 and t - self.progress_t <= self.PROGRESS_WINDOW:
            new_lease = self._lease_len(cost)   # renew only with progress
            self._record(CLAIM, tid, [new_lease, first], t)
            self.claim = (tid, new_lease, t, first)

    def _holders(self, t: int) -> Dict[int, int]:
        out: Dict[int, int] = {}
        for task in self.tasks:
            if self.log.state[task.id] not in BUILT:
                for _, origin, _ in self._claims(task.id, t, exclude=None)[0]:
                    out.setdefault(origin, task.id)
        return out

    # ------------------------------------------------------------------ A4 choosing a task
    def _crowd_points(self, obs: Observation, t: int, skip: Optional[int] = None) -> List[Tuple[Tuple[int, int], int]]:
        """Seen rovers, plus ghosts (A10): silent teammates walked along their last announced path."""
        points = [(p, 0) for i, p in obs.visible_agents if i != skip]
        visible = {i for i, _ in obs.visible_agents}
        for r, peer in self.peers.items():
            if r in visible or r == skip or peer.pos is None or peer.hb.last_send is None:
                continue
            elapsed = t - peer.hb.last_send
            if elapsed > self.GHOST_HORIZON:
                continue
            pos = peer.path[min(elapsed, len(peer.path)) - 1] if peer.path and elapsed > 0 else peer.pos
            points.append((pos, min(3, elapsed // 5)))   # the ghost grows less certain over time
        return points

    def _score(self, task, cost: int, crowd, who: int) -> float:
        near = sum(1 for p, slack in crowd if distance(p, task.pos) <= self.CROWD_RADIUS + slack)
        own = self.OWN_BONUS if self.assigned.get(task.id) == who else 0
        return self.LAYER_PRIORITY[min(task.slot.layer, 1)] + own - cost - self.CROWD_WEIGHT * near

    def _best(self, obs: Observation, dist: List[int], t: int) -> Optional[int]:
        crowd = self._crowd_points(obs, t)
        best = None
        for task in self.tasks:
            if not self._takeable(task.id, t, self.id):
                continue
            cost = self.cost(dist, obs.carrying, task.id)
            if cost >= UNREACHABLE:
                continue
            key = (self._score(task, cost, crowd, self.id), -task.id)
            if best is None or key > best[0]:
                best = (key, task.id)
        return None if best is None else best[1]

    def _choose(self, obs: Observation, dist: List[int]) -> Optional[int]:
        t = obs.t
        if self.quarantine_until is not None:
            if self.heard_since_reboot or t >= self.quarantine_until:
                self.quarantine_until = None
            else:
                return None
        if self.stuck or self._stop_active() or self._parked(t):
            return None
        if self.claim is not None:
            return self.claim[0]
        choice = None
        if self.plan is not None and self.plan[2] > t and self.plan[0] == self._foreman(t):
            tid = self.plan[3].get(self.id)
            if tid is not None and self._takeable(tid, t, self.id) and self.cost(dist, obs.carrying, tid) < UNREACHABLE:
                choice = tid
        if choice is None:
            choice = self._best(obs, dist, t)
        if choice is not None:
            self._claim(choice, self.cost(dist, obs.carrying, choice), t)   # claim before fetching the brick
        return choice

    # ------------------------------------------------------------------ A8 foreman
    def _plan_as_foreman(self, obs: Observation, dist: List[int]) -> None:
        t = obs.t
        self.plan_out = None
        group = self._group(t)
        if len(group) < 2 or self._foreman(t) != self.id or t - self.last_plan_t < self.PLAN_EVERY:
            return
        if self._stop_active():
            return
        holders = self._holders(t)
        idle = []
        for r in group:
            if r == self.id:
                if self.claim is None and not self.stuck and self.quarantine_until is None:
                    idle.append((r, obs.position, obs.carrying))
            else:
                peer = self.peers[r]
                if r not in holders and not peer.stuck and not peer.quarantine and peer.pos is not None:
                    idle.append((r, peer.pos, peer.carrying))
        if not idle:
            return
        self.last_plan_t = t
        candidates: Dict[int, Dict[int, float]] = {}
        for r, pos, carrying in idle:
            field = dist if r == self.id else self.planner.field(pos, self.blocked())
            crowd = self._crowd_points(obs, t, skip=r)
            scored = []
            for task in self.tasks:
                if self._takeable(task.id, t, r):
                    cost = self.cost(field, carrying, task.id)
                    if cost < UNREACHABLE:
                        scored.append((self._score(task, cost, crowd, r), task.id))
            scored.sort(key=lambda x: (-x[0], x[1]))
            candidates[r] = {tid: s for s, tid in scored[:self.PLAN_CANDIDATES]}
        columns = sorted({tid for c in candidates.values() for tid in c})
        if not columns:
            return
        big = 10.0 ** 6
        pad = max(0, len(idle) - len(columns))
        matrix = [[-candidates[r][tid] if tid in candidates[r] else big for tid in columns] + [big] * pad
                  for r, _, _ in idle]
        plan = {}
        for (r, _, _), j in zip(idle, hungarian(matrix)):
            if j < len(columns) and columns[j] in candidates[r]:
                plan[r] = columns[j]
        if plan:
            self.plan = (self.id, self.lamport, t + self.PLAN_LIFETIME, plan)
            self.plan_out = [self.id, self.lamport, self.PLAN_LIFETIME, [[r, tid] for r, tid in sorted(plan.items())]]

    # ------------------------------------------------------------------ A15 reboot
    def _rejoin(self, t: int) -> None:
        self.pending_reboot = False
        self.quarantine_until = t + self.LEASE_MAX + self.MARGIN
        self.heard_since_reboot = False
        for tid in range(len(self.tasks)):   # assume every lease I held has expired, and say so
            mine = [r for r in self.log.by_task[tid] if r.origin == self.id and r.kind in (CLAIM, RELEASE)]
            if mine and max(mine, key=lambda r: r.order).kind == CLAIM:
                self._record(RELEASE, tid, None, t)
        self._record(REJOIN, -1, None, t)

    # ------------------------------------------------------------------ A16 safety check
    def blocked(self):
        return self.belief.rocks | self.forbidden if self.forbidden else self.belief.rocks

    def fields_key(self):
        return (self.belief.version, self.envelope["v"] if self.envelope else 0)

    def execute(self, obs: Observation, dist: List[int], target: Optional[int]) -> Action:
        if self._stop_active() or self.quarantine_until is not None or self._parked(obs.t):
            return Action.STAY   # obey STOP at once; quarantine and parking are stationary
        return super().execute(obs, dist, target)

    def unsafe_reason(self, obs: Observation, tid: int) -> Optional[str]:
        t, env, task = obs.t, self.envelope, self.tasks[tid]
        if self._stop_active():
            return "STOP in force"
        if env is None or t > env["valid_until"] + env["grace"]:
            return "no valid envelope"
        if task.pos in self.forbidden:
            return "outside envelope"
        if env["budget"] >= 0 and self.placements >= env["budget"]:
            return "brick budget spent"
        if self._isolated(t):
            return "isolated: undoable work only"
        if task.slot in obs.visible_placed:
            return "already built"
        if not self._supports_ok(tid):
            return "support not verified"
        return None

    def place_action(self, obs: Observation, tid: int) -> Action:
        reason = self.unsafe_reason(obs, tid)
        if reason is not None:
            self.blocked_actions += 1
            self.block_reasons[reason] = self.block_reasons.get(reason, 0) + 1
            if self.claim is not None and self.claim[0] == tid:
                self._release(obs.t)
            return Action.STAY
        self._record(PLACED, tid, None, obs.t)   # write first, then act
        self.inspect = tid
        return Action.PLACE

    # ------------------------------------------------------------------ A3 gossip
    def _outbox(self, obs: Observation) -> Optional[dict]:
        t = obs.t
        pool: Dict[Key, Rec] = {k: self.log.recs[k] for k in self.fresh}
        self.fresh = []
        later = []
        for when, k in self.resend:
            if when <= t:
                pool[k] = self.log.recs[k]
            else:
                later.append((when, k))
        self.resend = later
        for heard, summary in self.neighbors.values():
            if t - heard > 2:
                continue
            for rec in self.log.missing(summary):   # what this neighbour is missing
                if rec.key not in pool and self.sent_at.get(rec.key, -10 ** 9) < t - self.REPEAT_GUARD:
                    pool[rec.key] = rec
        recs = sorted(pool.values(), key=lambda r: (r.prio, r.order))[: self.LINK_BUDGET]
        if not recs and self.plan_out is None and t % self.HEARTBEAT_EVERY:
            return None
        msg = {"k": self.name, "h": self._heartbeat(obs), "s": self.log.summary(),
               "b": self._relay_rows(t), "r": [r.wire(t) for r in recs]}
        if self.plan_out is not None:
            msg["p"] = self.plan_out
        limit = self.mission.max_message_bytes - 16
        while msg["r"] and len(json.dumps(msg, ensure_ascii=False).encode()) > limit:
            msg["r"].pop()
            recs.pop()
        for r in recs:
            self.sent_at[r.key] = t
        return msg

    def _heartbeat(self, obs: Observation) -> list:
        path = [v for cell in self.executor.path[: self.PATH_ANNOUNCE] for v in cell]
        x, y = obs.position
        return [self.id, 0, self.inc, int(self.stuck), int(obs.carrying), x, y,
                -1 if self.target is None else self.target, path, int(self.quarantine_until is not None)]

    def _relay_rows(self, t: int) -> list:
        rows = []
        for r, peer in sorted(self.peers.items()):
            last = peer.hb.last_send
            if last is None or peer.pos is None or t - last > self.GHOST_HORIZON:
                continue
            rows.append([r, t - last, peer.inc, int(peer.stuck), int(peer.carrying), peer.pos[0], peer.pos[1],
                         peer.task, [v for c in peer.path for v in c], int(peer.quarantine)])
        return rows
