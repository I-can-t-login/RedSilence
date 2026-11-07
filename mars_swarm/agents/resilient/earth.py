"""Earth side: the signed mission envelope (A16), STOP/RESUME commands (A18) and the delayed uplink."""
from __future__ import annotations

from collections import deque
from typing import Iterable, List, Optional, Tuple

from .records import CONTROL, EARTH, Rec, key_for, sign

ENVELOPE_FIELDS = ("v", "valid_until", "grace", "forbidden", "budget")


def make_envelope(seed: int, version: int = 1, valid_until: int = 10 ** 6, grace: int = 20,
                  forbidden: Iterable[Tuple[int, int]] = (), budget: int = -1) -> dict:
    """The box of allowed work: version, valid window, forbidden cells and brick budget, signed by Earth.

    A budget of -1 means unlimited.
    """
    body = {"v": version, "valid_until": valid_until, "grace": grace,
            "forbidden": sorted([int(x), int(y)] for x, y in forbidden), "budget": budget}
    return dict(body, sig=sign(key_for(seed, EARTH), body))


class EarthStation:
    """One planning uplink per tick, with a one-way light-time delay.

    Each uplink carries every STOP/RESUME record issued so far, so receiving the same one
    twice is harmless, plus the envelope every ``envelope_every`` ticks. When the Earth
    link is down, the environment drops the uplink.
    """

    def __init__(self, seed: int, envelope: dict, delay: int = 5, envelope_every: int = 25):
        self.key = key_for(seed, EARTH)
        self.envelope = envelope
        self.delay = max(0, delay)
        self.every = envelope_every
        self.control: List[Rec] = []
        self.epoch = 0
        self.corrupt_next = False
        self.stop_active = False
        # Earth was already transmitting before the mission clock started.
        self.queue = deque((tc + self.delay, tc) for tc in range(-self.delay, 0))

    def command(self, t: int, stop: bool) -> None:
        self.epoch += 1
        rec = Rec(EARTH, 0, self.epoch, CONTROL, -1, self.epoch, [self.epoch, int(stop)], "", 0, t)
        rec.sig = sign(self.key, rec.body())
        self.control.append(rec)
        self.stop_active = stop

    def uplink(self, t: int) -> Optional[dict]:
        """Called once per tick. Returns the payload composed `delay` ticks ago."""
        self.queue.append((t + self.delay, t))
        if not self.queue or self.queue[0][0] > t:
            return None
        _, composed = self.queue.popleft()
        env = self.envelope if composed % self.every == 0 else None
        recs = [r.wire(t) for r in self.control if r.arrived <= composed]
        sig = sign(self.key, [composed, env, recs])
        if self.corrupt_next:  # simulate an uplink damaged in transit
            sig = ("0" if sig[0] != "0" else "1") + sig[1:]
            self.corrupt_next = False
        return {"k": "E", "t": composed, "env": env, "recs": recs, "sig": sig}
