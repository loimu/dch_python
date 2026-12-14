"""Tests for packaging metadata, help text, and documentation."""

import ast
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import dch_python
from dch_python.config import modified_config_message, read_config

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PROJECT_ROOT.parent
PERL_DCH = REPO_ROOT / "dch"
MAN_PAGE = PROJECT_ROOT / "man" / "dch-python.1"
README = PROJECT_ROOT / "README.md"

PERL_DEFAULT_HEADER = "Default settings modified by devscripts configuration files:\n"
PYTHON_EXTENSION_HEADER = "\nPython port extensions:\n"


def run_module(args, cwd=PROJECT_ROOT, env=None):
    """Run the port through ``python -m`` like an uninstalled checkout."""
    command_env = os.environ.copy()
    command_env["PYTHONPATH"] = str(PROJECT_ROOT)
    command_env["LC_ALL"] = "C.UTF-8"
    if env:
        command_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "dch_python.cli", *args],
        cwd=cwd,
        env=command_env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )


def test_pyproject_metadata_matches_package():
    data = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(
        encoding="utf-8"
    ))
    project = data["project"]

    assert project["name"] == "dch-python"
    assert project["version"] == dch_python.__version__
    assert project["readme"] == "README.md"
    assert project["license"] == "GPL-2.0-or-later"
    assert project["license-files"] == ["LICENSE"]
    assert project["requires-python"] == ">=3.11"
    assert project["scripts"] == {"dch-python": "dch_python.cli:main"}
    assert data["tool"]["setuptools"]["packages"] == ["dch_python"]
    assert (
        data["tool"]["setuptools"]["data-files"]["share/man/man1"]
        == ["man/dch-python.1"]
    )


def test_entry_point_target_is_callable():
    from dch_python.cli import main

    assert callable(main)


def test_package_syntax_is_compatible_with_python_311():
    """The declared minimum must be able to parse every shipped module."""
    files = list((PROJECT_ROOT / "dch_python").rglob("*.py"))
    files += list((PROJECT_ROOT / "tests").rglob("*.py"))
    for path in files:
        if "__pycache__" in path.parts:
            continue
        ast.parse(
            path.read_text(encoding="utf-8"),
            filename=str(path),
            feature_version=(3, 11),
        )


def test_readme_documents_install_usage_and_extensions():
    text = README.read_text(encoding="utf-8")
    for heading in (
        "## Requirements",
        "## Installation",
        "## Usage",
        "## Python-specific extensions",
        "## Compatibility notes",
        "## Testing",
        "## License",
    ):
        assert heading in text
    assert "Python 3.11 or newer" in text
    assert "dch-python" in text
    assert "--newsfile" in text
    assert "--tz" in text
    assert "GNU General Public License" in text


def test_man_page_renders_and_documents_extensions():
    assert MAN_PAGE.is_file()
    source = MAN_PAGE.read_text(encoding="utf-8")
    assert source.startswith(".TH DCH-PYTHON 1")
    assert ".SH NAME" in source
    assert "dch-python \\- Python port" in source
    assert "\\-\\-newsfile" in source
    assert "\\-\\-tz" in source
    assert "debchange" not in source

    groff = shutil.which("groff")
    if groff is None:
        pytest.skip("groff is not installed")
    rendered = subprocess.run(
        [groff, "-man", "-Tutf8", str(MAN_PAGE)],
        capture_output=True,
        text=True,
    )
    assert rendered.returncode == 0, rendered.stderr
    assert rendered.stderr == ""
    assert "Python port extension" in rendered.stdout
    assert "--newsfile" in rendered.stdout
    assert "--tz" in rendered.stdout


def test_help_matches_perl_usage_and_lists_extensions():
    result = run_module(["--no-conf", "--help"])
    assert result.returncode == 0
    assert result.stderr == ""
    output = result.stdout
    assert output.startswith("Usage: dch-python [options] [changelog entry]\n")
    assert PYTHON_EXTENSION_HEADER in output
    assert output.endswith(
        "Default settings modified by devscripts configuration files:\n"
        "  (no configuration files read)\n"
    )

    # The shared option list is kept byte-compatible with dch.  The regex
    # dialect line is the one deliberate wording change in the shared part.
    assert "a Python regular expression" in output

    perl = shutil.which("perl")
    if perl is None or not PERL_DCH.is_file():
        pytest.skip("Perl reference dch is unavailable")
    reference = subprocess.run(
        [perl, str(PERL_DCH), "--no-conf", "--help"],
        cwd=PROJECT_ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    if reference.returncode != 0 or "Usage: dch" not in reference.stdout:
        pytest.skip("Perl reference dch cannot run")
    assert reference.stderr == ""
    expected = reference.stdout
    expected = expected.replace("Usage: dch ", "Usage: dch-python ", 1)
    expected = expected.replace(
        "e.g. dch --release", "e.g. dch-python --release", 1
    )
    expected = expected.replace(
        "a Perl regular expression", "a Python regular expression", 1
    )
    expected_core, expected_tail = expected.split(PERL_DEFAULT_HEADER, 1)
    actual_core, actual_rest = output.split(PYTHON_EXTENSION_HEADER, 1)
    actual_tail = actual_rest.split(PERL_DEFAULT_HEADER, 1)[1]
    # The extension section is inserted before the blank line that separates
    # the option list from the configuration summary.
    assert actual_core.rstrip("\n") == expected_core.rstrip("\n")
    assert actual_tail == expected_tail


def test_help_reports_modified_configuration(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / ".devscripts").write_text(
        "DEBCHANGE_VENDOR=Ubuntu\nDEBCHANGE_TZ=UTC\n",
        encoding="utf-8",
    )
    result = run_module(
        ["--help"],
        cwd=tmp_path,
        env={"HOME": str(home), "TZ": "Europe/Berlin"},
    )
    assert result.returncode == 0
    assert "  DEBCHANGE_TZ=UTC\n" in result.stdout
    assert "  DEBCHANGE_VENDOR=Ubuntu\n" in result.stdout
    assert result.stdout.rstrip().endswith("DEBCHANGE_VENDOR=Ubuntu")


def test_help_uses_no_configuration_message_when_skipped():
    result = run_module(["--no-conf", "--help"])
    assert result.returncode == 0
    assert result.stdout.rstrip().endswith("(no configuration files read)")


def test_modified_config_message_matches_perl_format(tmp_path):
    config_path = tmp_path / ".devscripts"
    config_path.write_text(
        "DEBCHANGE_VENDOR=Ubuntu\nDEBCHANGE_TZ=UTC\n", encoding="utf-8"
    )
    config = read_config(files=[str(config_path)])
    assert modified_config_message(config) == (
        "  DEBCHANGE_TZ=UTC\n  DEBCHANGE_VENDOR=Ubuntu"
    )
    assert modified_config_message(config, no_conf=True) == (
        "  (no configuration files read)"
    )


def test_version_output_includes_port_and_license():
    result = run_module(["--version"])
    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout.startswith(
        "This is dch-python, a Python port of the Debian devscripts utility dch,"
    )
    assert dch_python.__version__ in result.stdout
    assert "GNU General Public License, version 2 or later." in result.stdout
