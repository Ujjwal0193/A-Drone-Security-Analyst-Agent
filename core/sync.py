"""Join a frame to telemetry (plan §5.2). Never invents data: a gap is flagged as stale."""

from bisect import bisect_right
from datetime import datetime

from core.schemas import TelemetryPacket

TOLERANCE_S = 1.0


def match_telemetry(
    ts: datetime, packets: list[TelemetryPacket], tolerance_s: float = TOLERANCE_S
) -> tuple[TelemetryPacket | None, bool]:
    """Return (packet, stale). `packets` must be sorted by ts."""
    i = bisect_right(packets, ts, key=lambda p: p.ts)
    nearby = packets[max(i - 1, 0) : i + 1]
    if nearby:
        best = min(nearby, key=lambda p: abs((p.ts - ts).total_seconds()))
        if abs((best.ts - ts).total_seconds()) <= tolerance_s:
            return best, False
    return (packets[i - 1] if i else None), True
