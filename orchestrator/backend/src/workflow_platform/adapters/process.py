"""Own Linux process groups, gated exec and durable output spools.

Loading this execution adapter makes the hosting Linux process a child subreaper.
It can then reap managed descendants adopted after a worker owner dies. Reaping
and signalling below always target one verified group, never unrelated children.
"""

from __future__ import annotations

import ctypes
import os
import signal
import subprocess
import sys
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from uuid import UUID


class ProcessOwnershipError(RuntimeError):
    """Refuse signalling when the durable identity cannot prove group ownership."""


def _enable_subreaper() -> None:
    if sys.platform == "linux":
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
            raise OSError(ctypes.get_errno(), "Cannot adopt managed descendants")


_enable_subreaper()


@dataclass(frozen=True, slots=True)
class ProcessIdentity:
    """Bind a PID to its kernel lifetime, session, boot and PID namespace."""

    pid: int
    start_ticks: str
    group: int
    session: int
    boot: str
    namespace: str

    @classmethod
    def capture(cls, pid: int) -> ProcessIdentity | None:
        """Read a kernel identity; disappearance is distinct from malformed state."""
        try:
            fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        except FileNotFoundError:
            return None
        return cls(pid, fields[19], int(fields[2]), int(fields[3]),
                   Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                   os.readlink("/proc/self/ns/pid"))

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> ProcessIdentity:
        """Reject corrupt ownership instead of reducing identity to a bare PID."""
        integers = ("pid", "group", "session")
        strings = ("start_ticks", "boot", "namespace")
        if (set(value) != set(integers + strings)
                or any(type(value[key]) is not int or value[key] <= 0
                       for key in integers)
                or any(not isinstance(value[key], str) or not value[key]
                       for key in strings)):
            raise ProcessOwnershipError("Malformed process ownership")
        return cls(**value)

    def to_mapping(self) -> dict[str, Any]:
        """Serialize only non-secret kernel identity fields."""
        return asdict(self)

    def is_current(self) -> bool:
        """Compare full identity before interpreting a live PID as its old owner."""
        return self.capture(self.pid) == self

    def members(self) -> list[int]:
        """Enumerate this group only after checking namespace and lifetime."""
        current = self.capture(os.getpid())
        if (current is None or current.boot != self.boot
                or current.namespace != self.namespace
                or self.group != self.pid or self.session != self.pid
                or self.group == os.getpgrp()):
            raise ProcessOwnershipError("Managed process boundary cannot be verified")
        members: list[int] = []
        for path in Path("/proc").iterdir():
            if not path.name.isdigit():
                continue
            member = self.capture(int(path.name))
            if member is not None and member.group == self.group:
                members.append(member.pid)
        if members and not self.is_current():
            raise ProcessOwnershipError("Process group leader ownership is uncertain")
        return members


# The helper cannot exec the target until application ownership is committed.
# Owner death before release closes the pipe, making the helper exit harmlessly.
_GATED_EXEC = """
import os, sys
gate = int(sys.argv[1])
permission = os.read(gate, 1)
os.close(gate)
if permission != b'1':
    sys.exit(125)
os.execvpe(sys.argv[2], sys.argv[2:], os.environ)
"""


@dataclass(slots=True)
class ManagedProcess:
    """Keep a direct child and its one-use exec permission in the spawning owner."""

    process: subprocess.Popen[bytes]
    identity: ProcessIdentity
    gate: int | None

    def release(self) -> None:
        """Authorize exec only after the application has persisted ownership."""
        if self.gate is None:
            raise ProcessOwnershipError("Exec permission has already been consumed")
        try:
            os.write(self.gate, b"1")
        finally:
            os.close(self.gate)
            self.gate = None

    def close_gate(self) -> None:
        """Prevent a prepared helper from executing after failed acceptance."""
        if self.gate is not None:
            os.close(self.gate)
            self.gate = None


