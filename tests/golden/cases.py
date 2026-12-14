"""Golden differential scenarios shared by the regression matrix."""

from .harness import GoldenCase

DATE = "Sat, 28 Nov 2026 12:00:00 +0000"
OLD_DATE = "Sat, 21 Nov 2026 12:00:00 +0000"


def changelog(
    package="demo",
    version="1.0-1",
    distribution="unstable",
    urgency="medium",
    changes="  * Old change.\n",
    maintainer="Old Maint <old@example.com>",
    date=OLD_DATE,
):
    return (
        f"{package} ({version}) {distribution}; urgency={urgency}\n\n"
        f"{changes}"
        f"\n -- {maintainer}  {date}\n"
    )


def news(
    package="demo",
    version="1.0-1",
    distribution="UNRELEASED",
    urgency="medium",
    changes="  Existing news.\n",
    maintainer="Old Maint <old@example.com>",
    date=OLD_DATE,
):
    return (
        f"{package} ({version}) {distribution}; urgency={urgency}\n\n"
        f"{changes}"
        f"\n -- {maintainer}  {date}\n"
    )


def cli_args(*action, vendor="Debian", no_auto_nmu=True, date=DATE):
    """Build arguments with the common isolated defaults."""
    result = ["--no-conf", *action]
    if vendor is not None:
        result += ["--vendor", vendor]
    if no_auto_nmu:
        result.append("--no-auto-nmu")
    if date is not None:
        result += ["--date", date]
    return result


BASE = changelog()
BASE_UNRELEASED = changelog(distribution="UNRELEASED")
BASE_NATIVE = changelog(version="1.0")
BASE_EPOCH = changelog(version="1:2.0~beta1-1")
BASE_QA = changelog(version="1.0-1.1")
UBUNTU = changelog(version="1.0-1ubuntu1", distribution="jammy")
UBUNTU_UNRELEASED = changelog(
    version="1.0-1ubuntu1", distribution="UNRELEASED"
)
NEWS_BASE = news()
CONTROL = "Source: demo\nMaintainer: Other Maint <other@example.com>\n"


