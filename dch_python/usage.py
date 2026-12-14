"""Help and version text for the dch Python port.

The original ``dch`` prints its help from an inline heredoc rather than from
POD.  Keeping the same layout means users can move between the two programs
without relearning the option list.  The Python-only additions are collected
in one clearly marked section so the shared part can be compared verbatim
with the Perl output.
"""

import os
import sys

from . import __version__

_EXTENSIONS = """\
Python port extensions:
  --newsfile <newsfile>
         Alias for --news <newsfile>; edit the named NEWS file
  --tz <timezone>
         Use this timezone for the generated changelog date
         (equivalent to the DEBCHANGE_TZ configuration variable)

"""


def program_name() -> str:
    """Return the name to show in diagnostics, like Perl's ``basename($0)``.

    Running ``python -m dch_python.cli`` gives ``cli.py`` as ``argv[0]``;
    that is not a useful program name in help output, so fall back to the
    installed command name in that case.
    """
    name = os.path.basename(sys.argv[0])
    if not name or name.endswith(".py") or name == "-c":
        return "dch-python"
    return name


def usage_text(modified_conf_msg: str, progname: str = None) -> str:
    """Return the complete ``--help`` output.

    *modified_conf_msg* has the same meaning as ``$modified_conf_msg`` in the
    Perl implementation: either ``"  (none)"``, ``"  (no configuration files
    read)"``, or one ``KEY=value`` line per changed setting.
    """
    if progname is None:
        progname = program_name()
    return f"""\
Usage: {progname} [options] [changelog entry]
Options:
  -a, --append
         Append a new entry to the current changelog
  -i, --increment
         Increase the Debian release number, adding a new changelog entry
  -v <version>, --newversion=<version>
         Add a new changelog entry with version number specified
  -e, --edit
         Don't change version number or add a new changelog entry, just
         opens an editor
  -r, --release
         Update the changelog timestamp. If the distribution is set to
         "UNRELEASED", change it to unstable (or another distribution as
         specified by --distribution, or the name of the current development
         release when run under Ubuntu).
  --force-save-on-release
         When --release is used and an editor opened to allow inspection
         of the changelog, require the user to save the changelog their
         editor opened.  Otherwise, the original changelog will not be
         modified. (default)
  --no-force-save-on-release
         Do not do so. Note that a dummy changelog entry may be supplied
         in order to achieve the same effect - e.g. {progname} --release ""
         The entry will not be added to the changelog but its presence will
         suppress the editor
  --create
         Create a new changelog (default) or NEWS file (with --news) and
         open for editing
  --empty
         When creating a new changelog, don't add any changes to it
         (i.e. only include the header and trailer lines)
  --package <package>
         Specify the package name when using --create (optional)
  --auto-nmu
         Attempt to intelligently determine whether a change to the
         changelog represents an NMU (default)
  --no-auto-nmu
         Do not do so
  -n, --nmu
         Increment the Debian release number for a non-maintainer upload
  --bin-nmu
         Increment the Debian release number for a binary non-maintainer upload
  -q, --qa
         Increment the Debian release number for a Debian QA Team upload
  -R, --rebuild
         Increment the Debian release number for a no-change rebuild
  -s, --security
         Increment the Debian release number for a Debian Security Team upload
  --lts
         Increment the Debian release number for a LTS Security Team upload
  --team
         Increment the Debian release number for a team upload
  -U, --upstream
         Increment the Debian release number without any appended derivative
         distribution name
  --bpo
         Increment the Debian release number for a backports upload
         to "trixie-backports"
  --sloppy
         Increment the Debian release number for a sloppy backports upload
         to "bookworm-backports-sloppy"
  --stable
         Increment the Debian release number for a stable upload.
  -l, --local <suffix>
         Add a suffix to the Debian version number for a local build
  -b, --force-bad-version
         Force a version to be less than the current one (e.g., when
         backporting)
  --allow-lower-version <pattern>
         Allow a version to be less than the current one (e.g., when
         backporting) if it matches the specified pattern
  --force-distribution
         Force the provided distribution to be used, even if it doesn't match
         the list of known distributions
  --closes nnnnn[,nnnnn,...]
         Add entries for closing these bug numbers,
         getting bug titles from the BTS (bug-tracking system, bugs.debian.org)
  --[no]query
         [Don't] try contacting the BTS to get bug titles (default: do query)
  -d, --fromdirname
         Add a new changelog entry with version taken from the directory name
  -p, --preserve
         Preserve the directory name
  --no-preserve
         Do not preserve the directory name (default)
  --vendor <vendor>
         Override the distributor ID from dpkg-vendor.
  -D, --distribution <dist>
         Use the specified distribution in the changelog entry being edited
  -u, --urgency <urgency>
         Use the specified urgency in the changelog entry being edited
  -c, --changelog <changelog>
         Specify the name of the changelog to use in place of debian/changelog
         No directory traversal or checking is performed in this case.
  --news <newsfile>
         Specify that the newsfile (default debian/NEWS) is to be edited
  --[no]multimaint
         When appending an entry to a changelog section (-a), [do not]
         indicate if multiple maintainers are now involved (default: do so)
  --[no]multimaint-merge
         When appending an entry to a changelog section, [do not] merge the
         entry into an existing changelog section for the current author.
         (default: do merge)
  -m, --maintmaint
         Don't change (maintain) the maintainer details in the changelog entry
  -M, --controlmaint
         Use maintainer name and email from the debian/control Maintainer field
  -t, --mainttrailer
         Don't change (maintain) the trailer line in the changelog entry; i.e.
         maintain the maintainer and date/time details
  --check-dirname-level N
         How much to check directory names:
         N=0   never
         N=1   only if program changes directory (default)
         N=2   always
  --check-dirname-regex REGEX
         What constitutes a matching directory name; REGEX is
         a Python regular expression; the string `PACKAGE' will
         be replaced by the package name; see manpage for details
         (default: 'PACKAGE(-.+)?')
  --no-conf, --noconf
         Don't read devscripts config files; must be the first option given
  --release-heuristic log|changelog
         Select heuristic used to determine if a package has been released.
         (default: changelog)
  --date <date>
         Use the specified date in the changelog entry being edited.
         The date must be in RFC 5322 format, i.e. as produced by 'date -R'.
  --help, -h
         Display this help message and exit
  --version
         Display version information
  At most one of -a, -i, -e, -r, -v, -d, -n, --bin-nmu, -q, --qa, -R, -s,
  --lts, --team, --bpo, --sloppy, --stable, -l (or their long equivalents) may be used.
  With no options, one of -i or -a is chosen by looking at the release
  specified in the changelog.

{_EXTENSIONS}Default settings modified by devscripts configuration files:
{modified_conf_msg}
"""


def version_text(progname: str = None) -> str:
    """Return the ``--version`` output for the Python port."""
    if progname is None:
        progname = program_name()
    return f"""\
This is {progname}, a Python port of the Debian devscripts utility dch,
version {__version__}.
The original dch code is copyright 1999-2003 by Julian Gilbey, all rights
reserved, and based on code by Christoph Lameter.
This program comes with ABSOLUTELY NO WARRANTY.
You are free to redistribute this code under the terms of the
GNU General Public License, version 2 or later.
"""
