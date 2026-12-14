import datetime
import os
import subprocess
import sys

from dch_python.config import read_config

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def write_config(path, text):
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_defaults_without_config_files(monkeypatch):
    monkeypatch.delenv("TZ", raising=False)
    config = read_config(files=[])
    assert config["preserve"] is False
    assert config["query"] is True
    assert config["check_dirname_level"] == 1
    assert config["check_dirname_regex"] == "PACKAGE(-.+)?"
    assert config["release_heuristic"] == "changelog"
    assert config["multimaint"] is True
    assert config["multimaint_merge"] is True
    assert config["auto_nmu"] is True
    assert config["force_save_on_release"] is True
    assert config["mainttrailer"] is None
    assert config["allow_lower_version"] == ""
    assert config["vendor"] == ""
    assert config["tz"] == ""


def test_reads_and_validates_values(tmp_path):
    config_path = write_config(
        tmp_path / "devscripts.conf",
        """
# shell syntax and later files must work like devscripts
export DEBCHANGE_PRESERVE=yes
DEBCHANGE_QUERY_BTS=no
DEVSCRIPTS_CHECK_DIRNAME_LEVEL=2
DEVSCRIPTS_CHECK_DIRNAME_REGEX='PKG(-.+)?'
DEBCHANGE_RELEASE_HEURISTIC=log
DEBCHANGE_MULTIMAINT=no
DEBCHANGE_MULTIMAINT_MERGE=no
DEBCHANGE_AUTO_NMU=no
DEBCHANGE_FORCE_SAVE_ON_RELEASE=no
DEBCHANGE_MAINTTRAILER=yes
DEBCHANGE_LOWER_VERSION_PATTERN='~pattern'
DEBCHANGE_VENDOR=Ubuntu
DEBCHANGE_TZ=America/New_York
""",
    )
    config = read_config(files=[config_path])
    assert config["preserve"] is True
    assert config["query"] is False
    assert config["check_dirname_level"] == 2
    assert config["check_dirname_regex"] == "PKG(-.+)?"
    assert config["release_heuristic"] == "log"
    assert config["multimaint"] is False
    assert config["multimaint_merge"] is False
    assert config["auto_nmu"] is False
    assert config["force_save_on_release"] is False
    assert config["mainttrailer"] is True
    assert config["allow_lower_version"] == "~pattern"
    assert config["vendor"] == "Ubuntu"
    assert config["tz"] == "America/New_York"


def test_user_config_overrides_system_config(tmp_path):
    system = write_config(
        tmp_path / "system.conf",
        "DEBCHANGE_PRESERVE=yes\nDEBCHANGE_AUTO_NMU=no\n",
    )
    user = write_config(
        tmp_path / "user",
        "DEBCHANGE_PRESERVE=no\nDEBCHANGE_VENDOR=Debian\n",
    )
    config = read_config(files=[system, user])
    assert config["preserve"] is False
    assert config["auto_nmu"] is False
    assert config["vendor"] == "Debian"


def test_invalid_values_fall_back(tmp_path):
    config_path = write_config(
        tmp_path / "devscripts.conf",
        """
DEBCHANGE_PRESERVE=maybe
DEBCHANGE_QUERY_BTS=maybe
DEVSCRIPTS_CHECK_DIRNAME_LEVEL=9
DEBCHANGE_RELEASE_HEURISTIC=neither
DEBCHANGE_MULTIMAINT=maybe
DEBCHANGE_MULTIMAINT_MERGE=maybe
DEBCHANGE_AUTO_NMU=maybe
DEBCHANGE_FORCE_SAVE_ON_RELEASE=maybe
""",
    )
    config = read_config(files=[config_path])
    assert config["preserve"] is False
    assert config["query"] is True
    assert config["check_dirname_level"] == 1
    assert config["release_heuristic"] == "changelog"
    assert config["multimaint"] is True
    assert config["multimaint_merge"] is True
    assert config["auto_nmu"] is True
    assert config["force_save_on_release"] is True


def test_mainttrailer_can_be_disabled(tmp_path):
    config_path = write_config(
        tmp_path / "devscripts.conf", "DEBCHANGE_MAINTTRAILER=no\n"
    )
    assert read_config(files=[config_path])["mainttrailer"] is False


def test_no_conf_ignores_files(tmp_path):
    config_path = write_config(
        tmp_path / "devscripts.conf", "DEBCHANGE_PRESERVE=yes\n"
    )
    config = read_config(files=[config_path], no_conf=True)
    assert config["preserve"] is False


