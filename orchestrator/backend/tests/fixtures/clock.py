"""Deterministic time and named one-shot faults for recovery tests."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta


@dataclass
class ControlledClock:
    """Advance wall and monotonic time together without sleeping."""

    instant: datetime = field(default_factory=lambda: datetime(2026, 1, 1, tzinfo=UTC))
    elapsed: float = 0.0

    def __post_init__(self) -> None:
        """Reject ambiguous timestamps."""
        if self.instant.tzinfo is None or self.instant.utcoffset() is None:
            raise ValueError("ControlledClock requires an aware timestamp")
        self.instant = self.instant.astimezone(UTC)

    def now(self) -> datetime:
        """Return the controlled UTC instant."""
        return self.instant

    def monotonic(self) -> float:
        """Return elapsed seconds."""
        return self.elapsed

    def advance(self, seconds: float) -> None:
        """Advance time; reject negative or nonfinite durations."""
        import math

        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must advance by finite nonnegative seconds")
        self.instant += timedelta(seconds=seconds)
        self.elapsed += seconds


class InjectedFault(RuntimeError):
    """A deliberate named interruption at a persistence boundary."""


@dataclass
class FaultHooks:
    """Inject a fault on a chosen occurrence and retain boundary observations."""

    armed: dict[str, int] = field(default_factory=dict)
    hits: Counter[str] = field(default_factory=Counter)

    def arm(self, boundary: str, occurrence: int = 1) -> None:
        """Schedule a one-shot fault relative to the next boundary hit."""
        if not boundary or occurrence < 1:
            raise ValueError("A boundary and positive occurrence are required")
        self.armed[boundary] = self.hits[boundary] + occurrence

    def __call__(self, boundary: str) -> None:
        """Observe a boundary and raise only on its armed occurrence."""
        self.hits[boundary] += 1
        if self.armed.get(boundary) == self.hits[boundary]:
            del self.armed[boundary]
            raise InjectedFault(boundary)

    def reset(self) -> None:
        """Restore fault injection and observations between scenarios."""
        self.armed.clear()
        self.hits.clear()
