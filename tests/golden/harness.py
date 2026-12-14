"""Differential test harness comparing dch_python with the Perl dch.

The golden tests run the same scenario through the original Perl script and
through the Python port in isolated project directories, then compare exit
status, generated file trees, and normalized diagnostics.  They are skipped
when Perl or the reference script is unavailable, so the normal test suite
still works on machines without the Perl dependencies.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple, Union

GOLDEN_DIR = Path(__file__).resolve().parent
TESTS_DIR = GOLDEN_DIR.parent
PROJECT_ROOT = TESTS_DIR.parent
REPO_ROOT = PROJECT_ROOT.parent
PERL_DCH = REPO_ROOT / "dch"
FAKE_EDITOR = TESTS_DIR / "fake_editor.py"
PYTHON = sys.executable

FileContent = Union[str, bytes]
FileTree = Tuple[Tuple[str, str, bytes], ...]


@lru_cache(maxsize=1)
def perl_dch_available() -> bool:
    """Return whether the Perl reference implementation can be executed."""
    perl = shutil.which("perl")
    if perl is None or not PERL_DCH.is_file():
        return False
    try:
        probe = subprocess.run(
            [perl, str(PERL_DCH), "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return probe.returncode == 0 and "This is dch" in probe.stdout


@dataclass(frozen=True)
class GoldenCase:
    """One differential scenario.

    ``files`` are written relative to the project work directory and
    ``home_files`` relative to the isolated HOME directory.  All paths are
    deterministic so the file-tree snapshot can be compared byte for byte.
    """

    name: str
    args: Sequence[str]
    files: Mapping[str, FileContent] = field(default_factory=dict)
    home_files: Mapping[str, FileContent] = field(default_factory=dict)
    env: Mapping[str, Optional[str]] = field(default_factory=dict)
    workdir_name: str = "work"
    origins_vendor: str = "Debian"
    editor_mode: Optional[str] = "touch"
    fake_arch: Optional[str] = "amd64"
    create_debian_dir: bool = True
    compare_exit: bool = True
    compare_stdout: bool = True
    compare_stderr: bool = True
    expect_failure: bool = False
    xfail: Optional[str] = None


@dataclass(frozen=True)
class RunResult:
    returncode: int
    stdout: str
    stderr: List[str]
    files: FileTree


def _write_tree(root: Path, files: Mapping[str, FileContent]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            content = content.encode("utf-8")
        path.write_bytes(content)


def _snapshot(root: Path) -> FileTree:
    """Return a deterministic description of every path below *root*.

    Harness-owned directories (HOME, origins, fake binaries) are excluded.
    Symlinks are recorded by target rather than followed.
    """
    entries: List[Tuple[str, str, bytes]] = []

    def visit(directory: str, prefix: str) -> None:
        with os.scandir(directory) as iterator:
            children = sorted(iterator, key=lambda entry: entry.name)
        for entry in children:
            if prefix == "" and entry.name in {"home", "origins", "bin"}:
                continue
            relative = prefix + entry.name
            if entry.is_symlink():
                target = os.readlink(entry.path)
                entries.append((relative, "link", target.encode("utf-8")))
            elif entry.is_dir(follow_symlinks=False):
                entries.append((relative, "dir", b""))
                visit(entry.path, relative + "/")
            else:
                with open(entry.path, "rb") as handle:
                    entries.append((relative, "file", handle.read()))

    visit(str(root), "")
    return tuple(entries)


def _make_origins(sandbox: Path, default_vendor: str) -> Path:
    origins = sandbox / "origins"
    origins.mkdir()
    for name, vendor in (
        ("default", default_vendor),
        ("debian", "Debian"),
        ("ubuntu", "Ubuntu"),
        ("tanglu", "Tanglu"),
    ):
        (origins / name).write_text(
            f"Vendor: {vendor}\n", encoding="utf-8"
        )
    return origins


def _make_fake_bin(sandbox: Path, arch: Optional[str]) -> Path:
    bin_dir = sandbox / "bin"
    bin_dir.mkdir()
    if arch is not None:
        script = bin_dir / "dpkg-architecture"
        script.write_text(
            "#!/bin/sh\n"
            "printf '%s\\n' \"$DCH_GOLDEN_ARCH\"\n",
            encoding="utf-8",
        )
        script.chmod(0o755)
    return bin_dir


def build_environment(
    case: GoldenCase, tool: str, sandbox: Path
) -> Dict[str, str]:
    env = os.environ.copy()
    for key in list(env):
        if key.startswith("DEBCHANGE_") or key.startswith("DEVSCRIPTS_"):
            env.pop(key, None)
    for key in (
        "DEB_VENDOR",
        "CHANGELOG",
        "VISUAL",
        "EDITOR",
        "DEBFULLNAME",
        "DEBEMAIL",
        "EMAIL",
        "NAME",
        "UBUMAIL",
        "DPKG_ORIGINS_DIR",
        "DCH_TEST_EDITOR",
        "DCH_TEST_EDITOR_LOG",
        "DCH_GOLDEN_ARCH",
    ):
        env.pop(key, None)

    env.update(
        {
            "HOME": str(sandbox / "home"),
            "TZ": "UTC",
            "LC_ALL": "C.UTF-8",
            "LANG": "C.UTF-8",
            "DEBFULLNAME": "Test User",
            "DEBEMAIL": "test@example.com",
            "DPKG_ORIGINS_DIR": str(sandbox / "origins"),
            "PATH": str(sandbox / "bin")
            + os.pathsep
            + env.get("PATH", ""),
        }
    )
    if case.fake_arch is not None:
        env["DCH_GOLDEN_ARCH"] = case.fake_arch
    if case.editor_mode is not None:
        env["EDITOR"] = f"{PYTHON} {FAKE_EDITOR}"
        env["DCH_TEST_EDITOR"] = case.editor_mode
    if tool == "python":
        env["PYTHONPATH"] = str(PROJECT_ROOT)

    for key, value in case.env.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


def normalize_stderr(
    data: bytes, sandbox: Optional[Path] = None
) -> List[str]:
    """Normalize program prefixes so Perl and Python diagnostics compare.

    Perl prefixes warnings with ``dch warning:`` and fatal errors with the
    source line; Python uses logging levels.  The press-RETURN prompt has no
    Python equivalent because the port never blocks on stdin.
    """
    text = data.decode("utf-8", "surrogateescape")
    lines: List[str] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if "Press RETURN to continue" in line:
            continue
        if sandbox is not None:
            line = line.replace(str(sandbox), "<sandbox>")
        if "Dpkg::Version->is_native()" in line:
            # Dpkg::Version deprecation notice emitted by this Perl version.
            continue
        line = line.replace("dch-python", "dch")
        line = re.sub(r"^dch: fatal error at line \d+:$", "", line)
        line = re.sub(r"^fatal error at line \d+:$", "", line)
        line = re.sub(r"^(?:WARNING|ERROR):\s?", "", line)
        line = re.sub(r"^dch warning:\s?", "", line)
        line = re.sub(r"^dch:\s+", "", line)
        # The invalid-date diagnostic includes the current time, which
        # naturally differs between the two consecutive runs.
        line = re.sub(
            r"(Date '[^']*' is not in RFC 5322 format\. Example: ).*$",
            r"\1<date>",
            line,
        )
        if line.strip():
            lines.append(line)
    return lines


def run_tool(case: GoldenCase, tool: str, sandbox: Path) -> RunResult:
    workdir = sandbox / case.workdir_name
    (sandbox / "home").mkdir(parents=True)
    _make_origins(sandbox, case.origins_vendor)
    _make_fake_bin(sandbox, case.fake_arch)
    workdir.mkdir(parents=True)
    if case.create_debian_dir:
        (workdir / "debian").mkdir()
    _write_tree(workdir, case.files)
    _write_tree(sandbox / "home", case.home_files)

    env = build_environment(case, tool, sandbox)
    if tool == "perl":
        command = [shutil.which("perl") or "perl", str(PERL_DCH)]
    else:
        command = [PYTHON, "-m", "dch_python.cli"]

    result = subprocess.run(
        command + list(case.args),
        cwd=workdir,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
    )
    return RunResult(
        returncode=result.returncode,
        stdout=result.stdout.decode("utf-8", "surrogateescape"),
        stderr=normalize_stderr(result.stderr, sandbox),
        files=_snapshot(sandbox),
    )


def run_case_pair(case: GoldenCase, root: Path) -> Tuple[RunResult, RunResult]:
    """Run *case* in two isolated sandboxes and return both results."""
    perl = run_tool(case, "perl", root / "perl")
    python = run_tool(case, "python", root / "python")
    return perl, python


def describe_difference(perl: RunResult, python: RunResult) -> str:
    """Return a readable summary of the first mismatch between results."""
    details: List[str] = []
    if perl.returncode != python.returncode:
        details.append(
            f"exit status: perl={perl.returncode} python={python.returncode}"
        )
    if perl.files != python.files:
        perl_paths = {path for path, _, _ in perl.files}
        python_paths = {path for path, _, _ in python.files}
        if perl_paths != python_paths:
            details.append(
                "paths only in perl: "
                + repr(sorted(perl_paths - python_paths))
            )
            details.append(
                "paths only in python: "
                + repr(sorted(python_paths - perl_paths))
            )
        for name, kind, content in perl.files:
            match = next(
                (item for item in python.files if item[0] == name), None
            )
            if match is None or match[1:] == (kind, content):
                continue
            details.append(
                f"{name}: perl={kind}:{content!r} "
                f"python={match[1]}:{match[2]!r}"
            )
            break
    if perl.stderr != python.stderr:
        details.append(f"stderr: perl={perl.stderr!r}")
        details.append(f"stderr: python={python.stderr!r}")
    if perl.stdout != python.stdout:
        details.append(f"stdout: perl={perl.stdout!r}")
        details.append(f"stdout: python={python.stdout!r}")
    return "\n".join(details)
