"""Coordination pieces that need no messages, or very few.

- Rendezvous (HRW) backup order (A6).
- Phi-accrual suspicion (A7).
- Hungarian assignment for the foreman (A8). Written in plain Python, since the project is standard-library only.
- Blackout pre-assignment (A9.3).
"""
from __future__ import annotations

import hashlib
import math
from collections import deque
from typing import Dict, List, Sequence, Tuple


def hrw_order(task_id: int, team: Sequence[int]) -> Tuple[int, ...]:
    """Rovers ranked for one task by a fixed hash, highest first.

    Every rover gets the same answer without messages. When a rover fails, only its own
    tasks move (Thaler & Ravishankar 1998). SHA-256 is used, never Python's built-in
    ``hash``, so the answer is identical in every process.
    """
    def score(rover: int) -> int:
        return int.from_bytes(hashlib.sha256(f"{task_id}|{rover}".encode()).digest()[:8], "big")
    return tuple(sorted(team, key=lambda r: (-score(r), r)))


def phi(elapsed: float, mean: float, std: float) -> float:
    """phi = -log10(P(gap >= elapsed)) under a normal model of heartbeat gaps (Hayashibara et al. 2004)."""
    z = (elapsed - mean) / (std * math.sqrt(2.0))
    p = 0.5 * math.erfc(z)
    return 300.0 if p <= 1e-300 else -math.log10(p)


class HeartbeatStats:
    """Gaps between a peer's estimated *send* times (arrival minus age), over the last 20 gaps."""

    def __init__(self, window: int = 20):
        self.gaps: deque = deque(maxlen=window)
        self.last_send = None

    def beat(self, send_t: int) -> bool:
        if self.last_send is not None and send_t <= self.last_send:
            return False
        if self.last_send is not None:
            self.gaps.append(send_t - self.last_send)
        self.last_send = send_t
        return True

    def phi(self, now: int, sigma_floor: float, fallback_after: int) -> float:
        if self.last_send is None:
            return math.inf
        elapsed = now - self.last_send
        if len(self.gaps) < 3:  # simple fallback until the statistics mean something
            return math.inf if elapsed > fallback_after else 0.0
        mean = sum(self.gaps) / len(self.gaps)
        var = sum((g - mean) ** 2 for g in self.gaps) / len(self.gaps)
        return phi(elapsed, mean, max(math.sqrt(var), sigma_floor))


def hungarian(cost: List[List[float]]) -> List[int]:
    """Minimum-cost assignment (Kuhn-Munkres with potentials), O(n^2 m) for n rows and m columns.

    Returns the column chosen for each row. Requires n <= m.
    """
    n = len(cost)
    if n == 0:
        return []
    m = len(cost[0])
    if n > m:
        raise ValueError("hungarian needs rows <= columns")
    inf = float("inf")
    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    way = [0] * (m + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [inf] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], inf, 0
            for j in range(1, m + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    result = [-1] * n
    for j in range(1, m + 1):
        if p[j]:
            result[p[j] - 1] = j - 1
    return result


def partition(tasks, team: Sequence[int]) -> Dict[int, int]:
    """Blackout preparation (A9.3): a deterministic first task list for each rover, with no messages.

    For each layer, sort the slots by column, then row, and cut them into contiguous
    strips, one per rover. Rovers then work apart while radio is down.
    """
    owner: Dict[int, int] = {}
    team = sorted(team)
    layers: Dict[int, list] = {}
    for t in tasks:
        layers.setdefault(t.slot.layer, []).append(t)
    for layer_tasks in layers.values():
        layer_tasks.sort(key=lambda t: (t.slot.x, t.slot.y))
        n, k = len(layer_tasks), len(team)
        for i, t in enumerate(layer_tasks):
            owner[t.id] = team[min(k - 1, i * k // n)]
    return owner
