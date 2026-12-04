"""Pure policy boundaries distinguish gated progress from final human acceptance."""

import importlib
from types import ModuleType
from typing import Any

import pytest
from fixtures.clock import ControlledClock

CURRENT = "a" * 64
STALE = "b" * 64
REVIEW = "c" * 64


@pytest.fixture
def policy() -> ModuleType:
    """Load product only after collection so absent implementation stays red."""
    return importlib.import_module("workflow_platform.domain.policy")


@pytest.mark.parametrize(
    "elapsed,expected", [(9.999, False), (10.0, True), (10.001, True)]
)
def test_F005_UNIT_BOUNDARIES_timeout_is_measured_from_attempt_start(
    policy: ModuleType, controlled_clock: ControlledClock,
    elapsed: float, expected: bool,
) -> None:
    """F005-UNIT-BOUNDARIES: just below, exactly at, and above per-attempt limit.

    @relation(F005-SW-003, scope=function, role=Test)
    """
    controlled_clock.advance(123.0)
    started = controlled_clock.monotonic()
    controlled_clock.advance(elapsed)
    assert policy.attempt_timed_out(
        started_at_monotonic=started, now_monotonic=controlled_clock.monotonic(),
        timeout_seconds=10.0,
    ) is expected


@pytest.mark.parametrize("attempts,total,elapsed,expected", [
    (1, 1, 20.0, False), (1, 2, 4.999, False), (1, 2, 5.0, True),
    (1, 2, 5.001, True), (2, 2, 5.0, False), (3, 2, 50.0, False),
    (1, 3, 5.0, True), (2, 3, 5.0, True), (3, 3, 50.0, False),
])
def test_F005_UNIT_BOUNDARIES_retry_delay_and_total_include_initial_attempt(
    policy: ModuleType, controlled_clock: ControlledClock,
    attempts: int, total: int, elapsed: float, expected: bool,
) -> None:
    """F005-UNIT-BOUNDARIES: neither early retry nor extra final attempt is allowed.

    @relation(F005-SW-003, scope=function, role=Test)
    """
    controlled_clock.advance(71.0)
    failed_at = controlled_clock.monotonic()
    controlled_clock.advance(elapsed)
    assert policy.retry_allowed(
        attempts_started=attempts, total_attempts=total,
        failed_at_monotonic=failed_at,
        now_monotonic=controlled_clock.monotonic(), retry_delay_seconds=5.0,
    ) is expected


@pytest.mark.parametrize("name,value", [
    ("timeout_seconds", 0), ("timeout_seconds", -1),
    ("timeout_seconds", float("inf")), ("timeout_seconds", float("nan")),
    ("started_at_monotonic", float("nan")),
    ("now_monotonic", float("inf")),
])
def test_F005_UNIT_BOUNDARIES_timeout_refuses_invalid_limit(
    policy: ModuleType, name: str, value: float,
) -> None:
    """F005-UNIT-BOUNDARIES: invalid limits cannot silently disable supervision.

    @relation(F005-SW-003, scope=function, role=Test)
    """
    values = {"started_at_monotonic": 0.0, "now_monotonic": 1.0,
              "timeout_seconds": 10.0}
    values[name] = value
    with pytest.raises(ValueError):
        policy.attempt_timed_out(**values)


@pytest.mark.parametrize("name,value", [
    ("total_attempts", 0), ("total_attempts", -1), ("total_attempts", 1.5),
    ("total_attempts", float("inf")), ("attempts_started", -1),
    ("retry_delay_seconds", -1), ("retry_delay_seconds", float("nan")),
    ("retry_delay_seconds", float("inf")),
])
def test_F005_UNIT_BOUNDARIES_retry_refuses_invalid_policy(
    policy: ModuleType, name: str, value: float,
) -> None:
    """F005-UNIT-BOUNDARIES: attempts are finite integers and delay is finite.

    @relation(F005-SW-003, scope=function, role=Test)
    """
    values: dict[str, float] = {
        "attempts_started": 1, "total_attempts": 2,
        "failed_at_monotonic": 0.0, "now_monotonic": 5.0,
        "retry_delay_seconds": 5.0,
    }
    values[name] = value
    with pytest.raises(ValueError):
        policy.retry_allowed(**values)


