"""Recover ambiguously acknowledged durable transitions through normal fencing."""

from uuid import UUID

from workflow_platform.dispatcher.service import Dispatcher


def reconcile(*, dispatcher: Dispatcher, event_id: UUID) -> None:
    """Reconcile a transition without inventing a new remote submission identity.

    @relation(F005-SW-002, scope=function, role=Implementation)
    @relation(F005-SW-011, scope=function, role=Implementation)
    """
    dispatcher.dispatch_once(event_id=event_id)
