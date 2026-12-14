"""Read devscripts configuration files for dch.

devscripts configuration files are shell fragments sourced by bash.  The Perl
original seeds its defaults in a shell, sources ``/etc/devscripts.conf`` and
``~/.devscripts`` in that order, then reads the resulting values back.  This
module mirrors that flow and applies the same validation rules.
"""

import os
import shlex
import subprocess
from typing import Dict, Iterable, Optional

CONFIG_FILES = ("/etc/devscripts.conf", "~/.devscripts")

# Defaults seeded before the configuration files are sourced.
CONFIG_DEFAULTS = {
    "DEBCHANGE_PRESERVE": "no",
    "DEBCHANGE_QUERY_BTS": "yes",
    "DEVSCRIPTS_CHECK_DIRNAME_LEVEL": "1",
    "DEVSCRIPTS_CHECK_DIRNAME_REGEX": "PACKAGE(-.+)?",
    "DEBCHANGE_RELEASE_HEURISTIC": "changelog",
    "DEBCHANGE_MULTIMAINT": "yes",
    "DEBCHANGE_TZ": "",
    "DEBCHANGE_MULTIMAINT_MERGE": "yes",
    "DEBCHANGE_MAINTTRAILER": "",
    "DEBCHANGE_LOWER_VERSION_PATTERN": "",
    "DEBCHANGE_AUTO_NMU": "yes",
    "DEBCHANGE_FORCE_SAVE_ON_RELEASE": "yes",
    "DEBCHANGE_VENDOR": "",
}


def _perl_truthy(value: Optional[str]) -> bool:
    """Return Perl's boolean interpretation used by the original code."""
    return bool(value) and value != "0"


def _initial_defaults() -> Dict[str, str]:
    """Return the defaults for a fresh run.

    ``DEBCHANGE_TZ`` defaults to the process timezone, as in the Perl
    implementation.
    """
    defaults = dict(CONFIG_DEFAULTS)
    tz = os.environ.get("TZ", "")
    defaults["DEBCHANGE_TZ"] = tz if _perl_truthy(tz) else ""
    return defaults


def _shell_script(files: Iterable[str], defaults: Dict[str, str]) -> str:
    """Build the bash program which sources the files and prints the values.

    NUL separators preserve whitespace and empty values exactly.  Values are
    read in the same order in which they were seeded, so a config file that
    prints to stdout can be detected as corrupt output.
    """
    lines = [
        f"{name}={shlex.quote(default)};"
        for name, default in defaults.items()
    ]
    paths = [
        os.path.expanduser(os.fsdecode(os.fspath(path))) for path in files
    ]
    if paths:
        file_words = " ".join(shlex.quote(path) for path in paths)
        lines.append(f"for file in {file_words}; do")
        lines.append('[ -f "$file" ] && . "$file"; done;')
    lines.extend(f"printf '%s\\0' \"${name}\";" for name in defaults)
    return "\n".join(lines)


