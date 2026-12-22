from __future__ import annotations

from dataclasses import dataclass, field
from itertools import pairwise

USB_KEY = 0x16EF
ACK_MIN_LOW_US = 500
ACK_MAX_LOW_US = 5000
HIGH_PROOFS_REQUIRED = 3


def packet_edges(word: int = USB_KEY) -> list[tuple[int, int]]:
    """Return (clock, data) samples at each rising clock edge, MSB first."""
    return [(1, (word >> bit) & 1) for bit in range(15, -1, -1)]


def ack_plausible(high_proofs: int, low_us: int) -> bool:
    """ACK window plus prior evidence that the target had been powered."""
    return (
        high_proofs >= HIGH_PROOFS_REQUIRED
        and ACK_MIN_LOW_US <= low_us <= ACK_MAX_LOW_US
    )


@dataclass(slots=True)
class MaskRom:
    """Small behavioural model from the published JieLi USB_KEY description."""

    shift: int = 0
    nbits: int = 0
    state: str = "listen"
    ack_at: int | None = None
    falling: list[int] = field(default_factory=list)

    def key_sample(self, clock: int, data: int, previous_clock: int) -> None:
        if self.state != "listen" or previous_clock != 0 or clock != 1:
            return
        self.shift = ((self.shift << 1) | data) & 0xFFFF
        self.nbits += 1
        if self.nbits == 16 and self.shift == USB_KEY:
            self.state = "ack"
            self.ack_at = 0

    def finish_ack(self, now_us: int) -> bool:
        if self.state != "ack" or self.ack_at is None:
            return False
        if now_us - self.ack_at < 1500:
            return False
        self.state = "sof_wait"
        return True

    def sof_falling(self, now_us: int) -> bool:
        if self.state != "sof_wait":
            return False
        self.falling.append(now_us)
        if len(self.falling) < 5:
            return False
        recent = self.falling[-5:]
        periods = [b - a for a, b in pairwise(recent)]
        mean = sum(periods) / len(periods)
        if all(abs(period - mean) <= mean * 0.02 for period in periods):
            self.state = "calibrated"
            return True
        return False
