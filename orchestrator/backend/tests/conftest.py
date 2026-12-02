"""Lazy isolated infrastructure and deterministic recovery fixtures."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from orchestrator.backend.tests.fixtures.clock import ControlledClock, FaultHooks
from orchestrator.backend.tests.fixtures.services import ServiceStack
from orchestrator.backend.tests.fixtures.tools import (
    ToolWorkspace,
    beads_workspace,
    strictdoc_workspace,
)


@pytest.fixture
def controlled_clock() -> ControlledClock:
    """Provide independent controlled wall/monotonic time per test."""
    return ControlledClock()


@pytest.fixture
def fault_hooks() -> FaultHooks:
    """Provide resettable one-shot boundary failures per test."""
    return FaultHooks()


@pytest.fixture
def service_stack(tmp_path: Path) -> Iterator[ServiceStack]:
    """Provision real services only when requested; unavailable Docker fails."""
    with ServiceStack(tmp_path / "services") as stack:
        yield stack


@pytest.fixture
def application_database(service_stack: ServiceStack) -> str:
    """Expose a dedicated real application DB, without simulating application code."""
    return service_stack.application_dsn


@pytest.fixture
def strictdoc_tools(tmp_path: Path) -> ToolWorkspace:
    """Provide disposable documents for the configured installed StrictDoc CLI."""
    return strictdoc_workspace(tmp_path / "strictdoc")


@pytest.fixture
def beads_tools(tmp_path: Path) -> ToolWorkspace:
    """Provide a dedicated embedded tracker without touching project work items."""
    return beads_workspace(tmp_path / "beads")
