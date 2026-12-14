import os
import re
import subprocess
import sys

import pytest

import dch_python.cli as cli_module
import dch_python.bts as bts_module
from dch_python.bts import BugStatus, BtsError
from dch_python.version import DebianVersion

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAKE_EDITOR = os.path.join(os.path.dirname(__file__), "fake_editor.py")


def run_dch(args, cwd, editor_mode="touch", env_overrides=None):
    env = os.environ.copy()
    env["PYTHONPATH"] = PROJECT_ROOT
    env["DEBFULLNAME"] = "Test User"
    env["DEBEMAIL"] = "test@example.com"
    # sensible-editor honors EDITOR.  The default fake editor only updates
    # the temporary file's mtime so release tests count as a saved edit.
    env.pop("VISUAL", None)
    env["EDITOR"] = f"{sys.executable} {FAKE_EDITOR}"
    env["DCH_TEST_EDITOR"] = editor_mode
    if env_overrides:
        env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-m", "dch_python.cli"] + args,
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

def test_create_changelog(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch([
        "--create", "--package", "krusader",
        "-v", "4:2.10.0~dev~git20261128-1~stonking1",
        "--force-distribution", "--distribution", "stonking",
        "* Automatic upload from 20261128 (0fbda9e74)",
    ], tmp_path)
    changelog = tmp_path / "debian" / "changelog"
    assert changelog.exists()
    content = changelog.read_text(encoding="utf-8")
    assert "krusader (4:2.10.0~dev~git20261128-1~stonking1) stonking; urgency=medium" in content
    assert "* Automatic upload from 20261128 (0fbda9e74)" in content
    assert "Test User <test@example.com>" in content


BASE_CHANGELOG = (
    "krusader (1.0-1) unstable; urgency=medium\n\n"
    "  * Old\n\n"
    " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
)


def test_changelog_environment_variable_selects_file(tmp_path):
    (tmp_path / "debian").mkdir()
    custom = tmp_path / "custom-changelog"
    custom.write_text(BASE_CHANGELOG, encoding="utf-8")
    distractor = tmp_path / "debian" / "changelog"
    distractor.write_text(
        BASE_CHANGELOG.replace("1.0-1", "0.5-1"), encoding="utf-8"
    )

    run_dch(
        [
            "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", "Sat, 28 Nov 2026 12:00:00 +0000", "New text",
        ],
        tmp_path,
        env_overrides={"CHANGELOG": str(custom)},
    )

    assert "New text" in custom.read_text(encoding="utf-8")
    assert "New text" not in distractor.read_text(encoding="utf-8")


def test_changelog_option_overrides_environment(tmp_path):
    (tmp_path / "debian").mkdir()
    explicit = tmp_path / "explicit-changelog"
    explicit.write_text(BASE_CHANGELOG, encoding="utf-8")
    environment = tmp_path / "environment-changelog"
    environment.write_text(BASE_CHANGELOG, encoding="utf-8")

    run_dch(
        [
            "-c", str(explicit), "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", "Sat, 28 Nov 2026 12:00:00 +0000", "New text",
        ],
        tmp_path,
        env_overrides={"CHANGELOG": str(environment)},
    )

    assert "New text" in explicit.read_text(encoding="utf-8")
    assert "New text" not in environment.read_text(encoding="utf-8")


def test_empty_changelog_environment_variable_is_ignored(tmp_path):
    (tmp_path / "debian").mkdir()
    changelog = tmp_path / "debian" / "changelog"
    changelog.write_text(BASE_CHANGELOG, encoding="utf-8")

    run_dch(
        [
            "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", "Sat, 28 Nov 2026 12:00:00 +0000", "New text",
        ],
        tmp_path,
        env_overrides={"CHANGELOG": ""},
    )

    assert "New text" in changelog.read_text(encoding="utf-8")


def test_increment_changelog(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch([
        "--create", "--package", "krusader",
        "-v", "1.0-1", "--distribution", "unstable", "* Initial",
    ], tmp_path)
    run_dch(
        ["-i", "--vendor", "Debian", "--no-auto-nmu", "Second entry"],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-2) UNRELEASED" in content
    assert "* Second entry" in content
    assert "krusader (1.0-1) unstable" in content


def test_warn_new_version_becomes_native(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(
        ["--create", "--package", "krusader", "-v", "1.0-1", "* Initial"],
        tmp_path,
    )
    result = run_dch(["-v", "2.0", "Native entry"], tmp_path)
    assert (
        "New package version is Debian native whilst previous version was not"
        in result.stderr
    )


def test_warn_new_version_becomes_non_native(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(
        ["--create", "--package", "krusader", "-v", "1.0", "* Initial"],
        tmp_path,
    )
    result = run_dch(["-v", "2.0-1", "Non-native entry"], tmp_path)
    assert (
        "Previous package version was Debian native whilst new version is not"
        in result.stderr
    )


def test_no_native_transition_warning_for_same_packaging(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(
        ["--create", "--package", "krusader", "-v", "1.0-1", "* Initial"],
        tmp_path,
    )
    result = run_dch(["-v", "1.1-1", "Non-native entry"], tmp_path)
    assert "Debian native whilst" not in result.stderr


def test_epoch_does_not_confuse_native_detection(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(
        ["--create", "--package", "krusader", "-v", "1:1.0", "* Initial"],
        tmp_path,
    )
    result = run_dch(["-v", "1:1.1", "Native entry"], tmp_path)
    assert "Debian native whilst" not in result.stderr
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1:1.1)" in content


def test_append_updates_existing_stanza(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch([
        "--create", "--package", "krusader",
        "-v", "1.0-1", "--distribution", "unstable", "* Initial",
    ], tmp_path)
    run_dch(["-a", "Appended"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.count("krusader (1.0-1)") == 1
    assert "* Initial" in content
    assert "* Appended" in content


def test_release_updates_distribution(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch([
        "--create", "--package", "krusader",
        "-v", "1.0-1", "* Initial",
    ], tmp_path)
    run_dch(["--release", "--vendor", "Debian"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1) unstable" in content
    assert "UNRELEASED" not in content


def test_create_empty(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(["--create", "--package", "krusader", "-v", "1.0-1", "--empty"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1) UNRELEASED" in content
    assert "* " not in content


def test_bad_version_requires_force(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(["--create", "--package", "krusader", "-v", "1.0-1", "* Initial"], tmp_path)
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(["-v", "0.9-1", "Bad"], tmp_path)
    run_dch(["-b", "-v", "0.9-1", "Forced"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (0.9-1)" in content


def test_allow_lower_version_pattern(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(
        ["--create", "--package", "krusader", "-v", "1.0-1", "* Initial"],
        tmp_path,
    )
    result = run_dch(
        [
            "-v", "0.9-1", "--allow-lower-version", r"^0\.",
            "--vendor", "Debian", "Lower",
        ],
        tmp_path,
    )
    assert "new version (0.9-1) is less than" in result.stderr
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith("krusader (0.9-1) UNRELEASED")


def test_allow_lower_version_pattern_must_match(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(
        ["--create", "--package", "krusader", "-v", "1.0-1", "* Initial"],
        tmp_path,
    )
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(
            [
                "-v", "0.9-1", "--allow-lower-version", r"^1\.",
                "--vendor", "Debian", "Lower",
            ],
            tmp_path,
        )


@pytest.mark.parametrize("version", ["banana", "1.0-2-", "1.0 1"])
def test_invalid_new_version_rejected_even_with_force(tmp_path, version):
    (tmp_path / "debian").mkdir()
    run_dch(
        ["--create", "--package", "krusader", "-v", "1.0-1", "* Initial"],
        tmp_path,
    )
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(["-b", "-v", version, "Bad"], tmp_path)


@pytest.mark.parametrize(
    "version,valid",
    [
        ("1.0", True),
        ("1.0-1", True),
        ("0:1.0-1", True),
        ("1:2:3-1", True),
        ("1.0-1:", True),
        ("1.0-1~", True),
        ("1:", True),
        ("", False),
        ("banana", False),
        ("1.0-1 ", False),
        ("1.0-", False),
        ("1.0-1-", False),
        (":1.0", False),
        ("1.0:1", False),
        ("1.0_1", False),
        ("not a version", False),
    ],
)
def test_version_validation(version, valid):
    assert cli_module.version_is_valid(version) is valid


def test_epoch_participates_in_lower_version_check(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(
        ["--create", "--package", "krusader", "-v", "1:1.0-1", "* Initial"],
        tmp_path,
    )
    # 2.0-1 is epoch 0, so it is lower than 1:1.0-1.
    result = run_dch(
        ["-b", "-v", "2.0-1", "--vendor", "Debian", "Lower"], tmp_path
    )
    assert "new version (2.0-1) is less than" in result.stderr
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith("krusader (2.0-1) UNRELEASED")


def test_lower_version_uses_dpkg_version_rules(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (2.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    # Dpkg::Version accepts "1:" and sorts it below 2.0-1, even though
    # dpkg --compare-versions rejects its syntax.
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(["-v", "1:", "--vendor", "Debian", "Bad"], tmp_path)
    run_dch(["-b", "-v", "1:", "--vendor", "Debian", "Forced"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith("krusader (1:) UNRELEASED")


@pytest.mark.parametrize(
    "left,right,lower",
    [
        ("1.0~rc1-1", "1.0-1", True),
        ("1.0-1", "1.0-1", False),
        ("1.0-1", "1.0-1.1", True),
        ("1.0-1", "1.0-1+b1", True),
        ("1.0-1:", "1.0-1", False),
        ("1:1.0-1", "2.0-1", False),
        ("1:", "2.0-1", True),
        ("2.0-1", "1:", False),
    ],
)
def test_compare_versions(left, right, lower):
    assert cli_module.compare_versions(left, right) is lower


def test_date_override(tmp_path):
    (tmp_path / "debian").mkdir()
    date = "Sat, 28 Nov 2026 12:00:00 +0000"
    run_dch(["--create", "--package", "krusader", "-v", "1.0-1", "--date", date, "* Initial"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert date in content


def test_create_requires_debian_directory(tmp_path):
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(["--create", "--package", "krusader", "-v", "1.0-1", "* Initial"], tmp_path)


def test_create_default_placeholder(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(["--create", "--package", "krusader"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (VERSION) UNRELEASED" in content
    assert "Initial release. (Closes: #XXXXXX)" in content


def test_create_invalid_package_keeps_placeholder(tmp_path):
    (tmp_path / "debian").mkdir()
    result = run_dch(
        ["--create", "--package", "Bad_Package", "-v", "1.0-1", "* Initial"],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith("PACKAGE (1.0-1)")
    assert "illegal package name" in result.stderr


def test_release_uses_previous_distribution(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) UNRELEASED; urgency=medium\n\n"
        "  * Current\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n\n"
        "krusader (1.0-0) experimental; urgency=low\n\n"
        "  * Older\n\n"
        " -- Test User <test@example.com>  Fri, 27 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["--release", "--vendor", "Debian"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1) experimental; urgency=medium" in content


@pytest.mark.parametrize(
    "version,expected",
    [
        ("1.0-1~bpo13+1", "trixie-backports"),
        ("1.0-1+deb13u1", "trixie"),
    ],
)
def test_release_uses_version_distribution_indicator(
    tmp_path, version, expected
):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        f"krusader ({version}) UNRELEASED; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["--release", "--vendor", "Debian"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert f"krusader ({version}) {expected}; urgency=medium" in content


def test_release_line_overrides_version_indicator(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1~bpo13+1) UNRELEASED; urgency=medium\n\n"
        "  * Upload to unstable.\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["--release", "--vendor", "Debian"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert (
        "krusader (1.0-1~bpo13+1) unstable; urgency=medium" in content
    )


def test_release_ignores_unreleased_previous_distribution(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) UNRELEASED; urgency=medium\n\n"
        "  * Current\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n\n"
        "krusader (1.0-0) UNRELEASED; urgency=low\n\n"
        "  * Older\n\n"
        " -- Test User <test@example.com>  Fri, 27 Nov 2026 12:00:00 +0000\n\n"
        "krusader (0.9-1) experimental; urgency=low\n\n"
        "  * Oldest\n\n"
        " -- Test User <test@example.com>  Thu, 26 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["--release", "--vendor", "Debian"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1) unstable; urgency=medium" in content


def test_ubuntu_release_version_indicator_beats_resolute(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1~bpo13+1) UNRELEASED; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["--release", "--vendor", "Ubuntu", "--no-auto-nmu"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert (
        "krusader (1.0-1~bpo13+1) trixie-backports; urgency=medium"
        in content
    )


def test_release_unknown_version_indicator_falls_back(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1~bpo99+1) UNRELEASED; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["--release", "--vendor", "Debian"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1~bpo99+1) unstable; urgency=medium" in content


def test_release_explicit_distribution_beats_indicator(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1~bpo13+1) UNRELEASED; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        ["--release", "-D", "experimental", "--vendor", "Debian"], tmp_path
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert (
        "krusader (1.0-1~bpo13+1) experimental; urgency=medium" in content
    )


def test_release_previous_distribution_preserves_suffix(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) UNRELEASED; urgency=medium\n\n"
        "  * Current\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n\n"
        "krusader (1.0-0) bookworm-security; urgency=low\n\n"
        "  * Older\n\n"
        " -- Test User <test@example.com>  Fri, 27 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["--release", "--vendor", "Debian"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1) bookworm-security; urgency=medium" in content


def test_ubuntu_release_ignores_previous_distribution(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) UNRELEASED; urgency=medium\n\n"
        "  * Current\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n\n"
        "krusader (1.0-0) noble; urgency=low\n\n"
        "  * Older\n\n"
        " -- Test User <test@example.com>  Fri, 27 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["--release", "--vendor", "Ubuntu", "--no-auto-nmu"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1) resolute; urgency=medium" in content


def test_append_preserves_trailer_by_default(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["-a", "Appended"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "* Appended" in content
    assert " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000" in content
    assert " -- Test User <test@example.com>" not in content


def test_no_mainttrailer_updates_trailer(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["-a", "--no-mainttrailer", "Appended"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert " -- Test User <test@example.com>" in content


def test_check_dirname_level_one_after_chdir(tmp_path):
    root = tmp_path / "krusader-1.0"
    (root / "debian").mkdir(parents=True)
    (root / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    subdir = root / "debian" / "subdir"
    subdir.mkdir()
    run_dch(
        ["-i", "--vendor", "Debian", "--no-auto-nmu", "From subdir"],
        subdir,
    )
    content = (root / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-2) UNRELEASED" in content


def test_check_dirname_level_two_rejects_bad_directory(tmp_path):
    workdir = tmp_path / "wrong"
    (workdir / "debian").mkdir(parents=True)
    (workdir / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(
            ["-i", "--no-auto-nmu", "--check-dirname-level", "2", "Entry"],
            workdir,
        )


def test_package_only_with_supported_actions(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(["--create", "--package", "krusader", "-v", "1.0-1", "* Initial"], tmp_path)
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(["-a", "--package", "krusader", "Entry"], tmp_path)


def test_bad_date_rejected(tmp_path):
    (tmp_path / "debian").mkdir()
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(
            ["--create", "--package", "krusader", "-v", "1.0-1", "--date", "not a date"],
            tmp_path,
        )


def test_auto_nmu_detected(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    (tmp_path / "debian" / "control").write_text(
        "Source: krusader\nMaintainer: Other Maint <other@example.com>\n",
        encoding="utf-8",
    )
    run_dch(["-i", "--vendor", "Debian", "NMU entry"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1.1) UNRELEASED" in content


def test_controlmaint_uses_control_field(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    (tmp_path / "debian" / "control").write_text(
        "Source: krusader\nMaintainer: Control Person <control@example.com>\n",
        encoding="utf-8",
    )
    run_dch(["-i", "-M", "Controlled"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert " -- Control Person <control@example.com>" in content


def test_controlmaint_requires_control_file(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        BASE_CHANGELOG, encoding="utf-8"
    )
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(["-i", "-M", "Controlled"], tmp_path)


def test_controlmaint_rejects_invalid_maintainer(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        BASE_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "control").write_text(
        "Source: krusader\nMaintainer: no-address\n", encoding="utf-8"
    )
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(["-i", "-M", "Controlled"], tmp_path)


def test_maintmaint_keeps_previous_trailer(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        BASE_CHANGELOG, encoding="utf-8"
    )
    run_dch(
        [
            "-a", "-m", "--vendor", "Debian", "--no-auto-nmu",
            "--date", "Sat, 28 Nov 2026 12:00:00 +0000", "New text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert " -- Old Maint <old@example.com>" in content
    assert "Test User" not in content


def test_closes_adds_bug_lines(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(
        ["--create", "--package", "krusader", "-v", "1.0-1", "* Initial"],
        tmp_path,
    )
    run_dch(
        ["-a", "--no-query", "--closes", "123456,#234567", "Fix things"],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "  * Closes: #123456:\n" in content
    assert "  * Closes: #234567:\n" in content
    assert "  * Fix things" in content


def test_closes_query_uses_bts_titles(tmp_path, monkeypatch, caplog):
    (tmp_path / "debian").mkdir()
    changelog = tmp_path / "debian" / "changelog"
    changelog.write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def get_bugs(self, **parameters):
            assert parameters == {"src": "krusader"}
            return ["123456"]

        def get_status(self, bug_numbers):
            assert [str(number) for number in bug_numbers] == ["123456"]
            return {
                "123456": BugStatus(
                    subject="krusader: Fix the crash",
                    package="krusader",
                    source="krusader",
                )
            }

    monkeypatch.setattr(bts_module, "DebbugsClient", FakeClient)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEBFULLNAME", "Test User")
    monkeypatch.setenv("DEBEMAIL", "test@example.com")
    monkeypatch.setenv("EDITOR", f"{sys.executable} {FAKE_EDITOR}")
    monkeypatch.setenv("DCH_TEST_EDITOR", "touch")
    monkeypatch.delenv("VISUAL", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "dch-python", "-a", "--closes", "123456", "--vendor", "Debian",
            "--no-auto-nmu", "Fix it",
        ],
    )

    assert cli_module.main() == 0
    content = changelog.read_text(encoding="utf-8")
    assert (
        '  * Fix "Fix the crash" <explain what you changed and why> '
        "(Closes:\n    #123456)\n"
    ) in content
    assert "could not query" not in caplog.text


def test_closes_query_failure_falls_back_to_plain_entries(
    tmp_path, monkeypatch, caplog
):
    (tmp_path / "debian").mkdir()
    changelog = tmp_path / "debian" / "changelog"
    changelog.write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )

    class FailingClient:
        def __init__(self, *args, **kwargs):
            pass

        def get_bugs(self, **parameters):
            raise BtsError("network unavailable")

    monkeypatch.setattr(bts_module, "DebbugsClient", FailingClient)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEBFULLNAME", "Test User")
    monkeypatch.setenv("DEBEMAIL", "test@example.com")
    monkeypatch.setenv("EDITOR", f"{sys.executable} {FAKE_EDITOR}")
    monkeypatch.setenv("DCH_TEST_EDITOR", "touch")
    monkeypatch.delenv("VISUAL", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "dch-python", "-a", "--closes", "123456", "--vendor", "Debian",
            "--no-auto-nmu", "Fix it",
        ],
    )

    assert cli_module.main() == 0
    content = changelog.read_text(encoding="utf-8")
    assert "  * Closes: #123456:\n" in content
    assert 'Fix "Fix the crash"' not in content
    assert (
        "could not query the bug-tracking system: network unavailable"
        in caplog.text
    )


def test_closes_query_initial_release_suppresses_placeholder(
    tmp_path, monkeypatch
):
    (tmp_path / "debian").mkdir()
    changelog = tmp_path / "debian" / "changelog"

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def get_bugs(self, **parameters):
            return []

        def get_status(self, bug_numbers):
            return {
                "234567": BugStatus(
                    subject="ITP: knext -- new file manager",
                    package="wnpp",
                    source="wnpp",
                )
            }

    monkeypatch.setattr(bts_module, "DebbugsClient", FakeClient)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEBFULLNAME", "Test User")
    monkeypatch.setenv("DEBEMAIL", "test@example.com")
    monkeypatch.setenv("EDITOR", f"{sys.executable} {FAKE_EDITOR}")
    monkeypatch.setenv("DCH_TEST_EDITOR", "touch")
    monkeypatch.delenv("VISUAL", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "dch-python", "--create", "--package", "krusader-next",
            "-v", "1.0-1", "--closes", "234567", "--vendor", "Debian",
            "--no-auto-nmu",
        ],
    )

    assert cli_module.main() == 0
    content = changelog.read_text(encoding="utf-8")
    assert (
        "  * Initial release. "
        "(Closes: #234567: ITP: knext -- new file manager)\n"
    ) in content
    assert "#XXXXXX" not in content


def test_create_with_closes_keeps_initial_release_placeholder(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(
        [
            "--create", "--package", "krusader", "-v", "1.0-1",
            "--no-query", "--closes", "123456", "--vendor", "Debian",
            "--no-auto-nmu",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert (
        "  * Closes: #123456:\n"
        "  * Initial release. (Closes: #XXXXXX)\n"
    ) in content


def test_closes_can_be_repeated_on_the_command_line(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [
            "-a", "--no-query", "--closes", "123456", "--closes", "234567",
            "--vendor", "Debian", "--no-auto-nmu", "Fix things",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "  * Closes: #123456:\n" in content
    assert "  * Closes: #234567:\n" in content


def test_invalid_closes_without_query_warns_and_is_ignored(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    result = run_dch(
        [
            "-a", "--no-query", "--closes", "12", "--vendor", "Debian",
            "--no-auto-nmu", "Fix things",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "Closes: #12:" not in content
    assert "Bug number 12 is invalid; ignoring" in result.stderr


def test_create_fromdirname(tmp_path):
    root = tmp_path / "krusader-1.2"
    (root / "debian").mkdir(parents=True)
    run_dch(["--create", "-d", "--empty"], root)
    content = (root / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith("krusader (1.2-1) UNRELEASED")


def test_fromdirname_increments_revision_for_same_upstream(tmp_path):
    root = tmp_path / "krusader-1.0"
    (root / "debian").mkdir(parents=True)
    (root / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["-d", "--no-auto-nmu", "Entry"], root)
    content = (root / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith("krusader (1.0-2) UNRELEASED")


def test_fromdirname_increments_nmu_revision_without_folding(tmp_path):
    root = tmp_path / "krusader-1.0"
    (root / "debian").mkdir(parents=True)
    (root / "debian" / "changelog").write_text(
        "krusader (1.0-1.1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["-d", "--no-auto-nmu", "Entry"], root)
    content = (root / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith("krusader (1.0-1.2) UNRELEASED")


def test_fromdirname_rejects_trailing_extra(tmp_path):
    root = tmp_path / "krusader-1.0"
    (root / "debian").mkdir(parents=True)
    (root / "debian" / "changelog").write_text(
        "krusader (1.0-1~) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    with pytest.raises(subprocess.CalledProcessError) as excinfo:
        run_dch(["-d", "--vendor", "Debian", "--no-auto-nmu", "Entry"], root)
    assert "Cannot determine new Debian revision" in excinfo.value.stderr


def test_fromdirname_lower_version_requires_force(tmp_path):
    root = tmp_path / "krusader-0.9"
    (root / "debian").mkdir(parents=True)
    (root / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(["-d", "--vendor", "Debian", "--no-auto-nmu", "Entry"], root)
    run_dch(
        ["-d", "-b", "--vendor", "Debian", "--no-auto-nmu", "Entry"], root
    )
    content = (root / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith("krusader (0.9-1) UNRELEASED")


def test_fromdirname_preserves_revision_in_upstream(tmp_path):
    root = tmp_path / "krusader-1.0-0"
    (root / "debian").mkdir(parents=True)
    (root / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["-d", "--vendor", "Debian", "--no-auto-nmu", "Entry"], root)
    content = (root / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith("krusader (1.0-0-1) UNRELEASED")


def test_fromdirname_rejects_hyphen_for_native_package(tmp_path):
    root = tmp_path / "krusader-1.0-1"
    (root / "debian").mkdir(parents=True)
    (root / "debian" / "changelog").write_text(
        "krusader (1.0) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    with pytest.raises(subprocess.CalledProcessError) as excinfo:
        run_dch(["-d", "--vendor", "Debian", "--no-auto-nmu", "Entry"], root)
    assert "directory name must be" in excinfo.value.stderr


def test_fromdirname_prepends_current_epoch(tmp_path):
    root = tmp_path / "krusader-2.0"
    (root / "debian").mkdir(parents=True)
    (root / "debian" / "changelog").write_text(
        "krusader (1:1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["-d", "--vendor", "Debian", "--no-auto-nmu", "Entry"], root)
    content = (root / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith("krusader (1:2.0-1) UNRELEASED")


def test_release_heuristic_log(tmp_path):
    workdir = tmp_path / "krusader"
    (workdir / "debian").mkdir(parents=True)
    (workdir / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        ["--release-heuristic", "log", "--vendor", "Debian", "--no-auto-nmu", "Log entry"],
        workdir,
    )
    content = (workdir / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1) unstable" in content
    assert "* Log entry" in content

    (tmp_path / "krusader_1.0-1_amd64.upload").write_text(
        "Successfully uploaded krusader_1.0-1_amd64.changes \n",
        encoding="utf-8",
    )
    run_dch(
        ["--release-heuristic", "log", "--vendor", "Debian", "--no-auto-nmu", "After upload"],
        workdir,
    )
    content = (workdir / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith("krusader (1.0-2) unstable")


def test_cli_forwards_every_upload_flag(tmp_path, monkeypatch):
    (tmp_path / "debian").mkdir()
    changelog = tmp_path / "debian" / "changelog"
    original = (
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEBFULLNAME", "Test User")
    monkeypatch.setenv("DEBEMAIL", "test@example.com")

    captured = {}

    class FakeIncrementer:
        def __init__(self, current_version, vendor, distribution,
                     current_distribution=None):
            self.guessed_distribution = None

        def increment(self, **flags):
            captured.clear()
            captured.update(flags)
            return DebianVersion("1.0-2")

    monkeypatch.setattr(cli_module, "VersionIncrementer", FakeIncrementer)

    cases = [
        (["-n"], "nmu"),
        (["--bin-nmu"], "bin_nmu"),
        (["-q"], "qa"),
        (["-R"], "rebuild"),
        (["-s"], "security"),
        (["--lts"], "lts"),
        (["--team"], "team"),
        (["--bpo"], "bpo"),
        (["--sloppy"], "sloppy"),
        (["--stable"], "stable"),
        (["-i", "-U"], "upstream"),
    ]

    for argv, expected_flag in cases:
        changelog.write_text(original, encoding="utf-8")
        monkeypatch.setattr(
            sys, "argv", ["dch-python"] + argv + ["--no-auto-nmu", "Entry"]
        )

        assert cli_module.main() == 0

        enabled_flags = {name for name, value in captured.items() if value}
        assert enabled_flags == {expected_flag}


@pytest.mark.parametrize(
    "flag,expected",
    [
        ("--bpo", "krusader (1.0-1~bpo13+1) trixie-backports; urgency=medium"),
        (
            "--sloppy",
            "krusader (1.0-1~bpo12+1) bookworm-backports-sloppy; "
            "urgency=medium",
        ),
        ("--stable", "krusader (1.0-1+deb13u1) trixie; urgency=medium"),
        ("--lts", "krusader (1.0-1+deb11u1) bullseye-security; urgency=high"),
    ],
)
def test_upload_type_sets_version_and_distribution(tmp_path, flag, expected):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch([flag, "--vendor", "Debian", "--no-auto-nmu", "Entry"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert expected in content


@pytest.mark.parametrize("flag", ["-s", "--lts"])
def test_security_upload_forces_high_urgency(tmp_path, flag):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [flag, "-u", "low", "--vendor", "Debian", "--no-auto-nmu", "Entry"],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "urgency=high" in content
    assert "urgency=low" not in content


def test_ubuntu_nmu_uses_debian_version_rules(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        ["-n", "--vendor", "Ubuntu", "--no-auto-nmu", "Entry"],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1.1) UNRELEASED" in content


@pytest.mark.parametrize(
    "flag,vendor,expected_lines",
    [
        ("-n", "Debian", ["  * Non-maintainer upload."]),
        ("-q", "Debian", ["  * QA upload."]),
        (
            "-s",
            "Debian",
            ["  * Non-maintainer upload by the Security Team."],
        ),
        (
            "-s",
            "Ubuntu",
            ["  * SECURITY UPDATE:", "  * References"],
        ),
        (
            "--lts",
            "Debian",
            ["  * Non-maintainer upload by the LTS Security Team."],
        ),
        ("--team", "Debian", ["  * Team upload."]),
        (
            "--bpo",
            "Debian",
            ["  * Rebuild for trixie-backports."],
        ),
        (
            "--sloppy",
            "Debian",
            ["  * Rebuild for bookworm-backports-sloppy."],
        ),
    ],
)
def test_upload_boilerplate(tmp_path, flag, vendor, expected_lines):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [flag, "--vendor", vendor, "--no-auto-nmu", "Entry"],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    first_changes = content.split("\n\n", 1)[1].splitlines()
    assert first_changes[:len(expected_lines)] == expected_lines


def test_bin_nmu_boilerplate_and_header(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        ["--bin-nmu", "--vendor", "Debian", "--no-auto-nmu", "Entry"],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    arch = subprocess.run(
        ["dpkg-architecture", "-qDEB_BUILD_ARCH"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert content.startswith(
        "krusader (1.0-1+b1) UNRELEASED; urgency=medium, "
        "binary-only=yes\n\n"
    )
    assert (
        f"  * Binary-only non-maintainer upload for {arch}; "
        "no source changes.\n"
        "  * Entry\n"
    ) in content


def test_ubuntu_release_uses_resolute(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) UNRELEASED; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["--release", "--vendor", "Ubuntu", "--no-auto-nmu"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1) resolute; urgency=medium" in content


def test_ubuntu_release_prefers_dist_indicator(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) UNRELEASED; urgency=medium\n\n"
        "  * Rebuild for jammy.\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(["--release", "--vendor", "Ubuntu", "--no-auto-nmu"], tmp_path)
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1) jammy; urgency=medium" in content


def test_ubuntu_log_heuristic_uses_resolute(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [
            "-i", "--release-heuristic", "log", "--vendor", "Ubuntu",
            "--no-auto-nmu", "Entry",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1ubuntu1) resolute; urgency=medium" in content


def test_debian_invalid_distribution_warns_even_with_force(tmp_path):
    (tmp_path / "debian").mkdir()
    result = run_dch(
        [
            "--create", "--package", "krusader", "-v", "1.0-1",
            "-D", "bananas", "--vendor", "Debian", "--force-distribution",
        ],
        tmp_path,
    )
    assert "Recognised distributions are:" in result.stderr
    assert "{testing,stable,oldstable,oldoldstable}}-security" in result.stderr
    assert "Using your request anyway." in result.stderr


def test_ubuntu_invalid_distribution_warns_even_with_force(tmp_path):
    (tmp_path / "debian").mkdir()
    result = run_dch(
        [
            "--create", "--package", "krusader", "-v", "1.0-1",
            "-D", "bananas", "--vendor", "Ubuntu", "--force-distribution",
        ],
        tmp_path,
    )
    assert "Recognised distributions are:" in result.stderr
    assert "}{,-updates,-security,-proposed,-backports}" in result.stderr
    assert "Using your request anyway." in result.stderr


def test_news_create_still_validates_distribution(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    result = run_dch(
        [
            "--news", "--create", "-D", "bananas", "--vendor", "Debian",
            "News text",
        ],
        tmp_path,
    )
    assert "Recognised distributions are:" in result.stderr


def test_ubuntu_invalid_distribution_warns(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    result = run_dch(
        ["-i", "-D", "bananas", "--vendor", "Ubuntu", "--no-auto-nmu", "Entry"],
        tmp_path,
    )
    assert "Recognised distributions are" in result.stderr
    assert "Using your request anyway" in result.stderr


def test_ubuntu_distribution_suffix_is_valid(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    result = run_dch(
        [
            "-i", "-D", "jammy-updates", "--vendor", "Ubuntu",
            "--no-auto-nmu", "Entry",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "Recognised distributions" not in result.stderr
    assert "krusader (1.0-1ubuntu1) jammy-updates" in content


def test_distribution_infers_debian_vendor(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        ["-i", "-D", "bookworm", "--no-auto-nmu", "Entry"],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-2) bookworm; urgency=medium" in content


def test_distribution_infers_ubuntu_vendor(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        ["-i", "-D", "jammy", "--no-auto-nmu", "Entry"],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "krusader (1.0-1ubuntu1) jammy; urgency=medium" in content


@pytest.mark.parametrize(
    "flag,expected",
    [
        ("-i", "krusader (1.0-1tanglu1) UNRELEASED"),
        ("-R", "krusader (1.0-1b1) UNRELEASED"),
    ],
)
def test_tanglu_version_rules(tmp_path, flag, expected):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [flag, "--vendor", "Tanglu", "--no-auto-nmu", "Entry"],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert expected in content


def test_ubumail_supplies_name_and_email(monkeypatch):
    for variable in ("DEBFULLNAME", "DEBEMAIL", "EMAIL"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("UBUMAIL", "Ubuntu Person <ubu@example.com>")
    assert cli_module.get_maintainer("Ubuntu") == (
        "Ubuntu Person", "ubu@example.com"
    )


def test_ubumail_name_used_for_non_ubuntu(monkeypatch):
    monkeypatch.delenv("DEBFULLNAME", raising=False)
    monkeypatch.delenv("EMAIL", raising=False)
    monkeypatch.setenv("DEBEMAIL", "deb@example.com")
    monkeypatch.setenv("UBUMAIL", "Ubuntu Person <ubu@example.com>")
    assert cli_module.get_maintainer("Debian") == (
        "Ubuntu Person", "deb@example.com"
    )


def test_get_maintainer_parses_debemail():
    assert cli_module.get_maintainer(
        "Debian", env={"DEBEMAIL": "Jane Doe <jane@example.com>"}
    ) == ("Jane Doe", "jane@example.com")


def test_get_maintainer_explicit_name_wins():
    assert cli_module.get_maintainer(
        "Debian",
        env={
            "DEBFULLNAME": "Explicit Name",
            "DEBEMAIL": "Other Name <other@example.com>",
        },
    ) == ("Explicit Name", "other@example.com")


def test_get_maintainer_plain_debemail_uses_name_variable():
    assert cli_module.get_maintainer(
        "Debian",
        env={"DEBEMAIL": "deb@example.com", "NAME": "Full Name"},
    ) == ("Full Name", "deb@example.com")


def test_get_maintainer_requires_space_before_address():
    assert cli_module.get_maintainer(
        "Debian",
        env={
            "DEBFULLNAME": "Explicit Name",
            "DEBEMAIL": "Jane<jane@example.com>",
        },
    ) == ("Explicit Name", "Jane<jane@example.com>")


def test_get_maintainer_preserves_captured_name_whitespace():
    assert cli_module.get_maintainer(
        "Debian", env={"DEBEMAIL": "  Jane   <jane@example.com>"}
    ) == ("  Jane  ", "jane@example.com")


def test_get_maintainer_parses_email_fallback():
    assert cli_module.get_maintainer(
        "Debian", env={"EMAIL": "Mail User <mail@example.com>"}
    ) == ("Mail User", "mail@example.com")


def test_get_maintainer_ubumail_name_wins_over_name_variable():
    assert cli_module.get_maintainer(
        "Debian",
        env={
            "NAME": "Plain Name",
            "EMAIL": "mail@example.com",
            "UBUMAIL": "Ubuntu Person <ubu@example.com>",
        },
    ) == ("Ubuntu Person", "mail@example.com")


def test_invalid_utf8_environment_variable_is_replaced(monkeypatch, caplog):
    monkeypatch.setenv("DEBFULLNAME", "Bad\udcff")
    monkeypatch.setenv("DEBEMAIL", "good@example.com")
    env = cli_module.read_identity_environment()
    assert env["DEBFULLNAME"] == "Bad\ufffd"
    assert env["DEBEMAIL"] == "good@example.com"
    assert "not UTF-8 encoded" not in caplog.text


def test_false_environment_variable_is_ignored(monkeypatch, caplog):
    monkeypatch.setenv("DEBFULLNAME", "0")
    env = cli_module.read_identity_environment()
    assert "DEBFULLNAME" not in env
    assert (
        "environment variable DEBFULLNAME not UTF-8 encoded; ignoring"
        in caplog.text
    )


def test_empty_identity_environment_variable_is_unset(monkeypatch):
    monkeypatch.setenv("DEBFULLNAME", "")
    assert "DEBFULLNAME" not in cli_module.read_identity_environment()


def test_missing_email_uses_mailname(monkeypatch, caplog):
    monkeypatch.setattr(cli_module, "read_mailname", lambda: "example.org")
    monkeypatch.setattr(
        cli_module, "get_passwd_info", lambda: ("alice", "Alice")
    )
    name, email = cli_module.get_maintainer("Debian", env={"NAME": "Alice"})
    assert (name, email) == ("Alice", "alice@example.org")
    assert "neither DEBEMAIL nor EMAIL environment variable is set" in caplog.text
    assert "building email address from username and mailname" in caplog.text


def test_missing_email_uses_fqdn(monkeypatch, caplog):
    monkeypatch.setattr(cli_module, "read_mailname", lambda: None)
    monkeypatch.setattr(
        cli_module, "fqdn_hostname", lambda: "host.example.org"
    )
    monkeypatch.setattr(
        cli_module, "get_passwd_info", lambda: ("alice", "Alice")
    )
    name, email = cli_module.get_maintainer("Debian", env={"NAME": "Alice"})
    assert (name, email) == ("Alice", "alice@host.example.org")
    assert "building email address from username and FQDN" in caplog.text


def test_missing_email_keeps_default(monkeypatch):
    monkeypatch.setattr(cli_module, "read_mailname", lambda: None)
    monkeypatch.setattr(cli_module, "fqdn_hostname", lambda: None)
    monkeypatch.setattr(cli_module, "get_passwd_info", lambda: (None, None))
    assert cli_module.get_maintainer(
        "Debian", env={}, default_email="old@example.com"
    ) == ("MAINTAINER", "old@example.com")


def test_invalid_passwd_full_name_is_replaced(monkeypatch):
    monkeypatch.setattr(
        cli_module, "get_passwd_info", lambda: ("alice", "Bad\udcff")
    )
    assert cli_module.get_maintainer(
        "Debian", env={"EMAIL": "mail@example.com"}
    ) == ("Bad\ufffd", "mail@example.com")


def test_false_passwd_full_name_is_ignored(monkeypatch, caplog):
    monkeypatch.setattr(
        cli_module, "get_passwd_info", lambda: ("alice", "0")
    )
    name, email = cli_module.get_maintainer(
        "Debian",
        env={"EMAIL": "mail@example.com"},
        default_name="Old Name",
    )
    assert (name, email) == ("Old Name", "mail@example.com")
    assert "passwd full name field" in caplog.text


def test_passwd_full_name_used_when_environment_has_no_name(monkeypatch):
    monkeypatch.setattr(
        cli_module, "get_passwd_info", lambda: ("alice", "Alice Smith, extra")
    )
    assert cli_module.get_maintainer(
        "Debian", env={"EMAIL": "mail@example.com"}
    ) == ("Alice Smith", "mail@example.com")


NEWS_DATE = "Sat, 28 Nov 2026 12:00:00 +0000"
NEWS_CHANGELOG = (
    "krusader (1.0-1) unstable; urgency=medium\n\n"
    "  * Old\n\n"
    " -- Changelog User <cl@example.com>  Sat, 21 Nov 2026 12:00:00 +0000\n"
)
NEWS_ENTRY = (
    "krusader (1.0-1) experimental; urgency=low\n\n"
    "  * Existing news paragraph.\n"
    "\n"
    "  Second paragraph.\n\n"
    " -- News User <news@example.com>  Sat, 21 Nov 2026 12:00:00 +0000\n"
)


def test_news_create_uses_changelog_metadata(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    run_dch(
        [
            "--news", "--create", "--vendor", "Debian",
            "--date", NEWS_DATE, "A free-form NEWS item",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content == (
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  A free-form NEWS item\n\n"
        " -- Test User <test@example.com>  " + NEWS_DATE + "\n"
    )
    assert "  *" not in content


def test_news_create_ignores_version_and_distribution(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    run_dch(
        [
            "--news", "--create", "-v", "3.0-1", "-D", "experimental",
            "--vendor", "Debian", "--date", NEWS_DATE, "Text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content.startswith(
        "krusader (1.0-1) unstable; urgency=medium\n"
    )


def test_news_append_uses_changelog_urgency_and_keeps_distribution(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG.replace("urgency=medium", "urgency=high"),
        encoding="utf-8",
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    run_dch(
        [
            "--news", "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "Appended paragraph",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content.startswith(
        "krusader (1.0-1) experimental; urgency=high\n"
    )
    assert (
        "  Second paragraph.\n\n"
        "  Appended paragraph\n\n"
        " -- News User <news@example.com>  "
    ) in content
    assert "  * Appended paragraph" not in content


def test_news_auto_appends_when_versions_match(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    run_dch(
        [
            "--news=debian/NEWS", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "Auto appended",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content.startswith(
        "krusader (1.0-1) experimental; urgency=medium\n"
    )
    assert "  Auto appended" in content


def test_news_auto_increments_when_versions_differ(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG.replace("krusader (1.0-1)", "krusader (2.0-1)"),
        encoding="utf-8",
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    run_dch(
        [
            "--news=debian/NEWS", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "New stanza",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content.startswith(
        "krusader (2.0-1) UNRELEASED; urgency=medium\n\n"
        "  New stanza\n\n"
    )
    assert "krusader (1.0-1) experimental; urgency=low" in content


def test_news_increment_does_not_bump_version(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG.replace("krusader (1.0-1)", "krusader (2.0-1)"),
        encoding="utf-8",
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    run_dch(
        [
            "--news", "-i", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "Increment stanza",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content.startswith("krusader (2.0-1) UNRELEASED; urgency=medium\n")
    assert "krusader (2.0-2)" not in content


def test_news_lower_version_requires_force(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG.replace("krusader (1.0-1)", "krusader (2.0-1)"),
        encoding="utf-8",
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(
            [
                "--news", "-v", "1.5-1", "--vendor", "Debian",
                "--no-auto-nmu", "--date", NEWS_DATE, "Lower",
            ],
            tmp_path,
        )
    run_dch(
        [
            "--news", "-b", "-v", "1.5-1", "--vendor", "Debian",
            "--no-auto-nmu", "--date", NEWS_DATE, "Lower",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content.startswith("krusader (1.5-1) UNRELEASED")


def test_news_release_resolves_distribution(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG.replace("krusader (1.0-1)", "krusader (2.0-1)"),
        encoding="utf-8",
    )
    (tmp_path / "debian" / "NEWS").write_text(
        NEWS_ENTRY.replace("experimental", "UNRELEASED"), encoding="utf-8"
    )
    run_dch(
        [
            "--news", "-r", "--force-save-on-release", "--vendor", "Debian",
            "--no-auto-nmu", "--date", NEWS_DATE,
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content.startswith("krusader (2.0-1) unstable; urgency=medium\n")
    assert " -- Test User <test@example.com>  " + NEWS_DATE in content


def test_news_long_entry_is_wrapped(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    text = (
        "This is a very long news item that should wrap across multiple "
        "lines because it exceeds the width of the NEWS format used by dch "
        "when it writes entries into the file."
    )
    run_dch(
        [
            "--news", "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, text,
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert (
        "  This is a very long news item that should wrap across multiple lines\n"
        "  because it exceeds the width of the NEWS format used by dch when it\n"
        "  writes entries into the file.\n"
    ) in content
    for line in content.splitlines():
        if line.startswith("  ") and not line.startswith("  *"):
            assert len(line) <= 72


def test_news_custom_path(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "customNEWS").write_text(
        NEWS_ENTRY, encoding="utf-8"
    )
    run_dch(
        [
            "--news", "debian/customNEWS", "-a", "--vendor", "Debian",
            "--no-auto-nmu", "--date", NEWS_DATE, "Custom path text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "customNEWS").read_text(encoding="utf-8")
    assert "  Custom path text" in content
    assert "  * Existing news paragraph." in content


def test_news_release_preserves_following_stanzas(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG.replace("krusader (1.0-1)", "krusader (2.0-1)"),
        encoding="utf-8",
    )
    previous = (
        "krusader (1.0-1) stable; urgency=low\n\n"
        "  Older paragraph.\n\n"
        " -- Old User <old@example.com>  Sat, 21 Nov 2026 12:00:00 +0000\n"
    )
    (tmp_path / "debian" / "NEWS").write_text(
        NEWS_ENTRY.replace("krusader (1.0-1)", "krusader (2.0-1)").replace(
            "experimental", "UNRELEASED"
        ) + "\n" + previous,
        encoding="utf-8",
    )
    run_dch(
        [
            "--news", "-r", "--force-save-on-release", "--vendor", "Debian",
            "--no-auto-nmu", "--date", NEWS_DATE,
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content == (
        "krusader (2.0-1) stable; urgency=medium\n\n"
        "  * Existing news paragraph.\n\n"
        "  Second paragraph.\n\n"
        " -- News User <news@example.com>  Sat, 21 Nov 2026 12:00:00 +0000\n\n"
        + previous
    )


def test_news_append_without_blank_line_attaches_directly(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(
        NEWS_ENTRY.replace("  Second paragraph.\n\n", "  Second paragraph.\n"),
        encoding="utf-8",
    )
    run_dch(
        [
            "--news", "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "Attached text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert (
        "  Second paragraph.\n"
        "  Attached text\n\n"
        " -- News User <news@example.com>"
    ) in content


def test_news_create_requires_debian_changelog(tmp_path):
    (tmp_path / "debian").mkdir()
    with pytest.raises(subprocess.CalledProcessError):
        run_dch(
            ["--news", "--create", "--vendor", "Debian", "--date", NEWS_DATE,
             "Text"],
            tmp_path,
        )
    assert not (tmp_path / "debian" / "NEWS").exists()


def test_news_append_preserves_leading_spaces(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    run_dch(
        [
            "--news", "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "  indented text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert (
        "\n\n    indented text\n\n"
        " -- News User <news@example.com>"
    ) in content


# ---------------------------------------------------------------------------
# Step 9: NEWS action parity
# ---------------------------------------------------------------------------

NEWS_CHANGELOG_2 = NEWS_CHANGELOG.replace("krusader (1.0-1)", "krusader (2.0-1)")
NEWS_UNRELEASED = NEWS_ENTRY.replace("experimental", "UNRELEASED")


@pytest.mark.parametrize(
    "news_args",
    [
        ["--news"],
        ["--news="],
        ["--news", ""],
    ],
)
def test_news_optional_argument_defaults_to_debian_news(tmp_path, news_args):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    run_dch(
        news_args + [
            "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "Optional path text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert "  Optional path text" in content


def test_news_append_empty_argument_uses_placeholder_line(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    run_dch(
        [
            "--news", "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content == (
        "krusader (1.0-1) experimental; urgency=medium\n\n"
        "  * Existing news paragraph.\n\n"
        "  Second paragraph.\n\n"
        "  \n\n"
        " -- News User <news@example.com>  Sat, 21 Nov 2026 12:00:00 +0000\n"
    )


@pytest.mark.parametrize("text_args", [[" "], ["", ""]])
def test_news_append_whitespace_argument_adds_blank_paragraph(
    tmp_path, text_args
):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    run_dch(
        [
            "--news", "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE,
        ] + text_args,
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content == (
        "krusader (1.0-1) experimental; urgency=medium\n\n"
        "  * Existing news paragraph.\n\n"
        "  Second paragraph.\n\n"
        "\n\n"
        " -- News User <news@example.com>  Sat, 21 Nov 2026 12:00:00 +0000\n"
    )


def test_news_increment_merges_unreleased_stanza(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG_2, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_UNRELEASED, encoding="utf-8")
    run_dch(
        [
            "--news", "-i", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "Inc text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content == (
        "krusader (2.0-1) UNRELEASED; urgency=medium\n\n"
        "  * Existing news paragraph.\n\n"
        "  Second paragraph.\n\n"
        "  Inc text\n\n"
        " -- Test User <test@example.com>  " + NEWS_DATE + "\n"
    )


def test_news_newversion_merges_unreleased_stanza(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_UNRELEASED, encoding="utf-8")
    run_dch(
        [
            "--news", "-v", "3.0-1", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "Ver text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content == (
        "krusader (3.0-1) UNRELEASED; urgency=medium\n\n"
        "  * Existing news paragraph.\n\n"
        "  Second paragraph.\n\n"
        "  Ver text\n\n"
        " -- Test User <test@example.com>  " + NEWS_DATE + "\n"
    )


def test_news_edit_matching_versions_appends(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    run_dch(
        [
            "--news", "-e", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "Edit text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content == (
        "krusader (1.0-1) experimental; urgency=medium\n\n"
        "  * Existing news paragraph.\n\n"
        "  Second paragraph.\n\n"
        "  Edit text\n\n"
        " -- News User <news@example.com>  Sat, 21 Nov 2026 12:00:00 +0000\n"
    )


def test_news_edit_mismatched_versions_creates_stanza(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG_2, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    run_dch(
        [
            "--news", "-e", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "Edit text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content == (
        "krusader (2.0-1) experimental; urgency=medium\n\n"
        "  Edit text\n\n"
        " -- Test User <test@example.com>  " + NEWS_DATE + "\n\n"
        + NEWS_ENTRY
    )


@pytest.mark.parametrize(
    "flag,header",
    [
        ("-n", "krusader (2.0-1.1) UNRELEASED; urgency=medium"),
        ("--bpo", "krusader (2.0-1~bpo13+1) trixie-backports; urgency=medium"),
        ("--stable", "krusader (2.0-1+deb13u1) trixie; urgency=medium"),
        ("-s", "krusader (2.0-1.1) UNRELEASED; urgency=high"),
        ("--lts", "krusader (2.0-1+deb11u1) bullseye-security; urgency=high"),
    ],
)
def test_news_upload_version_rules(tmp_path, flag, header):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG_2, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    run_dch(
        [
            "--news", flag, "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "Upload text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content.startswith(header + "\n")


def test_news_create_uses_literal_changelog_for_metadata(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "custom").write_text(
        "otherpkg (2.0-1) experimental; urgency=high\n\n"
        "  * Other change.\n\n"
        " -- Other User <other@example.com>  "
        "Sat, 21 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [
            "--news", "--create", "-c", "debian/custom", "--vendor", "Debian",
            "--date", NEWS_DATE, "Entry",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content == (
        "krusader (2.0-1) unstable; urgency=high\n\n"
        "  Entry\n\n"
        " -- Test User <test@example.com>  " + NEWS_DATE + "\n"
    )


def test_changelog_increment_empty_argument_omits_bullet(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    run_dch(
        [
            "-i", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert content == (
        "krusader (1.0-2) UNRELEASED; urgency=medium\n\n\n"
        " -- Test User <test@example.com>  " + NEWS_DATE + "\n\n"
        + NEWS_CHANGELOG
    )


@pytest.mark.parametrize("text_args", [[" "], ["", ""]])
def test_changelog_increment_whitespace_argument_uses_bare_bullet(
    tmp_path, text_args
):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    run_dch(
        [
            "-i", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE,
        ] + text_args,
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert content.startswith(
        "krusader (1.0-2) UNRELEASED; urgency=medium\n\n  *\n\n"
    )


def test_changelog_append_empty_argument_skips_maintainer_block(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    run_dch(
        [
            "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert content == (
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  [ Changelog User ]\n"
        "  * Old\n\n"
        " -- Changelog User <cl@example.com>  "
        "Sat, 21 Nov 2026 12:00:00 +0000\n"
    )


def test_changelog_append_whitespace_argument_adds_bare_bullet(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    run_dch(
        [
            "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, " ",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert content == (
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  [ Changelog User ]\n"
        "  * Old\n\n"
        "  [ Test User ]\n"
        "  *\n\n"
        " -- Changelog User <cl@example.com>  "
        "Sat, 21 Nov 2026 12:00:00 +0000\n"
    )


def test_changelog_create_empty_argument_uses_placeholder(tmp_path):
    (tmp_path / "debian").mkdir()
    run_dch(
        [
            "--create", "--package", "krusader", "-v", "1.0-1",
            "--vendor", "Debian", "--date", NEWS_DATE, "",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert content == (
        "krusader (1.0-1) UNRELEASED; urgency=medium\n\n"
        "  * \n\n"
        " -- Test User <test@example.com>  " + NEWS_DATE + "\n"
    )


def run_dch_bytes(args, cwd):
    env = os.environ.copy()
    env["PYTHONPATH"] = PROJECT_ROOT
    env["DEBFULLNAME"] = "Test User"
    env["DEBEMAIL"] = "test@example.com"
    return subprocess.run(
        [sys.executable.encode(), b"-m", b"dch_python.cli"] + args,
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
    )


def test_invalid_utf8_argument_is_replaced_not_ignored(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    result = run_dch_bytes(
        [
            b"-i", b"--vendor", b"Debian", b"--no-auto-nmu",
            b"--date", NEWS_DATE.encode(), b"\xff",
        ],
        tmp_path,
    )
    raw = (tmp_path / "debian" / "changelog").read_bytes()
    assert b"\xef\xbf\xbd" in raw
    assert b"not UTF-8" not in result.stderr


def test_invalid_utf8_changelog_file_is_preserved_with_warning(tmp_path):
    (tmp_path / "debian").mkdir()
    original = (
        b"krusader (1.0-1) unstable; urgency=medium\n\n"
        b"  * Old \xff change.\n\n"
        b" -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    )
    (tmp_path / "debian" / "changelog").write_bytes(original)
    result = run_dch_bytes(
        [
            b"-a", b"--vendor", b"Debian", b"--no-auto-nmu",
            b"--date", NEWS_DATE.encode(), b"New text",
        ],
        tmp_path,
    )
    raw = (tmp_path / "debian" / "changelog").read_bytes()
    assert b"\xff" in raw
    assert b"\x00" not in raw
    assert b"does not map to Unicode" in result.stderr


def test_invalid_utf8_news_argument_is_replaced_not_ignored(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    result = run_dch_bytes(
        [
            b"--news", b"-a", b"--vendor", b"Debian", b"--no-auto-nmu",
            b"--date", NEWS_DATE.encode(), b"\xff",
        ],
        tmp_path,
    )
    raw = (tmp_path / "debian" / "NEWS").read_bytes()
    assert b"\xef\xbf\xbd" in raw
    assert b"not UTF-8" not in result.stderr


def test_news_rejects_closes(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "NEWS").write_text(NEWS_ENTRY, encoding="utf-8")
    with pytest.raises(subprocess.CalledProcessError) as excinfo:
        run_dch(
            [
                "--news", "--closes", "123456", "--vendor", "Debian",
                "--no-auto-nmu", "--date", NEWS_DATE, "Text",
            ],
            tmp_path,
        )
    assert "--closes should not be used with --news" in excinfo.value.stderr


def test_newsfile_alias_is_supported(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    (tmp_path / "debian" / "customNEWS").write_text(
        NEWS_ENTRY, encoding="utf-8"
    )
    run_dch(
        [
            "--newsfile", "debian/customNEWS", "-a", "--vendor", "Debian",
            "--no-auto-nmu", "--date", NEWS_DATE, "Alias text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "customNEWS").read_text(encoding="utf-8")
    assert "  Alias text" in content
    assert not (tmp_path / "debian" / "NEWS").exists()


def test_changelog_entry_preserves_leading_spaces(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    run_dch(
        [
            "-i", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "   text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "  *    text\n\n --" in content


def test_changelog_entry_wraps_with_continuation_indentation(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    run_dch(
        [
            "-i", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "word " * 20,
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    entry_lines = content.split("\n\n -- ")[0].splitlines()[2:]
    assert entry_lines[0].startswith("  * word word")
    assert all(line.startswith("    ") for line in entry_lines[1:])
    assert all(len(line) <= 72 for line in entry_lines)


def test_closes_entries_are_formatted_as_separate_bullets(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        NEWS_CHANGELOG, encoding="utf-8"
    )
    run_dch(
        [
            "-i", "--vendor", "Debian", "--no-auto-nmu",
            "--no-query", "--closes", "123456,234567",
            "--date", NEWS_DATE, "Fix things",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert (
        "  * Closes: #123456:\n"
        "  * Closes: #234567:\n"
        "  * Fix things\n"
    ) in content


def test_append_normalises_blank_lines_before_next_stanza(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
        "\n\n"
        "krusader (0.9-1) stable; urgency=low\n\n"
        "  * Older\n\n"
        " -- Older <older@example.com>  Fri, 27 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [
            "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "New text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert (
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
        "\n"
        "krusader (0.9-1) stable; urgency=low\n"
    ) in content
    assert "\n\n\nkrusader (0.9-1)" not in content


def test_append_drops_comments_between_stanzas(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
        "\n# keep me?\n\n"
        "krusader (0.9-1) stable; urgency=low\n\n"
        "  * Older\n\n"
        " -- Older <older@example.com>  Fri, 27 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [
            "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "New text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "# keep me?" not in content
    assert "krusader (0.9-1) stable" in content


def test_edit_preserves_comments_and_blank_lines_between_stanzas(tmp_path):
    (tmp_path / "debian").mkdir()
    original = (
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
        "\n# keep me\n\n\n"
        "krusader (0.9-1) stable; urgency=low\n\n"
        "  * Older\n\n"
        " -- Older <older@example.com>  Fri, 27 Nov 2026 12:00:00 +0000\n"
    )
    (tmp_path / "debian" / "changelog").write_text(original, encoding="utf-8")
    run_dch(
        ["-e", "--vendor", "Debian", "--no-auto-nmu", "--date", NEWS_DATE],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "# keep me\n\n\nkrusader (0.9-1)" in content


def test_release_normalises_blank_lines_before_next_stanza(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) UNRELEASED; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
        "\n\n# dropped\n\n"
        "krusader (0.9-1) stable; urgency=low\n\n"
        "  * Older\n\n"
        " -- Older <older@example.com>  Fri, 27 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [
            "-r", "--force-save-on-release", "--vendor", "Debian",
            "--no-auto-nmu", "--date", NEWS_DATE,
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert "# dropped" not in content
    assert (
        " -- Test User <test@example.com>  " + NEWS_DATE + "\n"
        "\n"
        "krusader (0.9-1) stable; urgency=low\n"
    ) in content


def test_append_creates_previous_and_current_maintainer_blocks(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old change.\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [
            "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "New text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert (
        "  [ Old Maint ]\n"
        "  * Old change.\n\n"
        "  [ Test User ]\n"
        "  * New text\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    ) in content


def test_multimaint_merge_inserts_into_current_block(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  [ Test User ]\n"
        "  * Current change.\n\n"
        "  [ Other Maint ]\n"
        "  * Other change.\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [
            "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "New text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert (
        "  [ Test User ]\n"
        "  * Current change.\n"
        "  * New text\n\n"
        "  [ Other Maint ]\n"
        "  * Other change.\n"
    ) in content


def test_no_multimaint_merge_adds_a_new_current_block(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  [ Test User ]\n"
        "  * Current change.\n\n"
        "  [ Other Maint ]\n"
        "  * Other change.\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [
            "-a", "--no-multimaint-merge", "--vendor", "Debian",
            "--no-auto-nmu", "--date", NEWS_DATE, "New text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert (
        "  [ Other Maint ]\n"
        "  * Other change.\n\n"
        "  [ Test User ]\n"
        "  * New text\n\n"
        " -- Old Maint"
    ) in content


def test_no_multimaint_still_merges_existing_current_block(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  [ Test User ]\n"
        "  * Current change.\n\n"
        "  [ Other Maint ]\n"
        "  * Other change.\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    run_dch(
        [
            "-a", "--no-multimaint", "--vendor", "Debian",
            "--no-auto-nmu", "--date", NEWS_DATE, "New text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert (
        "  [ Test User ]\n"
        "  * Current change.\n"
        "  * New text\n\n"
        "  [ Other Maint ]\n"
    ) in content


def test_append_preserves_crlf_body_lines(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_bytes(
        b"krusader (1.0-1) unstable; urgency=medium\r\n\r\n"
        b"  * Old change.\r\n\r\n"
        b" -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\r\n"
    )
    run_dch(
        [
            "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", NEWS_DATE, "New text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_bytes()
    assert content == (
        b"krusader (1.0-1) unstable; urgency=medium\r\n\r\n"
        b"  [ Old Maint ]\n"
        b"  * Old change.\r\n\r\n"
        b"  [ Test User ]\n"
        b"  * New text\n\n"
        b" -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    )


def test_tz_extension_sets_generated_date_offset(tmp_path):
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "changelog").write_text(
        BASE_CHANGELOG, encoding="utf-8"
    )
    run_dch(
        [
            "-a", "--no-mainttrailer", "--tz", "UTC", "--vendor", "Debian",
            "--no-auto-nmu", "New text",
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")
    assert re.search(
        r" -- Test User <test@example.com>  .* \+0000\n$", content
    )
