"""Disposable installed-tool workspaces without inherited project credentials."""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


def isolated_environment(home: Path) -> dict[str, str]:
    """Allow only host executable essentials, replacing user/tool state roots."""
    home.mkdir(parents=True, exist_ok=True)
    names = ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP")
    env = {key: os.environ[key] for key in names if key in os.environ}
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        XDG_CONFIG_HOME=str(home / "config"),
        APPDATA=str(home / "appdata"),
        LOCALAPPDATA=str(home / "localappdata"),
        BEADS_NO_DAEMON="1",
        BEADS_NO_AUTO_UPDATE="1",
        BEADS_ACTOR="fixture",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        NO_COLOR="1",
        DO_NOT_TRACK="1",
    )
    return env


def installed_beads() -> Path:
    """Resolve a native Beads executable, avoiding Windows shell wrappers."""
    found = shutil.which("bd.exe") or shutil.which("bd")
    if found is None:
        raise FileNotFoundError("Installed Beads CLI is required")
    path = Path(found).resolve()
    if path.suffix.lower() in {".cmd", ".bat"}:
        path = path.parent / "node_modules" / "@beads" / "bd" / "bin" / "bd.exe"
    if not path.is_file():
        raise FileNotFoundError("Native Beads executable not found")
    return path


@dataclass(frozen=True)
class ToolWorkspace:
    """Run explicit argument arrays inside a dedicated workspace and environment."""

    root: Path
    environment: dict[str, str]

    def run(
        self,
        arguments: list[str],
        *,
        timeout: float = 60,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        """Capture real tool diagnostics; preserve nonzero outcomes when requested."""
        return subprocess.run(
            arguments,
            cwd=self.root,
            env=self.environment,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=check,
        )


def strictdoc_workspace(root: Path) -> ToolWorkspace:
    """Create valid and invalid document inputs for the installed StrictDoc CLI."""
    root.mkdir(parents=True, exist_ok=False)
    (root / "valid.sdoc").write_text(
        "[DOCUMENT]\nTITLE: Disposable fixture\n\n[REQUIREMENT]\n"
        "UID: FIXTURE-001\nTITLE: Fixture\nSTATEMENT: The fixture shall validate.\n",
        encoding="utf-8",
    )
    (root / "invalid.sdoc").write_text(
        "[DOCUMENT]\nNOT_A_FIELD: invalid\n", encoding="utf-8"
    )
    return ToolWorkspace(root.resolve(), isolated_environment(root / "home"))


def beads_workspace(root: Path) -> ToolWorkspace:
    """Initialize an independent embedded-Dolt tracker in a fresh Git root."""
    root.mkdir(parents=True, exist_ok=False)
    workspace = ToolWorkspace(root.resolve(), isolated_environment(root / "home"))
    workspace.run(["git", "init", "--quiet"])
    workspace.run(["git", "config", "user.name", "Disposable fixture"])
    workspace.run(["git", "config", "user.email", "fixture@invalid.example"])
    workspace.run(
        [
            str(installed_beads()),
            "init",
            "--prefix",
            "fixture",
            "--skip-hooks",
            "--skip-agents",
            "--quiet",
        ],
        timeout=120,
    )
    # Pin every subsequent invocation to this tracker, never ancestor discovery.
    workspace.environment["BEADS_DIR"] = str(root.resolve() / ".beads")
    location = json.loads(
        workspace.run([str(installed_beads()), "where", "--json"]).stdout
    )
    if Path(location["path"]).resolve() != root.resolve() / ".beads":
        raise RuntimeError("Disposable Beads routing did not resolve to its own root")
    return workspace
