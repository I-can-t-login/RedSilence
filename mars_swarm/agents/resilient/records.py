"""Signed, idempotent records and the grow-only evidence log (spec A2, plus the A3 record rules).

Each record is identified by (origin, incarnation, sequence). It carries a Lamport
time, a priority and a signature. On the wire it also carries a *message age*, so
any rover can tell how old it is without a shared clock.

Signatures use HMAC-SHA256 with keys derived from the mission seed. In this
simulation that stands in for the Earth-issued Ed25519 keys in the spec.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import Dict, Iterator, List, Optional, Set, Tuple

EARTH = -1

# Record kinds
OBS_BLOCK = "o+"   # first-hand observation: block seen in the slot
OBS_EMPTY = "o-"   # first-hand observation: slot seen empty
PLACED = "pl"      # action record: I placed a block (written before acting)
CLAIM = "cl"       # lease: "I own task T for L ticks", extra = [L, first_lamport]
RELEASE = "rl"     # lease released
REJOIN = "rj"      # rebooted rover announces its new incarnation
CONTROL = "ct"     # Earth-signed STOP/RESUME, extra = [epoch, 1 for STOP or 0 for RESUME]

P0, P1, P2, P3 = 0, 1, 2, 3
PRIORITY = {CONTROL: P0, PLACED: P1, CLAIM: P1, RELEASE: P1, REJOIN: P1, OBS_BLOCK: P3, OBS_EMPTY: P3}
KINDS = frozenset(PRIORITY)

# Cell states, always worked out from the evidence and never stored
S_EMPTY, S_PLACED, S_VERIFIED, S_RECHECK = "EMPTY", "PLACED", "VERIFIED", "RE-CHECK"
BUILT = (S_PLACED, S_VERIFIED)

Key = Tuple[int, int, int]


def key_for(seed: int, origin: int) -> bytes:
    """Mission keys, issued by Earth before launch: one per rover, plus Earth's own."""
    return hashlib.sha256(f"mars-swarm/{seed}/{origin}".encode()).digest()


def sign(key: bytes, body) -> str:
    data = json.dumps(body, separators=(",", ":"), sort_keys=True).encode()
    return hmac.new(key, data, hashlib.sha256).hexdigest()[:12]


def verify(key: Optional[bytes], body, sig) -> bool:
    return key is not None and isinstance(sig, str) and hmac.compare_digest(sig, sign(key, body))


class Rec:
    __slots__ = ("origin", "inc", "seq", "kind", "task", "lamport", "extra", "sig", "age0", "arrived")

    def __init__(self, origin, inc, seq, kind, task, lamport, extra, sig="", age0=0, arrived=0):
        self.origin, self.inc, self.seq = origin, inc, seq
        self.kind, self.task, self.lamport, self.extra = kind, task, lamport, extra
        self.sig, self.age0, self.arrived = sig, age0, arrived

    @property
    def key(self) -> Key:
        return (self.origin, self.inc, self.seq)

    @property
    def prio(self) -> int:
        return PRIORITY[self.kind]

    @property
    def order(self) -> Tuple[int, int, int, int]:
        return (self.lamport, self.origin, self.inc, self.seq)

    def body(self) -> list:
        return [self.origin, self.inc, self.seq, self.kind, self.task, self.lamport, self.extra]

    def age(self, now: int) -> int:
        """Age = age on arrival + time held here. Worked out only when sending (DTN 'bundle age')."""
        return self.age0 + (now - self.arrived)

    def wire(self, now: int) -> list:
        return self.body() + [self.age(now), self.sig]

    @classmethod
    def from_wire(cls, w, now: int) -> "Rec":
        """Parse a received record. One tick of transit is added to its age. Raises ValueError if malformed."""
        if not isinstance(w, list) or len(w) != 9:
            raise ValueError("malformed record")
        origin, inc, seq, kind, task, lamport, extra, age, sig = w
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (origin, inc, seq, task, lamport, age)):
            raise ValueError("malformed record")
        if kind not in KINDS or seq < 1 or age < 0:
            raise ValueError("malformed record")
        return cls(origin, inc, seq, kind, task, lamport, extra, sig, age + 1, now)


