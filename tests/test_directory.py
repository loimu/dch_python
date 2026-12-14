import os
import subprocess
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAKE_EDITOR = os.path.join(os.path.dirname(__file__), "fake_editor.py")
DATE = "Tue, 01 Jan 2030 00:00:00 +0000"

CHANGELOG = """krusader (1.0-1) unstable; urgency=medium

  * Old

 -- Test User <test@example.com>  Tue, 01 Jan 2029 00:00:00 +0000
"""

NATIVE_CHANGELOG = """krusader (1.0) unstable; urgency=medium

  * Old

 -- Test User <test@example.com>  Tue, 01 Jan 2029 00:00:00 +0000
"""


def run_dch(args, cwd, editor_mode="touch", env_extra=None, check=True):
    env = os.environ.copy()
    env["PYTHONPATH"] = PROJECT_ROOT
    env["DEBFULLNAME"] = "Test User"
    env["DEBEMAIL"] = "test@example.com"
    env.pop("VISUAL", None)
    env["EDITOR"] = f"{sys.executable} {FAKE_EDITOR}"
    env["DCH_TEST_EDITOR"] = editor_mode
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-m", "dch_python.cli"] + args,
        cwd=cwd,
        env=env,
        check=check,
        capture_output=True,
        text=True,
    )


def make_project(root, changelog=CHANGELOG):
    (root / "debian").mkdir(parents=True)
    (root / "debian" / "changelog").write_text(changelog, encoding="utf-8")
    return root


def version_args(version, *extra):
    return [
        "-v", version, "--vendor", "Debian", "--no-auto-nmu",
        "--date", DATE, *extra, "Entry",
    ]


def read_version(path):
    return path.read_text(encoding="utf-8").splitlines()[0]