@pytest.mark.parametrize("verdict", ["PASS", "FAIL", "HUMAN_REQUIRED"])
@pytest.mark.parametrize("outcome", [None, "APPROVE", "REJECT", "REQUEST_CORRECTIONS"])
@pytest.mark.parametrize("gate_current", [True, False])
@pytest.mark.parametrize("decision_current", [True, False])
@pytest.mark.parametrize("final_review_required", [False, True])
def test_F005_UNIT_BOUNDARIES_complete_gate_decision_binding_truth_table(
    policy: ModuleType, verdict: str, outcome: str | None,
    gate_current: bool, decision_current: bool, final_review_required: bool,
) -> None:
    """F005-UNIT-BOUNDARIES: all outcomes, decisions and stale/current bindings.

    @relation(F005-SW-008, scope=function, role=Test)
    @relation(F005-SW-009, scope=function, role=Test)
    @relation(F005-SW-012, scope=function, role=Test)
    @relation(F005-SW-025, scope=function, role=Test)
    """
    gate = {
        "gate_key": "tests", "verdict": verdict, "reason": "Declared check",
        "input_binding_sha256": CURRENT if gate_current else STALE,
    }
    decision = None if outcome is None else {
        "outcome": outcome,
        "binding_sha256": REVIEW if decision_current else STALE,
    }
    # Independent truth table derived from SYS-009/025. Explicit non-approval
    # decisions stop this revision; stale decisions are never effective authority.
    expected = gate_current and verdict != "FAIL"
    if outcome is not None:
        expected = expected and outcome == "APPROVE" and decision_current
    if verdict == "HUMAN_REQUIRED" or final_review_required:
        expected = expected and outcome == "APPROVE" and decision_current
    assert policy.can_release(
        required_gates=[gate], current_gate_bindings={"tests": CURRENT},
        review_binding_sha256=REVIEW, decision=decision,
        final_review_required=final_review_required,
    ) is expected


@pytest.mark.parametrize("failure_index", [0, 1, 2])
@pytest.mark.parametrize("outcome", [None, "APPROVE", "REJECT", "REQUEST_CORRECTIONS"])
def test_F005_UNIT_BOUNDARIES_fail_blocks_every_mixed_gate_order(
    policy: ModuleType, failure_index: int, outcome: str | None,
) -> None:
    """F005-UNIT-BOUNDARIES: approval cannot override any required FAIL.

    @relation(F005-SW-009, scope=function, role=Test)
    @relation(F005-SW-025, scope=function, role=Test)
    """
    gates = [
        {"gate_key": str(i), "input_binding_sha256": CURRENT,
         "verdict": verdict, "reason": "Declared result"}
        for i, verdict in enumerate(["PASS", "HUMAN_REQUIRED", "PASS"])
    ]
    gates[failure_index]["verdict"] = "FAIL"
    assert policy.can_release(
        required_gates=gates,
        current_gate_bindings={str(i): CURRENT for i in range(3)},
        review_binding_sha256=REVIEW,
        decision=None if outcome is None else {
            "outcome": outcome, "binding_sha256": REVIEW,
        },
        final_review_required=True,
    ) is False


@pytest.mark.parametrize("problem", [
    "missing", "malformed", "unknown_verdict", "exception", "timeout",
    "blank_reason", "missing_binding", "unregistered_key",
])
def test_F005_UNIT_BOUNDARIES_missing_or_unusable_gate_blocks_release(
    policy: ModuleType, problem: str,
) -> None:
    """F005-UNIT-BOUNDARIES: absent/invalid/execution-error results never advance.

    @relation(F005-SW-008, scope=function, role=Test)
    @relation(F005-SW-009, scope=function, role=Test)
    """
    gate: dict[str, Any] = {
        "gate_key": "tests", "input_binding_sha256": CURRENT,
        "verdict": "PASS", "reason": "Declared checks completed",
    }
    if problem == "malformed":
        gate = {"gate_key": "tests"}
    elif problem == "unknown_verdict":
        gate["verdict"] = "SUCCESS"
    elif problem in {"exception", "timeout"}:
        gate["verdict"] = "ERROR" if problem == "exception" else "TIMED_OUT"
    elif problem == "blank_reason":
        gate["reason"] = "   "
    elif problem == "missing_binding":
        del gate["input_binding_sha256"]
    elif problem == "unregistered_key":
        gate["gate_key"] = "other"
    assert policy.can_release(
        required_gates=[] if problem == "missing" else [gate],
        current_gate_bindings={"tests": CURRENT},
        review_binding_sha256=REVIEW,
        decision={"outcome": "APPROVE", "binding_sha256": REVIEW},
        final_review_required=True,
    ) is False


def test_F005_UNIT_BOUNDARIES_complete_required_bindings(policy: ModuleType) -> None:
    """F005-UNIT-BOUNDARIES: a passing subset is not the complete required set.

    @relation(F005-SW-008, scope=function, role=Test)
    @relation(F005-SW-009, scope=function, role=Test)
    """
    gate = {"gate_key": "schema", "input_binding_sha256": CURRENT,
            "verdict": "PASS", "reason": "Schema passed"}
    assert policy.can_release(
        required_gates=[gate],
        current_gate_bindings={"schema": CURRENT, "tests": CURRENT},
        review_binding_sha256=REVIEW,
        decision={"outcome": "APPROVE", "binding_sha256": REVIEW},
        final_review_required=True,
    ) is False