class EvidenceLog:
    """Grow-only set of records (a G-Set CRDT). Merging is set union, so merge order never matters.

    A cell's state is a fixed function of its evidence, so any two rovers holding the
    same records hold the same view (strong eventual consistency).

    - EMPTY: no evidence of a block.
    - PLACED: a "placed" action record, or a first-hand "block" observation.
    - VERIFIED: block observations from two different rovers.
    - RE-CHECK: a confident "empty" observation is later (by Lamport time) than the
      latest block evidence. One of the readings is wrong, so the cell needs a fresh look.
    """

    def __init__(self, ntasks: int):
        self.recs: Dict[Key, Rec] = {}
        self.hi: Dict[Tuple[int, int], int] = {}      # highest sequence with no gaps, per stream
        self.ahead: Dict[Tuple[int, int], Set[int]] = {}
        self.by_task: List[List[Rec]] = [[] for _ in range(ntasks)]
        self.state: List[str] = [S_EMPTY] * ntasks
        self.control: List[Rec] = []
        self.max_lamport = 0

    def __contains__(self, key: Key) -> bool:
        return key in self.recs

    def __len__(self) -> int:
        return len(self.recs)

    def add(self, rec: Rec) -> bool:
        if rec.key in self.recs:
            return False  # idempotent: duplicates and retries are always safe
        self.recs[rec.key] = rec
        stream = (rec.origin, rec.inc)
        hi = self.hi.setdefault(stream, 0)
        if rec.seq == hi + 1:
            hi += 1
            ahead = self.ahead.get(stream)
            while ahead and hi + 1 in ahead:
                ahead.discard(hi + 1)
                hi += 1
            self.hi[stream] = hi
        elif rec.seq > hi + 1:
            self.ahead.setdefault(stream, set()).add(rec.seq)
        if 0 <= rec.task < len(self.by_task):
            self.by_task[rec.task].append(rec)
            if rec.kind in (OBS_BLOCK, OBS_EMPTY, PLACED):
                self.state[rec.task] = self._cell_state(rec.task)
        if rec.kind == CONTROL:
            self.control.append(rec)
        if rec.lamport > self.max_lamport:
            self.max_lamport = rec.lamport
        return True

    def _cell_state(self, tid: int) -> str:
        block = empty = None
        witnesses = set()
        for r in self.by_task[tid]:
            if r.kind == PLACED or r.kind == OBS_BLOCK:
                if block is None or r.order > block:
                    block = r.order
                if r.kind == OBS_BLOCK:
                    witnesses.add(r.origin)
            elif r.kind == OBS_EMPTY and (empty is None or r.order > empty):
                empty = r.order
        if block is None:
            return S_EMPTY
        if empty is not None and empty > block:
            return S_RECHECK
        return S_VERIFIED if len(witnesses) >= 2 else S_PLACED

    def witnesses(self, tid: int) -> Set[int]:
        return {r.origin for r in self.by_task[tid] if r.kind == OBS_BLOCK}

    def summary(self) -> list:
        """For every stream, the highest sequence number held with no gaps before it."""
        return [[o, inc, hi] for (o, inc), hi in sorted(self.hi.items())]

    def missing(self, theirs: Dict[Tuple[int, int], int]) -> Iterator[Rec]:
        """Records this log holds that a peer with summary `theirs` lacks."""
        for stream, hi in self.hi.items():
            start = theirs.get(stream, 0)
            o, inc = stream
            for seq in range(start + 1, hi + 1):
                yield self.recs[(o, inc, seq)]
            for seq in self.ahead.get(stream, ()):
                if seq > start:
                    yield self.recs[(o, inc, seq)]
