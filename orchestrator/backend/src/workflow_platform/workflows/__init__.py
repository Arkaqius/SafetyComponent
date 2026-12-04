"""Expose trusted packaged workflow declarations and exact-version resolution."""

from workflow_platform.workflows.definitions import WorkflowTemplate
from workflow_platform.workflows.registry import (
    VersionUnavailable,
    WorkflowRegistry,
    WorkflowRegistryError,
)

__all__ = [
    "VersionUnavailable", "WorkflowRegistry", "WorkflowRegistryError",
    "WorkflowTemplate",
]
