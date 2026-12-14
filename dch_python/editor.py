"""Shared temporary-file and editor pipeline.

dch never writes the final changelog directly.  Each action renders the
complete result to ``<changelog>.dch``, optionally opens an editor on that
file, and copies it back only when the edit was accepted.  This module keeps
that behaviour in one place for changelogs and NEWS files.

Editor selection prefers ``sensible-editor`` for parity with the Perl
implementation.  Only when that program is unavailable does the fallback use
``VISUAL``/``EDITOR`` directly and then the usual system editors.
"""

import os
import shlex
import shutil
import subprocess
from typing import Callable, Sequence

from .errors import fatal, warn


def backup_path(changelog_path: str) -> str:
    """Return the temporary path dch uses for *changelog_path*."""
    return changelog_path + ".dch"


def _editor_command(changelog_path: str, line: int) -> Sequence[str]:
    """Build the editor command, preferring sensible-editor as dch does."""
    sensible_editor = shutil.which("sensible-editor")
    if sensible_editor:
        return [sensible_editor, f"+{line}", changelog_path]

    for variable in ("VISUAL", "EDITOR"):
        value = os.environ.get(variable)
        if not value:
            continue
        command = shlex.split(value)
        if command:
            return command + [f"+{line}", changelog_path]

    for candidate in ("editor", "nano", "vi"):
        path = shutil.which(candidate)
        if path:
            return [path, f"+{line}", changelog_path]

    fatal("Editor not found: sensible-editor")


def _run_editor(changelog_path: str, line: int) -> None:
    """Run the configured editor and fail like dch if it does not succeed."""
    command = _editor_command(changelog_path, line)
    # dch reports the original changelog path, not the .dch temporary file.
    display_path = (
        changelog_path[:-4]
        if changelog_path.endswith(".dch")
        else changelog_path
    )
    try:
        result = subprocess.run(list(command))
    except OSError:
        fatal(f"Error editing {display_path}")
    if result.returncode != 0:
        fatal(f"Error editing {display_path}")


def run_pipeline(
    changelog_path: str,
    render: Callable[[str], None],
    *,
    line: int = 1,
    text_present: bool = False,
    empty_text: bool = False,
    closes_present: bool = False,
    create: bool = False,
    empty_create: bool = False,
    package_known: bool = True,
    version_known: bool = True,
    release: bool = False,
    force_save_on_release: bool = True,
) -> bool:
    """Render, edit, and copy back a changelog-like file.

    *render* receives the temporary path and must write the complete result
    there.  The return value is ``True`` when the temporary file was copied
    back and ``False`` when an unmodified edit was discarded.

    ``text_present`` mirrors Perl's ``$TEXT`` (whitespace-only text counts as
    present), while ``empty_text`` mirrors ``$EMPTY_TEXT``.  ``package_known``
    and ``version_known`` control dch's interactive ``--create`` condition.
    """
    temporary = backup_path(changelog_path)
    editor_backup = temporary + "~"

    if os.path.exists(temporary):
        fatal(
            f"The backup file {temporary} already exists --\n"
            "please move it before trying again"
        )

    try:
        render(temporary)

        needs_editor = (
            (
                not text_present
                and not empty_text
                and not (create and empty_create)
            )
            or closes_present
            or (create and not (package_known and version_known))
        )

        if needs_editor:
            try:
                mtime = int(os.stat(temporary).st_mtime)
            except OSError as exc:
                fatal(
                    "Error getting modification time of temporary "
                    f"{changelog_path}: {exc}"
                )
            previous_mtime = mtime - 1
            try:
                os.utime(temporary, (previous_mtime, previous_mtime))
            except OSError:
                # Perl does not check utime(); an editor that still changes
                # the file is accepted, while an untouched file may be
                # mistaken for a saved edit.
                pass

            _run_editor(temporary, line)

            try:
                new_mtime = int(os.stat(temporary).st_mtime)
            except OSError as exc:
                fatal(
                    "Error getting modification time of temporary "
                    f"{changelog_path}: {exc}"
                )
            if (
                new_mtime == previous_mtime
                and not create
                and (not release or force_save_on_release)
            ):
                warn(f"{changelog_path} unmodified; exiting.")
                return False

        try:
            shutil.copyfile(temporary, changelog_path)
        except OSError as exc:
            fatal(
                f"Couldn't replace {changelog_path} with new version: {exc}"
            )
        return True
    finally:
        for path in (temporary, editor_backup):
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
            except OSError:
                warn(f"Could not remove {path}")