CASES = [
    # Target scenario from the port's acceptance criteria.
    GoldenCase(
        name="target-krusader-create",
        args=[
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
        ],
    ),
    # Creation and basic actions.
    GoldenCase(
        name="create-basic",
        args=cli_args(
            "--create", "--package", "demo", "-v", "1.0-1", "Initial release"
        ),
    ),
    GoldenCase(
        name="create-empty",
        args=cli_args(
            "--create", "--empty", "--package", "demo", "-v", "1.0-1"
        ),
    ),
    GoldenCase(
        name="create-native",
        args=cli_args("--create", "--package", "demo", "-v", "1.0", "Native"),
    ),
    GoldenCase(
        name="append-unreleased",
        args=cli_args("-a", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="append-released",
        args=cli_args("-a", "New text"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="append-empty-entry",
        args=cli_args("-a", "--empty"),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="append-multiline-entry",
        args=cli_args("-a", "First line\nSecond line"),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="append-high-urgency",
        args=cli_args("-a", "-u", "high", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="increment-unreleased",
        args=cli_args("-i", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="increment-released",
        args=cli_args("-i", "New text"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="increment-native",
        args=cli_args("-i", "New text"),
        files={"debian/changelog": BASE_NATIVE},
    ),
    GoldenCase(
        name="increment-epoch-suffix",
        args=cli_args("-i", "New text"),
        files={"debian/changelog": BASE_EPOCH},
    ),
    GoldenCase(
        name="explicit-version",
        args=cli_args("-v", "2.0-1", "New text"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="explicit-epoch",
        args=cli_args("-v", "3:2.0-1", "New text"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="lower-version-rejected",
        args=cli_args("-v", "0.9-1", "New text"),
        files={"debian/changelog": BASE},
        compare_exit=False,
        expect_failure=True,
    ),
    GoldenCase(
        name="lower-version-forced",
        args=cli_args("-v", "0.9-1", "-b", "New text"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="invalid-version",
        args=cli_args("-v", "not a version", "New text"),
        files={"debian/changelog": BASE},
        expect_failure=True,
    ),
    GoldenCase(
        name="invalid-date",
        args=cli_args(
            "--date", "not a date", "-a", "New text", date=None
        ),
        files={"debian/changelog": BASE},
        compare_exit=False,
        expect_failure=True,
    ),
    # Upload types under the Debian vendor.
    GoldenCase(
        name="nmu-released",
        args=cli_args("-n", "NMU text"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="nmu-unreleased",
        args=cli_args("-n", "NMU text"),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="bin-nmu",
        args=cli_args("--bin-nmu", "Binary NMU"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="qa-upload",
        args=cli_args("-q", "QA upload"),
        files={"debian/changelog": BASE_QA},
    ),
    GoldenCase(
        name="rebuild-debian",
        args=cli_args("-R", "Rebuild"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="security-upload",
        args=cli_args("-s", "Security update"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="lts-upload",
        args=cli_args("--lts", "LTS update"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="team-upload",
        args=cli_args("--team", "Team update"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="bpo-upload",
        args=cli_args("--bpo", "Backport"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="sloppy-upload",
        args=cli_args("--sloppy", "Sloppy backport"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="stable-upload",
        args=cli_args("--stable", "Stable update"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="local-upload",
        args=cli_args("-l", "test", "Local build"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="upstream-upload",
        args=cli_args("-U", "Upstream update"),
        files={"debian/changelog": BASE},
    ),
    # Ubuntu-specific versioning and distribution handling.
    GoldenCase(
        name="ubuntu-increment",
        args=cli_args("-i", "New text", vendor="Ubuntu"),
        files={"debian/changelog": UBUNTU},
    ),
    GoldenCase(
        name="ubuntu-append-unreleased",
        args=cli_args("-a", "New text", vendor="Ubuntu"),
        files={"debian/changelog": UBUNTU_UNRELEASED},
    ),
    GoldenCase(
        name="ubuntu-nmu",
        args=cli_args("-n", "NMU text", vendor="Ubuntu"),
        files={"debian/changelog": UBUNTU},
    ),
    GoldenCase(
        name="ubuntu-rebuild",
        args=cli_args("-R", "Rebuild", vendor="Ubuntu"),
        files={"debian/changelog": UBUNTU},
    ),
    GoldenCase(
        name="ubuntu-security",
        args=cli_args("-s", "Security update", vendor="Ubuntu"),
        files={"debian/changelog": UBUNTU},
    ),
    # Distribution validation warnings.
    GoldenCase(
        name="invalid-distribution",
        args=cli_args("-a", "-D", "nosuchdist", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="force-invalid-distribution",
        args=cli_args(
            "-a", "-D", "nosuchdist", "--force-distribution", "New text"
        ),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="ubuntu-invalid-distribution",
        args=cli_args("-a", "-D", "nosuchdist", "New text", vendor="Ubuntu"),
        files={"debian/changelog": UBUNTU_UNRELEASED},
    ),
    GoldenCase(
        name="debian-valid-backports",
        args=cli_args("-a", "-D", "trixie-backports", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="debian-invalid-backports",
        args=cli_args("-a", "-D", "bullseye-backports", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    # Editor-driven flows.
    GoldenCase(
        name="edit-modify",
        args=cli_args("-e"),
        files={"debian/changelog": BASE_UNRELEASED},
        editor_mode="modify",
    ),
    GoldenCase(
        name="edit-noop",
        args=cli_args("-e"),
        files={"debian/changelog": BASE_UNRELEASED},
        editor_mode="noop",
    ),
    GoldenCase(
        name="edit-failure",
        args=cli_args("-e"),
        files={"debian/changelog": BASE_UNRELEASED},
        editor_mode="fail",
        compare_exit=False,
        expect_failure=True,
    ),
    GoldenCase(
        name="release-modify",
        args=cli_args("-r"),
        files={"debian/changelog": BASE_UNRELEASED},
        editor_mode="modify",
    ),
    GoldenCase(
        name="release-noop-forced",
        args=cli_args("-r", "--force-save-on-release"),
        files={
            "debian/changelog": changelog(distribution="UNRELEASED")
        },
        editor_mode="noop",
    ),
    # NEWS flows.
    GoldenCase(
        name="news-append",
        args=cli_args("--news", "-a", "News text"),
        files={
            "debian/changelog": changelog(distribution="UNRELEASED"),
            "debian/NEWS": NEWS_BASE,
        },
    ),
    GoldenCase(
        name="news-release",
        args=cli_args("--news", "-r"),
        files={
            "debian/changelog": changelog(distribution="UNRELEASED"),
            "debian/NEWS": NEWS_BASE,
        },
    ),
    GoldenCase(
        name="news-edit-modify",
        args=cli_args("--news", "-e"),
        files={
            "debian/changelog": changelog(distribution="UNRELEASED"),
            "debian/NEWS": NEWS_BASE,
        },
        editor_mode="modify",
    ),
    # Directory naming and renaming.
    GoldenCase(
        name="fromdirname",
        args=cli_args("-d", "Directory update"),
        files={"debian/changelog": BASE},
        workdir_name="demo-2.0",
    ),
    GoldenCase(
        name="release-renames-directory",
        args=cli_args("-v", "2.0-1", "New text"),
        files={"debian/changelog": BASE},
        workdir_name="demo-1.0",
    ),
    GoldenCase(
        name="release-preserves-directory",
        args=cli_args("-v", "2.0-1", "-p", "New text"),
        files={"debian/changelog": BASE},
        workdir_name="demo-1.0",
    ),
    # Configuration files.
    GoldenCase(
        name="config-auto-nmu-no",
        args=["-a", "--vendor", "Debian", "--date", DATE, "New text"],
        files={
            "debian/changelog": BASE,
            "debian/control": CONTROL,
        },
        home_files={".devscripts": "DEBCHANGE_AUTO_NMU=no\n"},
        editor_mode=None,
    ),
    GoldenCase(
        name="config-multimaint-no",
        args=[
            "-a",
            "--vendor",
            "Debian",
            "--no-auto-nmu",
            "--date",
            DATE,
            "New text",
        ],
        files={"debian/changelog": BASE},
        home_files={".devscripts": "DEBCHANGE_MULTIMAINT=no\n"},
        editor_mode=None,
    ),
    GoldenCase(
        name="no-conf-must-be-first",
        args=["-a", "--no-conf", "New text"],
        files={"debian/changelog": BASE_UNRELEASED},
        editor_mode=None,
        compare_exit=False,
        expect_failure=True,
    ),
    # Bug-closing entries without contacting the BTS.
    GoldenCase(
        name="closes-no-query",
        args=cli_args(
            "--no-query", "--closes", "123456", "Fix the bug"
        ),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="closes-invalid-number",
        args=cli_args("--no-query", "--closes", "12", "Fix the bug"),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="closes-multiple",
        args=cli_args(
            "--no-query", "--closes", "123456,654321", "Fix the bugs"
        ),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    # Native package variants and version transitions.
    GoldenCase(
        name="native-nmu",
        args=cli_args("-n", "NMU text"),
        files={"debian/changelog": BASE_NATIVE},
    ),
    GoldenCase(
        name="native-bin-nmu",
        args=cli_args("--bin-nmu", "Binary NMU"),
        files={"debian/changelog": BASE_NATIVE},
    ),
    GoldenCase(
        name="native-security",
        args=cli_args("-s", "Security update"),
        files={"debian/changelog": BASE_NATIVE},
    ),
    GoldenCase(
        name="transition-to-native",
        args=cli_args("-v", "2.0", "Native entry"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="transition-to-non-native",
        args=cli_args("-v", "2.0-1", "Non-native entry"),
        files={"debian/changelog": BASE_NATIVE},
    ),
    GoldenCase(
        name="lower-version-allowed",
        args=cli_args(
            "-v", "0.9-1", "--allow-lower-version", r"^0\.", "Lower"
        ),
        files={"debian/changelog": BASE},
    ),
    # Maintainer identity resolution.
    GoldenCase(
        name="identity-debemail-name",
        args=cli_args("-a", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
        env={
            "DEBFULLNAME": None,
            "DEBEMAIL": "Jane Doe <jane@example.com>",
        },
    ),
    GoldenCase(
        name="identity-email-fallback",
        args=cli_args("-a", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
        env={
            "DEBFULLNAME": None,
            "DEBEMAIL": None,
            "EMAIL": "Mail User <mail@example.com>",
        },
    ),
    GoldenCase(
        name="identity-name-variable",
        args=cli_args("-a", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
        env={
            "DEBFULLNAME": None,
            "DEBEMAIL": "deb@example.com",
            "NAME": "Full Name",
        },
    ),
    GoldenCase(
        name="identity-debemail-whitespace",
        args=cli_args("-a", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
        env={
            "DEBFULLNAME": None,
            "DEBEMAIL": "  Jane   <jane@example.com>",
        },
    ),
    GoldenCase(
        name="identity-ubumail-ubuntu",
        args=cli_args("-a", "New text", vendor="Ubuntu"),
        files={"debian/changelog": UBUNTU_UNRELEASED},
        env={
            "DEBFULLNAME": None,
            "DEBEMAIL": None,
            "UBUMAIL": "Ubuntu Person <ubu@example.com>",
        },
    ),
    GoldenCase(
        name="identity-missing-email",
        args=cli_args("-a", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
        env={"DEBEMAIL": None, "EMAIL": None},
    ),
    # Vendor inference from origins/default and DEB_VENDOR.
    GoldenCase(
        name="vendor-inferred-ubuntu",
        args=[
            "--no-conf",
            "-a",
            "--no-auto-nmu",
            "--date",
            DATE,
            "New text",
        ],
        files={"debian/changelog": UBUNTU_UNRELEASED},
        env={"UBUMAIL": "Ubuntu Person <ubu@example.com>"},
        origins_vendor="Ubuntu",
        editor_mode=None,
    ),
    GoldenCase(
        name="deb-vendor-ubuntu",
        args=[
            "--no-conf",
            "-a",
            "--no-auto-nmu",
            "--date",
            DATE,
            "New text",
        ],
        files={"debian/changelog": UBUNTU_UNRELEASED},
        env={
            "DEB_VENDOR": "Ubuntu",
            "UBUMAIL": "Ubuntu Person <ubu@example.com>",
        },
        origins_vendor="Debian",
        editor_mode=None,
    ),
    # Additional editor-driven flows.
    GoldenCase(
        name="append-opens-editor",
        args=cli_args("-a"),
        files={"debian/changelog": BASE_UNRELEASED},
        editor_mode="modify",
    ),
    GoldenCase(
        name="release-noop-not-forced",
        args=cli_args("-r", "--no-force-save-on-release"),
        files={"debian/changelog": BASE_UNRELEASED},
        editor_mode="noop",
    ),
    # NEWS creation and no-op editing.
    GoldenCase(
        name="news-create",
        args=cli_args("--news", "--create", "-v", "2.0-1", "News text"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="news-create-empty",
        args=cli_args("--news", "--create", "--empty", "-v", "2.0-1"),
        files={"debian/changelog": BASE},
    ),
    GoldenCase(
        name="news-edit-noop",
        args=cli_args("--news", "-e"),
        files={
            "debian/changelog": changelog(distribution="UNRELEASED"),
            "debian/NEWS": NEWS_BASE,
        },
        editor_mode="noop",
    ),
    # Additional directory renaming cases.
    GoldenCase(
        name="fromdirname-same-upstream",
        args=cli_args("-d", "Directory update"),
        files={"debian/changelog": BASE},
        workdir_name="demo-1.0",
    ),
    GoldenCase(
        name="release-rename-native",
        args=cli_args("-v", "2.0", "New text"),
        files={"debian/changelog": BASE_NATIVE},
        workdir_name="demo-1.0",
    ),
    GoldenCase(
        name="release-rename-epoch",
        args=cli_args("-v", "3:2.1-1", "New text"),
        files={"debian/changelog": BASE_EPOCH},
        workdir_name="demo-2.0~beta1",
    ),
    # Additional configuration precedence behavior.
    GoldenCase(
        name="config-release-heuristic-log",
        args=[
            "--no-auto-nmu",
            "--vendor",
            "Debian",
            "--date",
            DATE,
            "New text",
        ],
        files={
            "debian/changelog": BASE,
            "../demo_1.0-1_amd64.upload": (
                "Successfully uploaded demo_1.0-1_amd64.changes ...\n"
            ),
        },
        home_files={".devscripts": "DEBCHANGE_RELEASE_HEURISTIC=log\n"},
        editor_mode=None,
    ),
    GoldenCase(
        name="config-release-heuristic-log-failure",
        args=[
            "--no-auto-nmu",
            "--vendor",
            "Debian",
            "--date",
            DATE,
            "New text",
        ],
        files={
            "debian/changelog": BASE,
            "../demo_1.0-1_amd64.upload": "not a successful upload\n",
        },
        home_files={".devscripts": "DEBCHANGE_RELEASE_HEURISTIC=log\n"},
        editor_mode=None,
    ),
    GoldenCase(
        name="config-force-save-on-release-no",
        args=[
            "-r",
            "--vendor",
            "Debian",
            "--no-auto-nmu",
            "--date",
            DATE,
        ],
        files={"debian/changelog": BASE_UNRELEASED},
        home_files={
            ".devscripts": "DEBCHANGE_FORCE_SAVE_ON_RELEASE=no\n"
        },
        editor_mode="noop",
    ),
    GoldenCase(
        name="config-vendor-ubuntu",
        args=[
            "-i",
            "--no-auto-nmu",
            "--date",
            DATE,
            "New text",
        ],
        files={"debian/changelog": UBUNTU_UNRELEASED},
        home_files={".devscripts": "DEBCHANGE_VENDOR=Ubuntu\n"},
        env={"UBUMAIL": "Ubuntu Person <ubu@example.com>"},
        editor_mode=None,
    ),
    GoldenCase(
        name="config-check-dirname-level",
        args=[
            "-a",
            "--vendor",
            "Debian",
            "--no-auto-nmu",
            "--date",
            DATE,
            "New text",
        ],
        files={"debian/changelog": BASE_UNRELEASED},
        home_files={".devscripts": "DEVSCRIPTS_CHECK_DIRNAME_LEVEL=2\n"},
        workdir_name="wrongname",
        editor_mode=None,
        compare_exit=False,
        expect_failure=True,
    ),
    # Command-line failures.
    GoldenCase(
        name="invalid-utf8-argument",
        args=cli_args("-a", "Bad\udcff"),
        files={"debian/changelog": BASE_UNRELEASED},
    ),
    GoldenCase(
        name="missing-changelog",
        args=cli_args("-a", "New text"),
        compare_exit=False,
        expect_failure=True,
    ),
    GoldenCase(
        name="conflicting-actions",
        args=cli_args("-a", "-i", "New text"),
        files={"debian/changelog": BASE_UNRELEASED},
        compare_exit=False,
        compare_stderr=False,
        expect_failure=True,
    ),
    GoldenCase(
        name="news-rejects-closes",
        args=cli_args(
            "--news", "--closes", "123456", "News text"
        ),
        files={
            "debian/changelog": changelog(distribution="UNRELEASED"),
            "debian/NEWS": NEWS_BASE,
        },
        compare_exit=False,
        expect_failure=True,
    ),
]

# Every upload type under the non-Debian vendors dch knows about.  The
# explicitly listed Ubuntu/Tanglu cases above cover increment, NMU, security
# and rebuild; this cross-product fills in the remaining flags.
TANGLU = changelog(version="1.0-1", distribution="UNRELEASED")

UPLOAD_FLAGS = [
    ("nmu", ["-n", "NMU text"]),
    ("bin-nmu", ["--bin-nmu", "Binary NMU"]),
    ("qa", ["-q", "QA upload"]),
    ("rebuild", ["-R", "Rebuild"]),
    ("security", ["-s", "Security update"]),
    ("lts", ["--lts", "LTS update"]),
    ("team", ["--team", "Team update"]),
    ("bpo", ["--bpo", "Backport"]),
    ("sloppy", ["--sloppy", "Sloppy backport"]),
    ("stable", ["--stable", "Stable update"]),
    ("local", ["-l", "test1", "Local build"]),
    ("upstream", ["-U", "Upstream update"]),
]

for _vendor, _fixture, _skip in (
    ("Ubuntu", UBUNTU, {"nmu", "rebuild", "security"}),
    ("Tanglu", TANGLU, {"nmu", "security"}),
):
    for _flag, _arguments in UPLOAD_FLAGS:
        if _flag in _skip:
            continue
        CASES.append(
            GoldenCase(
                name=f"{_vendor.lower()}-{_flag}",
                args=cli_args(*_arguments, vendor=_vendor),
                files={"debian/changelog": _fixture},
            )
        )