def _source_files(
    files: Iterable[str], defaults: Dict[str, str]
) -> Dict[str, str]:
    """Source *files* in a bash subprocess, returning the resulting values."""
    script = _shell_script(files, defaults)
    try:
        completed = subprocess.run(
            ["/bin/bash", "-c", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="surrogateescape",
        )
    except OSError:
        return dict(defaults)

    # Perl ignores the shell's exit status and reads whatever values were
    # printed, so a failing command in a config file does not discard earlier
    # assignments.
    chunks = completed.stdout.split("\0")
    if chunks and chunks[-1] == "":
        chunks.pop()
    if len(chunks) != len(defaults):
        return dict(defaults)
    return dict(zip(defaults, chunks))


def _choice(value: str, allowed: Iterable[str], default: str) -> str:
    return value if value in allowed else default


def _validated(raw: Dict[str, str]) -> Dict[str, str]:
    """Apply dch's validation rules to the sourced values."""
    values = dict(raw)
    values["DEBCHANGE_PRESERVE"] = _choice(
        values.get("DEBCHANGE_PRESERVE", ""), ("yes", "no"), "no"
    )
    values["DEBCHANGE_QUERY_BTS"] = _choice(
        values.get("DEBCHANGE_QUERY_BTS", ""), ("yes", "no"), "yes"
    )
    values["DEVSCRIPTS_CHECK_DIRNAME_LEVEL"] = _choice(
        values.get("DEVSCRIPTS_CHECK_DIRNAME_LEVEL", ""), ("0", "1", "2"), "1"
    )
    values["DEBCHANGE_RELEASE_HEURISTIC"] = _choice(
        values.get("DEBCHANGE_RELEASE_HEURISTIC", ""),
        ("changelog", "log"),
        "changelog",
    )
    values["DEBCHANGE_MULTIMAINT"] = _choice(
        values.get("DEBCHANGE_MULTIMAINT", ""), ("yes", "no"), "yes"
    )
    values["DEBCHANGE_MULTIMAINT_MERGE"] = _choice(
        values.get("DEBCHANGE_MULTIMAINT_MERGE", ""), ("yes", "no"), "yes"
    )
    values["DEBCHANGE_AUTO_NMU"] = _choice(
        values.get("DEBCHANGE_AUTO_NMU", ""), ("yes", "no"), "yes"
    )
    values["DEBCHANGE_FORCE_SAVE_ON_RELEASE"] = _choice(
        values.get("DEBCHANGE_FORCE_SAVE_ON_RELEASE", ""), ("yes", "no"), "yes"
    )
    return values


def modified_config_message(
    config: Dict[str, object], no_conf: bool = False
) -> str:
    """Format the list of changed settings shown by ``--help``.

    Perl compares the validated values with the defaults seeded before the
    configuration files were sourced and lists every difference in sorted
    order.  The returned text deliberately has no trailing newline because
    the usage template adds one.
    """
    if no_conf:
        return "  (no configuration files read)"
    defaults = _initial_defaults()
    raw = config.get("raw", {})
    changed = []
    for name in sorted(raw):
        if raw[name] != defaults.get(name, ""):
            changed.append(f"  {name}={raw[name]}")
    return "\n".join(changed) if changed else "  (none)"


def read_config(
    files: Optional[Iterable[str]] = None, no_conf: bool = False
) -> Dict[str, object]:
    """Read and validate devscripts configuration.

    Returns argparse-style values for the options dch takes from the
    configuration files.  ``mainttrailer`` is ``None`` when the configuration
    leaves it unset (the release heuristic then decides).
    """
    defaults = _initial_defaults()
    if no_conf:
        raw = dict(defaults)
    else:
        if files is None:
            paths = list(CONFIG_FILES)
        elif isinstance(files, (str, bytes, os.PathLike)):
            paths = [files]
        else:
            paths = list(files)
        raw = _source_files(paths, defaults)
    raw = _validated(raw)

    mainttrailer: Optional[bool] = None
    if _perl_truthy(raw["DEBCHANGE_MAINTTRAILER"]):
        mainttrailer = raw["DEBCHANGE_MAINTTRAILER"] != "no"

    return {
        "preserve": raw["DEBCHANGE_PRESERVE"] == "yes",
        "query": raw["DEBCHANGE_QUERY_BTS"] != "no",
        "check_dirname_level": int(raw["DEVSCRIPTS_CHECK_DIRNAME_LEVEL"]),
        "check_dirname_regex": raw["DEVSCRIPTS_CHECK_DIRNAME_REGEX"],
        "release_heuristic": raw["DEBCHANGE_RELEASE_HEURISTIC"],
        "multimaint": raw["DEBCHANGE_MULTIMAINT"] != "no",
        "multimaint_merge": raw["DEBCHANGE_MULTIMAINT_MERGE"] != "no",
        "auto_nmu": raw["DEBCHANGE_AUTO_NMU"] == "yes",
        "force_save_on_release": (
            raw["DEBCHANGE_FORCE_SAVE_ON_RELEASE"] == "yes"
        ),
        "mainttrailer": mainttrailer,
        "allow_lower_version": raw["DEBCHANGE_LOWER_VERSION_PATTERN"],
        "vendor": raw["DEBCHANGE_VENDOR"],
        "tz": raw["DEBCHANGE_TZ"],
        "raw": raw,
    }
