"""Define language-independent identities, states and validated domain values."""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import NewType, Self
from uuid import UUID

ProjectId = NewType("ProjectId", UUID)
RunId = NewType("RunId", UUID)
RevisionId = NewType("RevisionId", UUID)
SegmentId = NewType("SegmentId", UUID)
TaskId = NewType("TaskId", UUID)
AttemptId = NewType("AttemptId", UUID)
ArtifactId = NewType("ArtifactId", UUID)
ReviewId = NewType("ReviewId", UUID)
DecisionId = NewType("DecisionId", UUID)
ManifestId = NewType("ManifestId", UUID)
Sha256 = NewType("Sha256", str)


class RunState(StrEnum):
    """Expose persisted run states without translated presentation text."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    WAITING_REVIEW = "WAITING_REVIEW"
    CANCELLING = "CANCELLING"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"
    COMPLETED = "COMPLETED"


class TaskState(StrEnum):
    """Distinguish a logical task from its individual execution attempts."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    RETRY_WAIT = "RETRY_WAIT"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class AttemptOutcome(StrEnum):
    """Retain the adapter result's raw status code."""

    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    CANCELLED = "CANCELLED"


class GateVerdict(StrEnum):
    """Represent registered gate classifications, excluding execution errors."""

    PASS = "PASS"
    FAIL = "FAIL"
    HUMAN_REQUIRED = "HUMAN_REQUIRED"


class DecisionOutcome(StrEnum):
    """Keep correction and rejection outcomes distinct from approval."""

    APPROVE = "APPROVE"
    REJECT = "REJECT"
    REQUEST_CORRECTIONS = "REQUEST_CORRECTIONS"


class ReviewState(StrEnum):
    """Track whether a review is still eligible for a decision."""

    PENDING = "pending"
    DECIDED = "decided"
    INVALIDATED = "invalidated"


class PublicationState(StrEnum):
    """Expose only verified complete publications to later evidence consumers."""

    RESERVED = "RESERVED"
    CONTENT_VERIFIED = "CONTENT_VERIFIED"
    PUBLISHED = "PUBLISHED"


def sha256_value(value: object) -> Sha256:
    """Refuse malformed or noncanonical digest representations."""
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("Expected a lowercase SHA-256 hexadecimal digest")
    return Sha256(value)


def nonblank(value: object) -> str:
    """Validate text without silently changing the versioned input bytes."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected nonblank text")
    return value


def finite_number(value: object) -> float:
    """Require a finite numeric policy value, excluding boolean coercion."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Expected a finite number")
    try:
        number = float(value)
    except OverflowError as error:
        raise ValueError("Expected a finite number") from error
    if not math.isfinite(number):
        raise ValueError("Expected a finite number")
    return number


@dataclass(frozen=True, slots=True)
class ArtifactReference:
    """Bind artifact identity as well as content, without proving publication."""

    id: ArtifactId
    sha256: Sha256
    size_bytes: int

    def __post_init__(self) -> None:
        """Validate references at construction before evidence hashing."""
        if not isinstance(self.id, UUID):
            raise ValueError("Artifact identity must be a UUID")
        sha256_value(self.sha256)
        if type(self.size_bytes) is not int or self.size_bytes < 0:
            raise ValueError("Artifact size must be a nonnegative integer")

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> Self:
        """Decode the transport-independent artifact reference schema."""
        identity = value.get("id")
        size = value.get("size_bytes")
        if not isinstance(identity, str) or type(size) is not int:
            raise ValueError("Malformed artifact identity or size")
        if set(value) != {"id", "sha256", "size_bytes"}:
            raise ValueError("Unexpected artifact reference fields")
        return cls(ArtifactId(UUID(identity)), sha256_value(value.get("sha256")), size)


@dataclass(frozen=True, slots=True)
class TemplateIdentity:
    """Pin registered code and its dependency lock for a submitted run.

    @relation(F005-SW-001, scope=class, role=Implementation)
    """

    template_id: str
    version_sha256: Sha256
    package_lock_sha256: Sha256

    def __post_init__(self) -> None:
        """Refuse incomplete template identities without consulting a registry."""
        nonblank(self.template_id)
        sha256_value(self.version_sha256)
        sha256_value(self.package_lock_sha256)


@dataclass(frozen=True, slots=True)
class GateResult:
    """Carry a valid classification against one exact gate-input digest."""

    gate_key: str
    input_binding_sha256: Sha256
    verdict: GateVerdict
    reason: str

    def __post_init__(self) -> None:
        """Prevent malformed classifications acquiring typed result authority."""
        nonblank(self.gate_key)
        sha256_value(self.input_binding_sha256)
        nonblank(self.reason)
        if not isinstance(self.verdict, GateVerdict):
            raise ValueError("Unknown gate verdict")

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> Self:
        """Validate a gate policy projection; storage validates evidence existence."""
        verdict = value.get("verdict")
        if not isinstance(verdict, str):
            raise ValueError("Missing gate verdict")
        return cls(
            nonblank(value.get("gate_key")),
            sha256_value(value.get("input_binding_sha256")),
            GateVerdict(verdict),
            nonblank(value.get("reason")),
        )


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Bound attempts including the first execution, with finite timing limits.

    @relation(F005-SW-003, scope=class, role=Implementation)
    """

    total_attempts: int
    retry_delay_seconds: float
    timeout_seconds: float

    def __post_init__(self) -> None:
        """Reject policies that could silently disable finite execution budgets."""
        if type(self.total_attempts) is not int or self.total_attempts < 1:
            raise ValueError("Total attempts must be a positive integer")
        if finite_number(self.retry_delay_seconds) < 0:
            raise ValueError("Retry delay must be nonnegative")
        if finite_number(self.timeout_seconds) <= 0:
            raise ValueError("Timeout must be positive")
