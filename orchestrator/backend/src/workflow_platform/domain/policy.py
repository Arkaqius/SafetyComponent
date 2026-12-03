"""Evaluate pure bounded-execution and evidence-release conditions."""

from collections.abc import Mapping, Sequence

from workflow_platform.domain.models import (
    DecisionOutcome,
    GateResult,
    GateVerdict,
    finite_number,
    sha256_value,
)


def attempt_timed_out(
    started_at_monotonic: float, now_monotonic: float, timeout_seconds: float,
) -> bool:
    """Expire at the exact per-attempt limit; process termination belongs to execution.

    @relation(F005-SW-003, scope=function, role=Implementation)
    """
    start = finite_number(started_at_monotonic)
    now = finite_number(now_monotonic)
    limit = finite_number(timeout_seconds)
    if limit <= 0 or now < start:
        raise ValueError("Invalid timeout limit or monotonic clock interval")
    return now - start >= limit


def retry_allowed(
    attempts_started: int, total_attempts: int,
    failed_at_monotonic: float, now_monotonic: float, retry_delay_seconds: float,
) -> bool:
    """Permit another attempt only inside its total budget and after the retry delay.

    @relation(F005-SW-003, scope=function, role=Implementation)
    """
    if type(total_attempts) is not int or total_attempts < 1:
        raise ValueError("Total attempts must be a positive integer")
    if type(attempts_started) is not int or attempts_started < 0:
        raise ValueError("Attempt count must be a nonnegative integer")
    failed_at = finite_number(failed_at_monotonic)
    now = finite_number(now_monotonic)
    delay = finite_number(retry_delay_seconds)
    if delay < 0 or now < failed_at:
        raise ValueError("Invalid retry delay or monotonic clock interval")
    return 0 < attempts_started < total_attempts and now - failed_at >= delay


def can_release(
    required_gates: Sequence[Mapping[str, object]],
    current_gate_bindings: Mapping[str, str],
    review_binding_sha256: str,
    decision: Mapping[str, object] | None,
    final_review_required: bool = False,
) -> bool:
    """Require complete current evidence and any required effective approval.

    The application must check current revision, review version, cancellation and
    authenticated decision ownership within the persisted transition transaction.
    This projection supplies no authority to bypass those checks.

    @relation(F005-SW-008, scope=function, role=Implementation)
    @relation(F005-SW-009, scope=function, role=Implementation)
    @relation(F005-SW-012, scope=function, role=Implementation)
    @relation(F005-SW-025, scope=function, role=Implementation)
    """
    try:
        sha256_value(review_binding_sha256)
        results = [GateResult.from_mapping(gate) for gate in required_gates]
        keys = [result.gate_key for result in results]
        if not keys or len(set(keys)) != len(keys):
            return False
        if set(keys) != set(current_gate_bindings):
            return False
        needs_approval = final_review_required
        for result in results:
            expected = sha256_value(current_gate_bindings[result.gate_key])
            if result.input_binding_sha256 != expected:
                return False
            if result.verdict == GateVerdict.FAIL:
                return False
            needs_approval |= result.verdict == GateVerdict.HUMAN_REQUIRED
        if decision is None:
            return not needs_approval
        return (
            decision.get("outcome") == DecisionOutcome.APPROVE
            and sha256_value(decision.get("binding_sha256")) == review_binding_sha256
        )
    except (ValueError, TypeError, AttributeError):
        # Malformed/error results never acquire positive authority.
        return False
