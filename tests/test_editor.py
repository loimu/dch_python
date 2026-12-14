import os
import subprocess
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAKE_EDITOR = os.path.join(os.path.dirname(__file__), "fake_editor.py")
DATE = "Tue, 01 Jan 2030 00:00:00 +0000"

CHANGELOG = """demo (1.0-1) UNRELEASED; urgency=medium

  * Initial release

 -- Test User <test@example.com>  Tue, 01 Jan 2029 00:00:00 +0000
"""

NEWS = """demo (1.0-1) UNRELEASED; urgency=medium

  Existing news.

 -- Test User <test@example.com>  Tue, 01 Jan 2029 00:00:00 +0000
"""


def run_dch(args, cwd, editor_mode="touch", check=True, editor_log=None):
    env = os.environ.copy()
    env["PYTHONPATH"] = PROJECT_ROOT
    env["DEBFULLNAME"] = "Test User"
    env["DEBEMAIL"] = "test@example.com"
    env.pop("VISUAL", None)
    env["EDITOR"] = f"{sys.executable} {FAKE_EDITOR}"
    env["DCH_TEST_EDITOR"] = editor_mode
    if editor_log:
        env["DCH_TEST_EDITOR_LOG"] = str(editor_log)
    return subprocess.run(
        [sys.executable, "-m", "dch_python.cli"] + args,
        cwd=cwd,
        env=env,
        check=check,
        capture_output=True,
        text=True,
    )


def make_project(tmp_path, changelog=CHANGELOG, news=None):
    (tmp_path / "debian").mkdir()
    if changelog is not None:
        (tmp_path / "debian" / "changelog").write_text(
            changelog, encoding="utf-8"
        )
    if news is not None:
        (tmp_path / "debian" / "NEWS").write_text(news, encoding="utf-8")
    return tmp_path


def read_changelog(tmp_path):
    return (tmp_path / "debian" / "changelog").read_text(encoding="utf-8")


def assert_temp_clean(tmp_path, name="changelog"):
    directory = tmp_path / "debian"
    assert not (directory / (name + ".dch")).exists()
    assert not (directory / (name + ".dch~")).exists()


def test_append_text_uses_temporary_file_and_cleans_it(tmp_path):
    make_project(tmp_path)
    (tmp_path / "debian" / "changelog.dch~").write_text(
        "stale emacs backup", encoding="utf-8"
    )
    run_dch(
        ["-a", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE, "Text"],
        tmp_path,
    )
    content = read_changelog(tmp_path)
    assert "* Text" in content
    assert_temp_clean(tmp_path)


def test_noop_editor_leaves_changelog_unmodified(tmp_path):
    make_project(tmp_path)
    result = run_dch(
        ["-a", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE],
        tmp_path,
        editor_mode="noop",
    )
    assert read_changelog(tmp_path) == CHANGELOG
    assert "unmodified; exiting" in result.stderr
    assert_temp_clean(tmp_path)


def test_release_requires_a_saved_edit_by_default(tmp_path):
    make_project(tmp_path)
    result = run_dch(
        ["-r", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE],
        tmp_path,
        editor_mode="noop",
    )
    assert "UNRELEASED" in read_changelog(tmp_path)
    assert "unmodified; exiting" in result.stderr
    assert_temp_clean(tmp_path)


def test_release_no_force_save_accepts_unmodified_edit(tmp_path):
    make_project(tmp_path)
    run_dch(
        [
            "-r", "--no-force-save-on-release", "--vendor", "Debian",
            "--no-auto-nmu", "--date", DATE,
        ],
        tmp_path,
        editor_mode="noop",
    )
    content = read_changelog(tmp_path)
    assert "demo (1.0-1) unstable; urgency=medium" in content
    assert "UNRELEASED" not in content
    assert_temp_clean(tmp_path)


def test_release_empty_entry_skips_editor(tmp_path):
    make_project(tmp_path)
    run_dch(
        [
            "-r", "", "--vendor", "Debian", "--no-auto-nmu",
            "--date", DATE,
        ],
        tmp_path,
        editor_mode="fail",
    )
    content = read_changelog(tmp_path)
    assert "demo (1.0-1) unstable; urgency=medium" in content
    assert_temp_clean(tmp_path)


def test_editor_failure_preserves_changelog_and_cleans_temp(tmp_path):
    make_project(tmp_path)
    result = run_dch(
        ["-a", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE],
        tmp_path,
        editor_mode="fail",
        check=False,
    )
    assert result.returncode != 0
    assert "Error editing" in result.stderr
    assert read_changelog(tmp_path) == CHANGELOG
    assert_temp_clean(tmp_path)


