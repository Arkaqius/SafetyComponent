"""Qualify diagnostic reporting after restart without pausing hazard detection."""

from __future__ import annotations

import math
from contextlib import AbstractContextManager, nullcontext
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from itertools import islice
from time import monotonic, perf_counter
from typing import Any, Callable

from components.core.event_bus import EventBus
from components.core.types_common import FaultState


_MAX_OBSERVATIONS_PER_TURN = 8
_RELEASE_BUDGET_SECONDS = 0.025


class StartupGrace:
    """Keep the latest diagnostic evidence while sources settle after startup."""

    def __init__(
        self,
        event_bus: EventBus,
        diagnostic_symptoms: set[str],
        seconds: int,
        *,
        clock: Callable[[], float] = monotonic,
        schedule_release: Callable[[Callable[[], bool]], None] | None = None,
        batch_notifications: Callable[[], AbstractContextManager[None]] = nullcontext,
    ) -> None:
        self.event_bus = event_bus
        self.diagnostic_symptoms = frozenset(diagnostic_symptoms)
        self.seconds = seconds
        self._clock = clock
        self._deadline = clock() + seconds
        self._started_at = datetime.now(timezone.utc)
        self._complete = seconds == 0
        self._release_started = False
        self._releasing = False
        self._schedule_release = schedule_release
        self._batch_notifications = batch_notifications
        self._pending: dict[str, tuple[str, dict[str, Any]]] = {}
        event_bus.subscribe("symptom", self.observe)
        event_bus.subscribe("evaluation_unavailable", self.mark_unavailable)
        event_bus.subscribe("evaluation_pending", self.mark_pending)

    def mark_pending(self, *, symptom_id: str, violation: bool, **_: Any) -> None:
        """Keep diagnostic qualification behind the same startup boundary."""
        if self.defers(symptom_id):
            self._defer(symptom_id, "qualified_evaluation_pending", {
                "symptom_id": symptom_id, "violation": violation,
            })
            return
        self.event_bus.publish(
            "qualified_evaluation_pending", symptom_id=symptom_id, violation=violation
        )

    def defers(self, symptom_id: str) -> bool:
        """Report whether operator-facing evaluation is still held for a diagnostic."""
        if self._release_started:
            return symptom_id in self._pending
        return not self._complete and symptom_id in self.diagnostic_symptoms

    def observe(self, *, symptom_id: str, state: FaultState, **context: Any) -> None:
        """Defer diagnostic reporting; real hazards remain immediate."""
        if not self.defers(symptom_id):
            self.event_bus.publish(
                "qualified_symptom", symptom_id=symptom_id, state=state, **context
            )
            return
        if state not in (FaultState.SET, FaultState.CLEARED):
            return
        self._defer(symptom_id, "qualified_symptom", {
            "symptom_id": symptom_id, "state": state, **context,
        })

    def mark_unavailable(self, *, symptom_id: str, **_: Any) -> None:
        """Discard superseded evidence instead of replaying it at expiry."""
        if not self.defer_unavailable(symptom_id):
            self.event_bus.publish("qualified_evaluation_unavailable", symptom_id=symptom_id)

    def defer_unavailable(self, symptom_id: str) -> bool:
        """Let the fault manager's direct fallback replace pending evidence too."""
        if not self.defers(symptom_id):
            return False
        self._defer(symptom_id, "qualified_evaluation_unavailable", {"symptom_id": symptom_id})
        return True

    def _defer(self, symptom_id: str, event: str, payload: dict[str, Any]) -> None:
        """Keep only the latest result without publishing a startup failure."""
        self._pending[symptom_id] = (event, deepcopy(payload))
        if self._clock() >= self._deadline:
            self.finish()

    def finish(self) -> bool:
        """Start at expiry and yield between turns on the application owner."""
        if self._complete or self._releasing or self._clock() < self._deadline:
            return False
        if not self._release_started:
            for symptom_id in sorted(self.diagnostic_symptoms.difference(self._pending)):
                self._pending[symptom_id] = ("qualified_evaluation_unavailable", {"symptom_id": symptom_id})
            self._release_started = True

        self._releasing = True
        limit = len(self._pending)
        if self._schedule_release is not None:
            limit = min(limit, _MAX_OBSERVATIONS_PER_TURN)
        deadline = perf_counter() + _RELEASE_BUDGET_SECONDS
        try:
            with self._batch_notifications():
                for symptom_id in tuple(islice(self._pending, limit)):
                    # Previously delivered observations are live immediately. A newer
                    # observation for an undelivered symptom still replaces its snapshot.
                    event, observation = self._pending.pop(symptom_id)
                    self.event_bus.publish(event, **observation)
                    if self._schedule_release is not None and perf_counter() >= deadline:
                        break
        finally:
            self._releasing = False
            self._complete = not self._pending
            if not self._complete and self._schedule_release is not None:
                self._releasing = True
                try:
                    self._schedule_release(self._continue_release)
                except Exception:
                    self._releasing = False
                    raise
        return self._complete

    def _continue_release(self) -> bool:
        self._releasing = False
        return self.finish()

    def snapshot(self) -> dict[str, Any]:
        """Publish server-confirmed phase and countdown on the existing progress entity."""
        return {
            "phase": "complete" if self._complete else "settling",
            "duration_seconds": self.seconds,
            "remaining_seconds": 0
            if self._complete
            else max(0, math.ceil(self._deadline - self._clock())),
            "started_at": self._started_at.isoformat(),
            "ends_at": (self._started_at + timedelta(seconds=self.seconds)).isoformat(),
            "reported_at": datetime.now(timezone.utc).isoformat(),
            "deferred_symptom_count": len(self.diagnostic_symptoms),
        }
