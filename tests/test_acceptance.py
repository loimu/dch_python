"""Final end-to-end acceptance checks for the dch Python port.

These tests exercise the command through its public module entry point rather
than calling internal helpers.  They cover the original target command, the
documented fatal exit conventions, warnings, and temporary/backup cleanup.
The byte-for-byte Perl differential matrix lives in ``test_golden.py``.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FAKE_EDITOR = Path(__file__).with_name("fake_editor.py")
DATE = "Sat, 28 Nov 2026 12:00:00 +0000"

TARGET_COMMAND = [
    "--no-conf",
    "--create",
    "--package",
    "krusader",
    "-v",
    "4:2.10.0~dev~git20261128-1~stonking1",
    "-D",
    "stonking",
    "--force-distribution",
    "--date",
    DATE,
    "* Automatic upload from 20261128 (0fbda9e74)",
]

TARGET_OUTPUT = """\
krusader (4:2.10.0~dev~git20261128-1~stonking1) stonking; urgency=medium

  * * Automatic upload from 20261128 (0fbda9e74)

 -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000
"""

BASE_CHANGELOG = """\
demo (1.0-1) unstable; urgency=medium

  * Old change.

 -- Old Maint <old@example.com>  Sat, 21 Nov 2026 12:00:00 +0000
"""

UNRELEASED_CHANGELOG = BASE_CHANGELOG.replace(
    "1.0-1) unstable", "1.0-1) UNRELEASED"
)


def run_dch(args, cwd, editor_mode="touch", env_overrides=None):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT)
    env["DEBFULLNAME"] = "Test User"
    env["DEBEMAIL"] = "test@example.com"
    env["TZ"] = "UTC"
    env["LC_ALL"] = "C.UTF-8"
    env.pop("VISUAL", None)
    env["EDITOR"] = f"{sys.executable} {FAKE_EDITOR}"
    env["DCH_TEST_EDITOR"] = editor_mode
    env.pop("CHANGELOG", None)
    env.pop("DEB_VENDOR", None)
    if env_overrides:
        env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-m", "dch_python.cli"] + args,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )


def make_project(tmp_path, content=BASE_CHANGELOG):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        content, encoding="utf-8"
    )
    return tmp_path


def assert_no_temporary_files(project, name="changelog"):
    directory = project / "debian"
    assert not (directory / f"{name}.dch").exists()
    assert not (directory / f"{name}.dch~").exists()


def test_exact_target_command(tmp_path):
    """Run the acceptance command from the original porting request."""
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "target-project"
    (project / "debian").mkdir(parents=True)

    result = run_dch(
        TARGET_COMMAND, project, env_overrides={"HOME": str(home)}
    )
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""

    changelog = (project / "debian" / "changelog").read_text(
        encoding="utf-8"
    )
    assert changelog == TARGET_OUTPUT
    assert_no_temporary_files(project)


@pytest.mark.parametrize(
    "args, expected_status, expected_stderr",
    [
        (
            ["--no-conf", "-v", "not a version", "Bad version"],
            25,
            "dch-python: error: not a version is not a valid version",
        ),
        (
            ["--no-conf", "-a", "--date", "not a date", "New text"],
            2,
            "Date 'not a date' is not in RFC 5322 format.",
        ),
        (
            ["--no-conf", "-v", "0.9-1", "Lower version"],
            2,
            "is less than",
        ),
    ],
)
def test_fatal_paths_leave_source_untouched(
    tmp_path, args, expected_status, expected_stderr
):
    project = make_project(tmp_path)
    before = (project / "debian" / "changelog").read_bytes()

    result = run_dch(args, project)
    assert result.returncode == expected_status
    assert expected_stderr in result.stderr
    assert (project / "debian" / "changelog").read_bytes() == before
    assert_no_temporary_files(project)


def test_missing_changelog_fails_without_creating_files(tmp_path):
    result = run_dch(["--no-conf", "-a", "New text"], tmp_path)
    assert result.returncode == 2
    assert "Cannot find debian/changelog anywhere!" in result.stderr
    assert list(tmp_path.iterdir()) == []


def test_warning_path_still_succeeds_and_cleans_up(tmp_path):
    project = make_project(tmp_path)
    result = run_dch(
        [
            "--no-conf",
            "-v",
            "2.0",
            "--vendor",
            "Debian",
            "--no-auto-nmu",
            "--date",
            DATE,
            "Native entry",
        ],
        project,
    )
    assert result.returncode == 0
    assert (
        "New package version is Debian native whilst previous version was not"
        in result.stderr
    )
    content = (project / "debian" / "changelog").read_text(encoding="utf-8")
    assert "demo (2.0) UNRELEASED; urgency=medium" in content
    assert_no_temporary_files(project)


@pytest.mark.parametrize(
    "action, editor_mode",
    [
        ("append", "touch"),
        ("increment", "touch"),
        ("release", "noop"),
        ("edit", "noop"),
    ],
)
def test_successful_actions_clean_up_temporary_files(
    tmp_path, action, editor_mode
):
    project = make_project(tmp_path, UNRELEASED_CHANGELOG)
    common = ["--no-conf", "--vendor", "Debian", "--no-auto-nmu"]
    if action == "append":
        args = common + ["-a", "--date", DATE, "New text"]
    elif action == "increment":
        args = common + ["-i", "--date", DATE, "New text"]
    elif action == "release":
        args = common + [
            "-r", "--no-force-save-on-release", "--date", DATE
        ]
    else:
        args = common + ["-e"]

    result = run_dch(args, project, editor_mode=editor_mode)
    assert result.returncode == 0
    assert_no_temporary_files(project)