def test_editor_changes_are_copied_back(tmp_path):
    make_project(tmp_path)
    run_dch(
        ["-a", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE],
        tmp_path,
        editor_mode="modify",
    )
    content = read_changelog(tmp_path)
    assert "* Editor addition." in content
    assert_temp_clean(tmp_path)


def test_create_with_known_fields_and_text_skips_editor(tmp_path):
    make_project(tmp_path, changelog=None)
    run_dch(
        [
            "--create", "--package", "demo", "-v", "2.0-1",
            "--vendor", "Debian", "--date", DATE, "Entry",
        ],
        tmp_path,
        editor_mode="fail",
    )
    content = read_changelog(tmp_path)
    assert content.startswith("demo (2.0-1) UNRELEASED; urgency=medium")
    assert "* Entry" in content
    assert_temp_clean(tmp_path)


def test_create_without_text_opens_editor(tmp_path):
    make_project(tmp_path, changelog=None)
    run_dch(
        [
            "--create", "--package", "demo", "-v", "2.0-1",
            "--vendor", "Debian", "--date", DATE,
        ],
        tmp_path,
    )
    content = read_changelog(tmp_path)
    assert content.startswith("demo (2.0-1) UNRELEASED; urgency=medium")
    assert "  * " in content
    assert_temp_clean(tmp_path)


def test_create_with_unknown_package_is_interactive(tmp_path):
    make_project(tmp_path, changelog=None)
    result = run_dch(
        [
            "--create", "-v", "2.0-1", "--vendor", "Debian",
            "--date", DATE, "Entry",
        ],
        tmp_path,
        editor_mode="fail",
        check=False,
    )
    assert result.returncode != 0
    assert "Error editing" in result.stderr
    assert not (tmp_path / "debian" / "changelog").exists()
    assert_temp_clean(tmp_path)


def test_create_empty_skips_editor_and_body(tmp_path):
    make_project(tmp_path, changelog=None)
    run_dch(
        [
            "--create", "--package", "demo", "-v", "2.0-1", "--empty",
            "--vendor", "Debian", "--date", DATE,
        ],
        tmp_path,
        editor_mode="fail",
    )
    assert read_changelog(tmp_path) == (
        "demo (2.0-1) UNRELEASED; urgency=medium\n\n\n"
        " -- Test User <test@example.com>  " + DATE + "\n"
    )
    assert_temp_clean(tmp_path)


