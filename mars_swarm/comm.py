"""Two distinct communication layers, with synchronous one-hop delivery."""

import copy
import json
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple, Union

Position = Tuple[int, int]


def integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def distance(a: Position, b: Position) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


@dataclass(frozen=True)
class CommConfig:
    period: int = 200
    outage_length: int = 50
    radius: int = 6
    mode: str = "B"
    max_message_bytes: int = 4096

    def __post_init__(self) -> None:
        for name in ("period", "outage_length", "radius", "max_message_bytes"):
            if not integer(getattr(self, name)):
                raise ValueError(name + " must be an integer")
        if self.period <= 0 or not 0 <= self.outage_length <= self.period:
            raise ValueError("require period > 0 and 0 <= outage_length <= period")
        if self.radius < 0 or self.max_message_bytes <= 0:
            raise ValueError("radius must be nonnegative and message limit positive")
        if self.mode not in ("A", "B"):
            raise ValueError("mode must be A (Earth only) or B (both layers)")


@dataclass(frozen=True)
class Message:
    sender: Union[int, str]
    payload: Any
    sent_at: int


class CommChannel:
    def __init__(self, config: Optional[CommConfig] = None, phase: int = 0):
        self.config = config or CommConfig()
        if not integer(phase) or not 0 <= phase < self.config.period:
            raise ValueError("phase must lie in [0, period)")
        self.phase = phase
        self._override = None  # type: Optional[bool]

    @property
    def override(self) -> Optional[bool]:
        return self._override

    def set_override(self, blackout: Optional[bool]) -> None:
        """None: schedule; True: force outage; False: force online. Demo only."""
        if blackout is not None and not isinstance(blackout, bool):
            raise ValueError("blackout override must be bool or None")
        self._override = blackout

    def status(self, t: int) -> Dict[str, bool]:
        if not integer(t) or t < 0:
            raise ValueError("time must be a nonnegative integer")
        outage = self._override
        if outage is None:
            outage = (t + self.phase) % self.config.period < self.config.outage_length
        return {"blackout": outage, "earth_online": not outage,
                "local_online": not outage or self.config.mode == "A"}

    def _copy_payload(self, payload: Any) -> Any:
        try:
            # Round-trip also rejects non-JSON payloads and detaches sender state.
            encoded = json.dumps(payload, allow_nan=False, ensure_ascii=False)
            if len(encoded.encode("utf-8")) > self.config.max_message_bytes:
                raise ValueError("message exceeds byte limit")
            return json.loads(encoded)
        except (TypeError, OverflowError, RecursionError) as exc:
            raise ValueError("payload must be finite JSON data") from exc

    def deliver(self, outboxes: Mapping[int, Any], positions: Mapping[int, Position],
                t: int) -> Dict[int, Tuple[Message, ...]]:
        """One broadcast per sender, no self delivery and no multi-hop forwarding.

        Use pre-action positions and time t; expose these inboxes at decision t+1.
        The caller, not this channel, owns that one-tick inbox buffer.
        """
        status = self.status(t)
        if any(not integer(i) or i < 0 for i in positions):
            raise ValueError("agent IDs must be nonnegative integers")
        if any(not integer(i) or i not in positions for i in outboxes):
            raise ValueError("unknown sender")
        payloads = {i: self._copy_payload(p) for i, p in outboxes.items()}
        inboxes = {i: [] for i in positions}
        if status["local_online"]:
            for sender in sorted(payloads):
                for receiver in sorted(positions):
                    if sender != receiver and distance(positions[sender], positions[receiver]) <= self.config.radius:
                        inboxes[receiver].append(Message(sender, copy.deepcopy(payloads[sender]), t))
        return {i: tuple(messages) for i, messages in inboxes.items()}

    def deliver_earth(self, payload: Any, agent_ids: Tuple[int, ...],
                      t: int) -> Dict[int, Tuple[Message, ...]]:
        """Earth broadcast is a separate layer and has no local-radius limit."""
        status = self.status(t)
        if any(not integer(i) or i < 0 for i in agent_ids) or len(set(agent_ids)) != len(agent_ids):
            raise ValueError("agent IDs must be unique nonnegative integers")
        data = self._copy_payload(payload)
        return {i: (Message("earth", copy.deepcopy(data), t),) if status["earth_online"] else ()
                for i in agent_ids}
