"""Carry authenticated identity from the ingress to shared application services."""

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

OPERATOR_SCOPE_KEY = "workflow_platform.operator"


@dataclass(frozen=True, slots=True)
class OperatorPrincipal:
    """Represent service-established identity, never an input body or header."""

    actor_id: UUID
    credential_kind: str


def _operator(principal: object) -> OperatorPrincipal:
    if (
        not isinstance(principal, OperatorPrincipal)
        or principal.credential_kind != "operator"
        or not isinstance(principal.actor_id, UUID)
    ):
        raise PermissionError("Operator authentication required")
    return principal


def require_operator(scope: Mapping[str, object]) -> OperatorPrincipal:
    """Require the operator principal installed by the outer ASGI boundary.

    @relation(F005-SW-022, scope=function, role=Implementation)
    """
    return _operator(scope.get(OPERATOR_SCOPE_KEY))


def authorize_decision(principal: OperatorPrincipal, payload: object) -> UUID:
    """Supply the shared UI/MCP actor without accepting caller identity fields.

    Review reason, binding, timing and persistence validation belong to the review
    service. This seam establishes only the authority to submit a decision.

    @relation(F005-SW-010, scope=function, role=Implementation)
    @relation(F005-SW-015, scope=function, role=Implementation)
    @relation(F005-SW-022, scope=function, role=Implementation)
    """
    operator = _operator(principal)
    if not isinstance(payload, Mapping) or "actor" in payload or "actor_id" in payload:
        raise ValueError("Decision input must omit actor fields")
    return operator.actor_id