def test_news_release_uses_shared_pipeline(tmp_path):
    make_project(tmp_path, news=NEWS)
    run_dch(
        [
            "--news", "-r", "--vendor", "Debian", "--no-auto-nmu",
            "--date", DATE,
        ],
        tmp_path,
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert "demo (1.0-1) unstable; urgency=medium" in content
    assert_temp_clean(tmp_path, "NEWS")


def test_news_release_unmodified_force_save_aborts(tmp_path):
    make_project(tmp_path, news=NEWS)
    result = run_dch(
        [
            "--news", "-r", "--force-save-on-release", "--vendor", "Debian",
            "--no-auto-nmu", "--date", DATE,
        ],
        tmp_path,
        editor_mode="noop",
    )
    content = (tmp_path / "debian" / "NEWS").read_text(encoding="utf-8")
    assert content == NEWS
    assert "unmodified; exiting" in result.stderr
    assert_temp_clean(tmp_path, "NEWS")


def test_create_empty_with_whitespace_keeps_bare_bullet(tmp_path):
    make_project(tmp_path, changelog=None)
    run_dch(
        [
            "--create", "--package", "demo", "-v", "2.0-1", "--empty",
            "--vendor", "Debian", "--date", DATE, " ",
        ],
        tmp_path,
        editor_mode="fail",
    )
    assert read_changelog(tmp_path) == (
        "demo (2.0-1) UNRELEASED; urgency=medium\n\n"
        "  *\n\n"
        " -- Test User <test@example.com>  " + DATE + "\n"
    )
    assert_temp_clean(tmp_path)


def test_create_noop_editor_still_writes_new_changelog(tmp_path):
    make_project(tmp_path, changelog=None)
    run_dch(
        [
            "--create", "--package", "demo", "-v", "2.0-1",
            "--vendor", "Debian", "--date", DATE,
        ],
        tmp_path,
        editor_mode="noop",
    )
    content = read_changelog(tmp_path)
    assert "Initial release. (Closes: #XXXXXX)" in content
    assert_temp_clean(tmp_path)


def test_edit_with_text_skips_editor_but_updates_footer(tmp_path):
    make_project(tmp_path)
    run_dch(
        [
            "-e", "--no-mainttrailer", "--vendor", "Debian", "--no-auto-nmu",
            "--date", DATE, "Ignored entry",
        ],
        tmp_path,
        editor_mode="fail",
    )
    content = read_changelog(tmp_path)
    assert content == (
        "demo (1.0-1) UNRELEASED; urgency=medium\n\n"
        "  * Initial release\n\n"
        " -- Test User <test@example.com>  " + DATE + "\n"
    )
    assert_temp_clean(tmp_path)


def test_edit_opens_temporary_file_at_line_zero(tmp_path):
    make_project(tmp_path)
    log = tmp_path / "editor.log"
    run_dch(
        [
            "-e", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE,
        ],
        tmp_path,
        editor_log=log,
    )
    arguments = log.read_text(encoding="utf-8").split()
    assert arguments[0] == "+0"
    assert arguments[1].endswith("debian/changelog.dch")
    assert_temp_clean(tmp_path)


def test_release_opens_temporary_file_at_line_one(tmp_path):
    make_project(tmp_path)
    log = tmp_path / "editor.log"
    run_dch(
        [
            "-r", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE,
        ],
        tmp_path,
        editor_log=log,
    )
    arguments = log.read_text(encoding="utf-8").split()
    assert arguments[0] == "+1"
    assert arguments[1].endswith("debian/changelog.dch")
    assert_temp_clean(tmp_path)


def test_append_opens_temporary_file_at_top_stanza_footer(tmp_path):
    make_project(tmp_path)
    log = tmp_path / "editor.log"
    run_dch(
        ["-a", "--vendor", "Debian", "--no-auto-nmu", "--date", DATE],
        tmp_path,
        editor_log=log,
    )
    arguments = log.read_text(encoding="utf-8").split()
    # The sample changelog's trailer is the fifth line (zero-based line 4).
    assert arguments[0] == "+4"
    assert arguments[1].endswith("debian/changelog.dch")
    assert_temp_clean(tmp_path)


def test_news_append_opens_one_line_past_the_footer(tmp_path):
    make_project(tmp_path, news=NEWS)
    log = tmp_path / "editor.log"
    run_dch(
        [
            "--news", "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", DATE,
        ],
        tmp_path,
        editor_log=log,
    )
    arguments = log.read_text(encoding="utf-8").split()
    # Perl increments $line after printing the fresh NEWS paragraph.
    assert arguments[0] == "+5"
    assert arguments[1].endswith("debian/NEWS.dch")
    assert_temp_clean(tmp_path, "NEWS")


def test_closes_always_opens_editor_even_with_entry_text(tmp_path):
    make_project(tmp_path)
    run_dch(
        [
            "-a", "--closes", "123456", "--no-query", "--vendor", "Debian",
            "--no-auto-nmu", "--date", DATE, "Entry",
        ],
        tmp_path,
        editor_mode="modify",
    )
    content = read_changelog(tmp_path)
    assert "Closes: #123456:" in content
    assert "* Editor addition." in content
    assert_temp_clean(tmp_path)


def test_closes_editor_failure_aborts_and_cleans_temp(tmp_path):
    make_project(tmp_path)
    result = run_dch(
        [
            "-a", "--closes", "123456", "--no-query", "--vendor", "Debian",
            "--no-auto-nmu", "--date", DATE, "Entry",
        ],
        tmp_path,
        editor_mode="fail",
        check=False,
    )
    assert result.returncode != 0
    assert "Error editing" in result.stderr
    assert read_changelog(tmp_path) == CHANGELOG
    assert_temp_clean(tmp_path)


def test_existing_temporary_file_is_not_deleted(tmp_path):
    make_project(tmp_path)
    stale = tmp_path / "debian" / "changelog.dch"
    stale.write_text("stale backup", encoding="utf-8")
    result = run_dch(
        [
            "-a", "--vendor", "Debian", "--no-auto-nmu",
            "--date", DATE, "Entry",
        ],
        tmp_path,
        check=False,
    )
    assert result.returncode != 0
    assert "already exists" in result.stderr
    assert read_changelog(tmp_path) == CHANGELOG
    assert stale.read_text(encoding="utf-8") == "stale backup"