def test_upstream_change_renames_directory(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    (tmp_path / "krusader_1.1.orig.tar.gz").touch()

    result = run_dch(version_args("1.1-1"), root)

    renamed = tmp_path / "krusader-1.1"
    assert renamed.is_dir()
    assert not root.exists()
    assert "your current directory has been renamed to:\n../krusader-1.1" in result.stderr
    assert "no orig tarball found" not in result.stderr
    assert read_version(renamed / "debian" / "changelog").startswith(
        "krusader (1.1-1)"
    )
    assert not (renamed / "debian" / "changelog.dch").exists()
    assert not (renamed / "debian" / "changelog.dch~").exists()


def test_same_upstream_keeps_directory(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")

    result = run_dch(version_args("1.0-2"), root)

    assert root.is_dir()
    assert not (tmp_path / "krusader-1.1").exists()
    assert "renamed to" not in result.stderr
    assert read_version(root / "debian" / "changelog").startswith(
        "krusader (1.0-2)"
    )


@pytest.mark.parametrize("option", ["-p", "--preserve"])
def test_preserve_keeps_directory(tmp_path, option):
    root = make_project(tmp_path / "krusader-1.0")
    (tmp_path / "krusader_1.1.orig.tar.gz").touch()

    result = run_dch(version_args("1.1-1", option), root)

    assert root.is_dir()
    assert not (tmp_path / "krusader-1.1").exists()
    assert "renamed to" not in result.stderr
    assert "no orig tarball found" not in result.stderr
    assert read_version(root / "debian" / "changelog").startswith(
        "krusader (1.1-1)"
    )


def test_no_preserve_overrides_preserve(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    (tmp_path / "krusader_1.1.orig.tar.gz").touch()

    run_dch(version_args("1.1-1", "-p", "--no-preserve"), root)

    assert not root.exists()
    assert (tmp_path / "krusader-1.1" / "debian" / "changelog").is_file()


def test_preserve_from_devscripts_config(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    (tmp_path / "krusader_1.1.orig.tar.gz").touch()
    home = tmp_path / "home"
    home.mkdir()
    (home / ".devscripts").write_text(
        "DEBCHANGE_PRESERVE=yes\n", encoding="utf-8"
    )

    run_dch(version_args("1.1-1"), root, env_extra={"HOME": str(home)})

    assert root.is_dir()
    assert not (tmp_path / "krusader-1.1").exists()


def test_missing_orig_tarball_warns(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")

    result = run_dch(version_args("1.1-1"), root)

    assert (tmp_path / "krusader-1.1").is_dir()
    assert "no orig tarball found for the new version." in result.stderr


def test_native_version_skips_orig_tarball_check(tmp_path):
    root = make_project(tmp_path / "krusader-1.0", NATIVE_CHANGELOG)

    result = run_dch(version_args("1.1"), root)

    assert (tmp_path / "krusader-1.1").is_dir()
    assert "no orig tarball found" not in result.stderr


def test_native_to_non_native_checks_orig_tarball(tmp_path):
    root = make_project(tmp_path / "krusader-1.0", NATIVE_CHANGELOG)

    result = run_dch(version_args("1.1-1"), root)

    assert (tmp_path / "krusader-1.1").is_dir()
    assert "no orig tarball found for the new version." in result.stderr


@pytest.mark.parametrize(
    "filename,warns",
    [
        ("krusader_1.1.orig.tar.gz", False),
        ("krusader_1.1.orig.tar.xz", False),
        ("krusader_1.1.orig.tar.bz2", False),
        ("krusader_1.1.orig.tar.lzma", False),
        ("krusader_1.1.orig.tar.zst", True),
        ("krusader_1.1.orig.tar.gz.asc", True),
        ("krusader_1.10.orig.tar.gz", True),
        ("other_1.1.orig.tar.gz", True),
    ],
)
def test_orig_tarball_extension_matching(tmp_path, filename, warns):
    root = make_project(tmp_path / "krusader-1.0")
    (tmp_path / filename).touch()

    result = run_dch(version_args("1.1-1"), root)

    assert (tmp_path / "krusader-1.1").is_dir()
    assert ("no orig tarball found" in result.stderr) is warns


def test_orig_lookup_handles_glob_characters_in_parent_path(tmp_path):
    parent = tmp_path / "work[1]"
    root = make_project(parent / "krusader-1.0")
    (parent / "krusader_1.1.orig.tar.gz").touch()

    result = run_dch(version_args("1.1-1"), root)

    assert (parent / "krusader-1.1" / "debian" / "changelog").is_file()
    assert "no orig tarball found" not in result.stderr


def test_nonempty_destination_blocks_rename(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    destination = tmp_path / "krusader-1.1"
    destination.mkdir()
    (destination / "marker").write_text("keep", encoding="utf-8")

    result = run_dch(version_args("1.1-1"), root)

    assert root.is_dir()
    assert (destination / "marker").read_text(encoding="utf-8") == "keep"
    assert "Couldn't rename directory: Is a directory" in result.stderr
    assert read_version(root / "debian" / "changelog").startswith(
        "krusader (1.1-1)"
    )


def test_empty_destination_is_replaced(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    (tmp_path / "krusader-1.1").mkdir()

    result = run_dch(version_args("1.1-1"), root)

    destination = tmp_path / "krusader-1.1"
    assert not root.exists()
    assert (destination / "debian" / "changelog").is_file()
    assert "your current directory has been renamed to:\n../krusader-1.1" in result.stderr


def test_destination_file_blocks_rename(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    destination = tmp_path / "krusader-1.1"
    destination.write_text("not a directory", encoding="utf-8")

    result = run_dch(version_args("1.1-1"), root)

    assert root.is_dir()
    assert destination.read_text(encoding="utf-8") == "not a directory"
    assert "Couldn't rename directory: Is a directory" in result.stderr


def test_destination_symlink_to_directory_blocks_rename(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    real_directory = tmp_path / "real-directory"
    real_directory.mkdir()
    destination = tmp_path / "krusader-1.1"
    destination.symlink_to(real_directory, target_is_directory=True)

    result = run_dch(version_args("1.1-1"), root)

    assert root.is_dir()
    assert destination.is_symlink()
    assert real_directory.is_dir()
    assert "Couldn't rename directory: Is a directory" in result.stderr


def test_rename_from_nested_directory(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    nested = root / "src"
    nested.mkdir()

    run_dch(version_args("1.1-1"), nested)

    assert not root.exists()
    assert (tmp_path / "krusader-1.1" / "debian" / "changelog").is_file()


def test_symlinked_working_directory_renames_real_directory(tmp_path):
    real_root = make_project(tmp_path / "real" / "krusader-1.0")
    link = tmp_path / "work"
    link.symlink_to(real_root, target_is_directory=True)

    run_dch(version_args("1.1-1"), link)

    assert not real_root.exists()
    assert (tmp_path / "real" / "krusader-1.1" / "debian" / "changelog").is_file()
    # The symlink itself is untouched and now dangles.
    assert link.is_symlink()
    assert os.path.lexists(link)


def test_symlinked_parent_keeps_link_and_renames_real_child(tmp_path):
    real_parent = tmp_path / "real"
    real_root = make_project(real_parent / "krusader-1.0")
    link_parent = tmp_path / "link"
    link_parent.symlink_to(real_parent, target_is_directory=True)

    run_dch(version_args("1.1-1"), link_parent / "krusader-1.0")

    assert not real_root.exists()
    assert (real_parent / "krusader-1.1" / "debian" / "changelog").is_file()
    assert link_parent.is_symlink()
    assert (link_parent / "krusader-1.1" / "debian" / "changelog").is_file()


def test_epoch_is_ignored_in_directory_name(tmp_path):
    root = make_project(
        tmp_path / "krusader-1.0",
        CHANGELOG.replace("krusader (1.0-1)", "krusader (1:1.0-1)"),
    )
    (tmp_path / "krusader_1.1.orig.tar.gz").touch()

    run_dch(version_args("2:1.1-1"), root)

    renamed = tmp_path / "krusader-1.1"
    assert (renamed / "debian" / "changelog").is_file()
    assert read_version(renamed / "debian" / "changelog").startswith(
        "krusader (2:1.1-1)"
    )


def test_epoch_only_change_keeps_directory(tmp_path):
    root = make_project(
        tmp_path / "krusader-1.0",
        CHANGELOG.replace("krusader (1.0-1)", "krusader (1:1.0-1)"),
    )

    result = run_dch(version_args("2:1.0-1"), root)

    assert root.is_dir()
    assert not (tmp_path / "krusader-1.1").exists()
    assert "renamed to" not in result.stderr


def test_create_never_renames_directory(tmp_path):
    root = tmp_path / "krusader-1.0"
    (root / "debian").mkdir(parents=True)

    result = run_dch(
        [
            "--create", "--package", "krusader", "-v", "2.0-1",
            "--vendor", "Debian", "--date", DATE, "Initial",
        ],
        root,
    )

    assert root.is_dir()
    assert not (tmp_path / "krusader-2.0").exists()
    assert "renamed to" not in result.stderr
    assert read_version(root / "debian" / "changelog").startswith(
        "krusader (2.0-1)"
    )


def test_unmodified_editor_does_not_rename(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")

    result = run_dch(
        [
            "-v", "1.1-1", "--vendor", "Debian", "--no-auto-nmu",
            "--date", DATE,
        ],
        root,
        editor_mode="noop",
    )

    assert root.is_dir()
    assert not (tmp_path / "krusader-1.1").exists()
    assert "unmodified; exiting" in result.stderr
    assert read_version(root / "debian" / "changelog").startswith(
        "krusader (1.0-1)"
    )


def test_editor_changed_version_triggers_rename(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    (tmp_path / "krusader_2.0.orig.tar.gz").touch()

    result = run_dch(
        ["-a", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE],
        root,
        editor_mode="version",
        env_extra={"DCH_TEST_EDITOR_VERSION": "2.0-1"},
    )

    renamed = tmp_path / "krusader-2.0"
    assert (renamed / "debian" / "changelog").is_file()
    assert "your current directory has been renamed to:\n../krusader-2.0" in result.stderr
    assert "no orig tarball found" not in result.stderr


def test_destination_symlink_to_file_is_left_untouched(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    target = tmp_path / "target"
    target.write_text("keep", encoding="utf-8")
    destination = tmp_path / "krusader-1.1"
    destination.symlink_to(target)

    result = run_dch(version_args("1.1-1"), root)

    assert root.is_dir()
    assert destination.is_symlink()
    assert target.read_text(encoding="utf-8") == "keep"
    assert "Couldn't rename directory: Is a directory" in result.stderr


def test_edit_action_renames_after_editor_version_change(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    (tmp_path / "krusader_2.0.orig.tar.gz").touch()

    result = run_dch(
        ["-e", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE],
        root,
        editor_mode="version",
        env_extra={"DCH_TEST_EDITOR_VERSION": "2.0-1"},
    )

    assert (tmp_path / "krusader-2.0" / "debian" / "changelog").is_file()
    assert "your current directory has been renamed to:\n../krusader-2.0" in result.stderr


def test_release_action_renames_after_editor_version_change(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    (tmp_path / "krusader_2.0.orig.tar.gz").touch()

    result = run_dch(
        ["-r", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE],
        root,
        editor_mode="version",
        env_extra={"DCH_TEST_EDITOR_VERSION": "2.0-1"},
    )

    assert (tmp_path / "krusader-2.0" / "debian" / "changelog").is_file()
    assert "your current directory has been renamed to:\n../krusader-2.0" in result.stderr


def test_news_edit_does_not_use_news_version_for_rename(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    (root / "debian" / "NEWS").write_text(
        "krusader (1.0-1) UNRELEASED; urgency=medium\n\n"
        "  Existing news.\n\n"
        " -- Test User <test@example.com>  Tue, 01 Jan 2029 00:00:00 +0000\n",
        encoding="utf-8",
    )

    result = run_dch(
        ["--news", "-a", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE],
        root,
        editor_mode="version",
        env_extra={"DCH_TEST_EDITOR_VERSION": "2.0-1"},
    )

    assert root.is_dir()
    assert not (tmp_path / "krusader-2.0").exists()
    assert "renamed to" not in result.stderr
    assert read_version(root / "debian" / "NEWS").startswith("krusader (2.0-1)")
    assert read_version(root / "debian" / "changelog").startswith(
        "krusader (1.0-1)"
    )


def test_invalid_edited_version_is_fatal(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")

    result = run_dch(
        ["-a", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE],
        root,
        editor_mode="version",
        env_extra={"DCH_TEST_EDITOR_VERSION": "banana"},
        check=False,
    )

    assert result.returncode != 0
    assert "No version number in debian/changelog!" in result.stderr
    assert root.is_dir()
    assert not (tmp_path / "krusader-banana").exists()


def test_custom_changelog_without_debian_changelog_is_fatal(tmp_path):
    root = tmp_path / "krusader-1.0"
    custom = root / "sub" / "custom"
    custom.parent.mkdir(parents=True)
    custom.write_text(CHANGELOG, encoding="utf-8")

    result = run_dch(
        [
            "-c", "sub/custom", "-v", "1.1-1", "--vendor", "Debian",
            "--no-auto-nmu", "--date", DATE, "Entry",
        ],
        root,
        check=False,
    )

    assert result.returncode != 0
    assert "cannot open file debian/changelog" in result.stderr
    assert root.is_dir()
    # Copy-back happened before the final version lookup failed.
    assert read_version(custom).startswith("krusader (1.1-1)")


def test_custom_changelog_final_version_comes_from_debian_changelog(tmp_path):
    root = make_project(tmp_path / "krusader-1.0")
    custom = root / "sub" / "custom"
    custom.parent.mkdir()
    custom.write_text(CHANGELOG, encoding="utf-8")

    result = run_dch(
        [
            "-c", "sub/custom", "-v", "1.1-1", "--vendor", "Debian",
            "--no-auto-nmu", "--date", DATE, "Entry",
        ],
        root,
    )

    assert root.is_dir()
    assert not (tmp_path / "krusader-1.1").exists()
    assert "renamed to" not in result.stderr
    assert read_version(custom).startswith("krusader (1.1-1)")
    assert read_version(root / "debian" / "changelog").startswith(
        "krusader (1.0-1)"
    )
