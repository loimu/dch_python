"""Rename the working directory after a changelog edit.

The original dch renames ``<package>-<old upstream version>`` to
``<package>-<new upstream version>`` after copying the edited changelog
back.  The rename is best-effort: a collision produces a warning but never
turns the already successful changelog update into a failure.

Unlike File::Copy::move()'s copy fallback, a failed rename leaves any
existing destination file or symlink untouched.  Perl's fallback opens the
destination before discovering that a directory cannot be read, which can
truncate or unlink a colliding user file; that is not reproduced here.
"""

import glob
import os

from .errors import fatal, warn
from .parser import ChangelogParser
from .version import DebianVersion, version_is_valid

# Extensions returned by Devscripts::Compression's
# compression_get_file_extension_regex() in the reference implementation.
_ORIG_TARBALL_EXTENSIONS = ("lzma", "gz", "xz", "bz2")


def _orig_tarball_exists(parent, package, upstream):
    """Return whether the parent directory holds a matching orig tarball."""
    prefix = f"{package}_{upstream}.orig.tar."
    # Escape the parent so brackets or wildcards in the checkout path are
    # literal; Perl's glob only sees the ../ prefix for that part.
    pattern = os.path.join(glob.escape(parent), f"{package}_{upstream}.*")
    for path in glob.glob(pattern):
        name = os.path.basename(path)
        if name.startswith(prefix):
            extension = name[len(prefix):]
            if extension in _ORIG_TARBALL_EXTENSIONS:
                return True
    return False


def rename_working_directory(
    package,
    old_upstream,
    *,
    preserve=False,
    create=False,
    changelog="debian/changelog",
):
    """Rename the current directory if its upstream version changed.

    Returns the new working directory on a successful rename and ``None``
    when no rename was needed or possible.  ``preserve`` mirrors ``-p``;
    ``create`` mirrors ``--create`` (which never renames).  The version is
    read from *changelog*, matching dch's final ``changelog_parse()`` call,
    which always uses ``debian/changelog`` even for ``-c`` or NEWS edits.
    """
    if preserve or create:
        return None

    cwd = os.getcwd()
    if os.path.basename(cwd) != f"{package}-{old_upstream}":
        return None

    if not os.path.exists(changelog):
        fatal(f"cannot open file {changelog}: No such file or directory")
    try:
        data = ChangelogParser(changelog).parse()
    except OSError as exc:
        fatal(f"cannot open file {changelog}: {exc.strerror or exc}")
    version_text = data.get("Version", "unknown")
    if not version_is_valid(version_text):
        fatal("No version number in debian/changelog!")

    version = DebianVersion(version_text)
    new_upstream = version.uversion
    if new_upstream == old_upstream:
        return None

    parent = os.path.dirname(cwd)
    destination = os.path.join(parent, f"{package}-{new_upstream}")
    relative_destination = f"../{package}-{new_upstream}"

    moved = False
    try:
        os.rename(cwd, destination)
    except OSError:
        # File::Copy::move() falls back to copy() when rename(2) fails.
        # Copying a directory fails with EISDIR, which is the error message
        # the Perl implementation reports ("Is a directory").
        try:
            with open(cwd, "rb"):
                pass
        except OSError as exc:
            detail = exc.strerror or str(exc)
        else:  # pragma: no cover - opening a directory as a file fails
            detail = "Is a directory"
        warn(f"Couldn't rename directory: {detail}")
    else:
        moved = True
        warn(
            "your current directory has been renamed to:\n"
            f"{relative_destination}"
        )
        # The process keeps the renamed directory as its cwd on POSIX; make
        # that explicit for callers that inspect os.getcwd() afterwards.
        os.chdir(destination)

    if (
        not version.is_native()
        and not _orig_tarball_exists(parent, package, new_upstream)
    ):
        warn("no orig tarball found for the new version.")

    return destination if moved else None