def spawn_prepared(
    *, attempt_id: UUID, argv: tuple[str, ...], cwd: Path, stdin: bytes,
) -> ManagedProcess:
    """Start a separate session with a closed exec gate and private file-backed IO.

    @relation(F005-SW-003, scope=function, role=Implementation)
    """
    if sys.platform != "linux":
        raise RuntimeError("Managed execution requires Linux")
    gate_read, gate_write = os.pipe()
    try:
        with spool_path(cwd, attempt_id, "stdin").open("xb") as input_file:
            os.fchmod(input_file.fileno(), 0o600)
            input_file.write(stdin)
        with (
            spool_path(cwd, attempt_id, "stdin").open("rb") as input_file,
            spool_path(cwd, attempt_id, "stdout").open("xb") as stdout,
            spool_path(cwd, attempt_id, "stderr").open("xb") as stderr,
        ):
            os.fchmod(stdout.fileno(), 0o600)
            os.fchmod(stderr.fileno(), 0o600)
            process = subprocess.Popen(
                (sys.executable, "-c", _GATED_EXEC, str(gate_read), *argv),
                cwd=cwd, stdin=input_file, stdout=stdout, stderr=stderr,
                start_new_session=True, pass_fds=(gate_read,), shell=False,
            )
        identity = ProcessIdentity.capture(process.pid)
        if identity is None:
            process.wait()
            raise ProcessOwnershipError("Prepared process disappeared")
        return ManagedProcess(process, identity, gate_write)
    except BaseException:
        os.close(gate_write)
        raise
    finally:
        os.close(gate_read)
        spool_path(cwd, attempt_id, "stdin").unlink(missing_ok=True)


def spool_path(cwd: Path, attempt_id: UUID, stream: str) -> Path:
    """Choose an internal output slot, never a caller-supplied executable path."""
    if stream not in {"stdin", "stdout", "stderr"}:
        raise ValueError("Unknown process stream")
    return cwd / f".attempt-{attempt_id}.{stream}"


def observed_returncode(identity: ProcessIdentity) -> int | None:
    """Observe child exit without reaping the leader that pins group identity."""
    if not identity.is_current():
        if identity.members():
            raise ProcessOwnershipError("Cannot observe a replaced process")
        raise ProcessOwnershipError("No exit observation from the owning process")
    try:
        result = os.waitid(os.P_PID, identity.pid,
                           os.WEXITED | os.WNOHANG | os.WNOWAIT)
    except ChildProcessError as error:
        raise ProcessOwnershipError("Process belongs to another live owner") from error
    if result is None:
        return None
    if result.si_code == os.CLD_EXITED:
        return int(result.si_status)
    return -int(result.si_status)


def reap_group(identity: ProcessIdentity, *, timeout: float = 5.0) -> int | None:
    """Reap only children in the verified managed group, including adopted orphans."""
    # Verify before the first reap; afterwards the leader may legitimately vanish.
    expected = {
        pid: ProcessIdentity.capture(pid) for pid in identity.members()
    }
    deadline = time.monotonic() + timeout
    returncode = None
    while True:
        for pid, member in list(expected.items()):
            current = ProcessIdentity.capture(pid)
            if current is None:
                del expected[pid]
                continue
            if member is None or current != member:
                raise ProcessOwnershipError("Managed descendant PID was replaced")
            try:
                reaped, status = os.waitpid(pid, os.WNOHANG)
                if reaped:
                    del expected[pid]
                    if pid == identity.pid:
                        returncode = os.waitstatus_to_exitcode(status)
            except ChildProcessError:
                pass  # A killed parent may not have reparented its child yet.
        remaining = []
        for path in Path("/proc").iterdir():
            if path.name.isdigit():
                member = ProcessIdentity.capture(int(path.name))
                if member is not None and member.group == identity.group:
                    remaining.append(member.pid)
        if not remaining:
            return returncode
        if any(pid not in expected for pid in remaining):
            raise ProcessOwnershipError("Unverified descendant appeared during reap")
        if time.monotonic() >= deadline:
            raise ProcessOwnershipError("Managed descendants have not been reaped")
        time.sleep(0.005)


def stop_group(identity: ProcessIdentity, grace_seconds: float) -> int | None:
    """Terminate, escalate and reap one verified group before reporting it stopped.

    @relation(F005-SW-003, scope=function, role=Implementation)
    @relation(F005-SW-004, scope=function, role=Implementation)
    """
    if not identity.members():
        return None
    try:
        os.killpg(identity.group, signal.SIGTERM)
    except ProcessLookupError:
        pass
    deadline = time.monotonic() + grace_seconds
    while time.monotonic() < deadline:
        # Keep the unreaped leader as proof of the group lifetime until KILL.
        time.sleep(min(0.005, max(0.0, deadline - time.monotonic())))
    if identity.members():
        try:
            os.killpg(identity.group, signal.SIGKILL)
        except ProcessLookupError:
            pass
    return reap_group(identity)