def run_dch(args, cwd, home, env_extra=None, check=True):
    env = os.environ.copy()
    env["PYTHONPATH"] = PROJECT_ROOT
    env["HOME"] = str(home)
    env["DEBFULLNAME"] = "Test User"
    env["DEBEMAIL"] = "test@example.com"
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


def test_cli_reads_config_tz_and_no_conf_skips_it(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    local_offset = datetime.datetime.now().astimezone().strftime("%z")
    config_tz, config_offset = "Pacific/Kiritimati", "+1400"
    if local_offset == config_offset:
        config_tz, config_offset = "Etc/GMT+12", "-1200"
    write_config(home / ".devscripts", f"DEBCHANGE_TZ={config_tz}\n")

    project = tmp_path / "project"
    (project / "debian").mkdir(parents=True)
    run_dch(
        [
            "--create", "--package", "demo", "-v", "1.0-1",
            "--distribution", "unstable", "--no-auto-nmu", "* Initial",
        ],
        project,
        home,
    )
    configured = (project / "debian" / "changelog").read_text(encoding="utf-8")
    assert config_offset in configured

    project2 = tmp_path / "project2"
    (project2 / "debian").mkdir(parents=True)
    run_dch(
        [
            "--no-conf", "--create", "--package", "demo", "-v", "1.0-1",
            "--distribution", "unstable", "--no-auto-nmu", "* Initial",
        ],
        project2,
        home,
    )
    unconfigured = (project2 / "debian" / "changelog").read_text(
        encoding="utf-8"
    )
    assert config_offset not in unconfigured


def test_cli_config_mainttrailer_and_cli_override(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    write_config(home / ".devscripts", "DEBCHANGE_MAINTTRAILER=yes\n")

    project = tmp_path / "project"
    (project / "debian").mkdir(parents=True)
    run_dch(
        [
            "--create", "--package", "demo", "-v", "1.0-1",
            "--distribution", "unstable", "--no-auto-nmu", "* Initial",
        ],
        project,
        home,
    )
    run_dch(
        ["-a", "--no-auto-nmu", "* Appended"],
        project,
        home,
        {"DEBFULLNAME": "Second User"},
    )
    configured = (project / "debian" / "changelog").read_text(encoding="utf-8")
    configured_footer = [
        line for line in configured.splitlines() if line.startswith(" -- ")
    ][-1]
    assert "Test User <test@example.com>" in configured_footer

    run_dch(
        ["-a", "--no-auto-nmu", "--no-mainttrailer", "* Appended again"],
        project,
        home,
        {"DEBFULLNAME": "Second User"},
    )
    overridden = (project / "debian" / "changelog").read_text(encoding="utf-8")
    overridden_footer = [
        line for line in overridden.splitlines() if line.startswith(" -- ")
    ][-1]
    assert "Second User <test@example.com>" in overridden_footer


def test_cli_check_dirname_config_and_no_conf(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    write_config(
        home / ".devscripts",
        "DEVSCRIPTS_CHECK_DIRNAME_LEVEL=2\n"
        "DEVSCRIPTS_CHECK_DIRNAME_REGEX=^goodname$\n",
    )

    project = tmp_path / "wrongname"
    (project / "debian").mkdir(parents=True)
    run_dch(
        [
            "--no-conf", "--create", "--package", "demo", "-v", "1.0-1",
            "--distribution", "unstable", "--no-auto-nmu", "* Initial",
        ],
        project,
        home,
    )

    failed = run_dch(
        ["-i", "--no-auto-nmu", "--vendor", "Debian", "* Second"],
        project,
        home,
        check=False,
    )
    assert failed.returncode != 0
    assert "does not match the package name" in failed.stderr

    run_dch(
        ["--no-conf", "-i", "--no-auto-nmu", "--vendor", "Debian", "* Second"],
        project,
        home,
    )
    content = (project / "debian" / "changelog").read_text(encoding="utf-8")
    assert "* Second" in content


def test_no_conf_must_be_the_first_argument(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "project"
    (project / "debian").mkdir(parents=True)

    failed = run_dch(["--help", "--no-conf"], project, home, check=False)
    assert failed.returncode != 0
    assert "--no-conf is only acceptable as the first" in failed.stderr

    failed = run_dch(["--version", "--noconf"], project, home, check=False)
    assert failed.returncode != 0

    accepted = run_dch(["--no-conf", "--help"], project, home, check=False)
    assert accepted.returncode == 0
