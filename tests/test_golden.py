"""Golden differential regression matrix against the original Perl dch."""

import pytest

from golden.cases import CASES, changelog
from golden.harness import (
    GoldenCase,
    describe_difference,
    perl_dch_available,
    run_case_pair,
)

pytestmark = pytest.mark.skipif(
    not perl_dch_available(),
    reason="Perl dch reference implementation is unavailable",
)


def _params():
    params = []
    for case in CASES:
        marks = ()
        if case.xfail:
            marks = (pytest.mark.xfail(reason=case.xfail, strict=True),)
        params.append(pytest.param(case, id=case.name, marks=marks))
    return params


@pytest.mark.parametrize("case", _params())
def test_golden_case(case, tmp_path):
    perl, python = run_case_pair(case, tmp_path)

    if case.expect_failure:
        assert perl.returncode != 0, "Perl unexpectedly succeeded"
        assert python.returncode != 0, "Python unexpectedly succeeded"
    if case.compare_exit:
        assert perl.returncode == python.returncode, describe_difference(
            perl, python
        )
    assert perl.files == python.files, describe_difference(perl, python)
    if case.compare_stderr:
        assert perl.stderr == python.stderr, describe_difference(perl, python)
    if case.compare_stdout:
        assert perl.stdout == python.stdout, describe_difference(perl, python)


@pytest.mark.xfail(
    reason="Perl die exits 255 while the Python fatal path exits 2",
    strict=True,
)
def test_fatal_exit_code_parity(tmp_path):
    case = GoldenCase(
        name="missing-changelog-exit-code",
        args=[
            "--no-conf",
            "-a",
            "--vendor",
            "Debian",
            "--no-auto-nmu",
            "--date",
            "Sat, 28 Nov 2026 12:00:00 +0000",
            "New text",
        ],
    )
    perl, python = run_case_pair(case, tmp_path)
    assert perl.returncode == python.returncode


@pytest.mark.xfail(
    reason="Perl double-writes NEWS when versions differ; the port does not "
    "reproduce the corruption",
    strict=True,
)
def test_known_news_mismatched_version_double_write(tmp_path):
    case = GoldenCase(
        name="news-mismatched-version",
        args=[
            "--no-conf",
            "--news",
            "-a",
            "--vendor",
            "Debian",
            "--no-auto-nmu",
            "--date",
            "Sat, 28 Nov 2026 12:00:00 +0000",
            "New news text",
        ],
        files={
            "debian/changelog": changelog(version="2.0-1"),
            "debian/NEWS": changelog(version="1.0-1"),
        },
    )
    perl, python = run_case_pair(case, tmp_path)
    assert perl.files == python.files


@pytest.mark.xfail(
    reason="Perl/Dpkg invent a synthetic trailer for a trailerless "
    "changelog; the port preserves the input",
    strict=True,
)
def test_known_trailerless_changelog_is_preserved(tmp_path):
    case = GoldenCase(
        name="trailerless-changelog",
        args=[
            "--no-conf",
            "-a",
            "--vendor",
            "Debian",
            "--no-auto-nmu",
            "--date",
            "Sat, 28 Nov 2026 12:00:00 +0000",
            "New text",
        ],
        files={
            "debian/changelog": (
                "demo (1.0-1) UNRELEASED; urgency=medium\n"
                "\n"
                "  * Old change.\n"
            )
        },
    )
    perl, python = run_case_pair(case, tmp_path)
    assert perl.files == python.files


@pytest.mark.xfail(
    reason="Perl's File::Copy::move fallback can clobber a colliding "
    "destination; the port leaves it untouched",
    strict=True,
)
def test_known_rename_collision_preserves_destination(tmp_path):
    case = GoldenCase(
        name="rename-collision",
        args=[
            "--no-conf",
            "-v",
            "2.0-1",
            "--vendor",
            "Debian",
            "--no-auto-nmu",
            "--date",
            "Sat, 28 Nov 2026 12:00:00 +0000",
            "New text",
        ],
        files={
            "debian/changelog": changelog(),
            "../demo-2.0": b"keep me\n",
        },
        workdir_name="demo-1.0",
    )
    perl, python = run_case_pair(case, tmp_path)
    assert perl.files == python.files


@pytest.mark.xfail(
    reason="Perl's direct trailer scanner mishandles a trailer without an "
    "email address; the port preserves it",
    strict=True,
)
def test_known_trailer_without_email_is_preserved(tmp_path):
    case = GoldenCase(
        name="trailer-without-email",
        args=[
            "--no-conf",
            "-a",
            "--vendor",
            "Debian",
            "--no-auto-nmu",
            "--date",
            "Sat, 28 Nov 2026 12:00:00 +0000",
            "New text",
        ],
        files={
            "debian/changelog": (
                "demo (1.0-1) UNRELEASED; urgency=medium\n"
                "\n"
                "  * Old change.\n"
                "\n"
                " -- Old Maint\n"
            )
        },
    )
    perl, python = run_case_pair(case, tmp_path)
    assert perl.files == python.files


@pytest.mark.xfail(
    reason="Perl's :utf8 layer can NUL-pad invalid changelog bytes; the port "
    "preserves them with surrogateescape",
    strict=True,
)
def test_known_invalid_utf8_changelog_content(tmp_path):
    raw_changelog = (
        b"demo (1.0-1) UNRELEASED; urgency=medium\n\n"
        b"  * Old \xff change.\n\n"
        b" -- Old Maint <old@example.com>  Sat, 21 Nov 2026 12:00:00 +0000\n"
    )
    case = GoldenCase(
        name="invalid-utf8-changelog",
        args=[
            "--no-conf",
            "-a",
            "--vendor",
            "Debian",
            "--no-auto-nmu",
            "--date",
            "Sat, 28 Nov 2026 12:00:00 +0000",
            "New text",
        ],
        files={"debian/changelog": raw_changelog},
    )
    perl, python = run_case_pair(case, tmp_path)
    assert perl.files == python.files
