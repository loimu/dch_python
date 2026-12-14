# dch-python

`dch-python` is a Python port of `dch`, the Debian `devscripts` utility for
maintaining `debian/changelog` and `debian/NEWS`.  It is a standalone port:
the Perl script is only used by the differential test suite, never at runtime.

Deliberate differences are documented
below and recorded as strict `xfail` tests in `tests/test_golden.py`.

## Requirements

- Python 3.11 or newer.
- A Debian-style source tree for normal use.
- An editor for interactive changes: `sensible-editor`, or `$VISUAL` /
  `$EDITOR`, or one of `editor`, `nano`, or `vi`.
- Optional: `dpkg-architecture` for architecture-aware diagnostics.
- Optional: the `distro-info` Python module for live Debian/Ubuntu release
  lists.  A built-in fallback table is used when it is absent.
- Optional: network access to `bugs.debian.org` when using `--closes` without
  `--noquery`.

The golden test suite additionally needs Perl, the reference `dch` script,
and the Debian Perl modules it imports.  It skips automatically when they
are unavailable.

## Installation

From this directory:

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install .
dch-python --version
```

The package installs the `dch-python` command (it does not install a `dch`
command, so it can coexist with devscripts), plus `man/dch-python.1` as a
manual page.  For development without installing:

```sh
python3 -m dch_python.cli --help
```

## Usage

The command line is compatible with `dch`.  Run `dch-python --help` or
`man dch-python` for the complete option reference.  Common actions:

```sh
# Append a bullet to the current stanza.
dch-python -a "Fix handling of empty configuration files."

# Increment the version and add an entry.
dch-python -i "New upstream release."

# Set an explicit version and distribution.
dch-python -v 2.1-1 -D experimental "Upload to experimental."

# Release an UNRELEASED stanza.
dch-python -r

# Create a new changelog for a new package.
dch-python --create --package mypackage -v 1.0-1 "Initial release."

# Add a NEWS entry (same parser and formatting rules as dch).
dch-python --news -a "Users should upgrade the configuration."

# Close bugs, querying the BTS for titles.
dch-python -a --closes 123456,789012
```

Upload types such as `-n`/`--nmu`, `--bin-nmu`, `-q`/`--qa`, `-R`,
`-s`/`--security`, `--lts`, `--team`, `--bpo`, `--sloppy`, and `--stable`
are supported, along with `-l`/`--local`, `-d`/`--fromdirname`,
`-m`/`--maintmaint`, `-M`/`--controlmaint`, and the multimaint options.

Configuration is read from `/etc/devscripts.conf` and `~/.devscripts` using
the same `DEBCHANGE_*` and `DEVSCRIPTS_*` variables as the Perl version.
Use `--no-conf` as the first option to skip configuration files.

## Python-specific extensions

- `--newsfile PATH` — alias for `--news PATH`.
- `--tz TZ` — timezone used for a generated changelog date, equivalent to
  setting `DEBCHANGE_TZ`.  It does not rewrite the date of an existing
  trailer; use `--date` for that.

Both extensions are shown in `--help` and documented in the manual page.

## Compatibility notes

The port intentionally avoids reproducing Perl or Dpkg corruption bugs.
The main differences are:

- **Exit status for fatal errors.**  Perl's `fatal` exits with 255; the port
  uses Python's conventional 2.  Parsing errors also exit 2.  The diagnostic
  text is kept equivalent.
- **Invalid UTF-8.**  Invalid bytes in files are preserved and round-tripped
  with `surrogateescape`; Perl can NUL-pad or corrupt them.  Command-line
  arguments with malformed UTF-8 are decoded with replacement, matching
  Perl's `decode_utf8` semantics.
- **NEWS version mismatches.**  Known Perl double-write corruption cases are
  not reproduced; the port writes one sane NEWS stanza.
- **Trailer handling.**  A changelog with no trailer, an indented trailer, or
  a trailer without an email address is preserved.  Perl/Dpkg can invent a
  synthetic ` --   ` trailer or misparse the maintainer name.
- **Directory rename collisions.**  A failed rename leaves an existing
  destination file or symlink untouched.  Perl's `File::Copy::move()`
  fallback can truncate or unlink it.
- **BTS access.**  `--closes` uses the Python standard library instead of
  SOAP::Lite.  On network or protocol failure it warns and falls back to
  plain `Closes:` entries instead of aborting.
- **Regular-expression dialect.**  `--check-dirname-regex` is a Python
  regular expression.  Common Perl syntax works, but Perl-only constructs
  may need adjustment.
- **Distribution metadata.**  A built-in release table keeps vendor checks
  working when `distro-info` is not installed; dch-compatible warnings are
  still emitted where the Perl version cannot determine a release.

## Testing

Run the unit and integration tests from this directory:

```sh
python3 -m pytest
python3 -m compileall -q dch_python tests
```

The differential matrix in `tests/test_golden.py` runs the same sandboxed
scenarios through the Perl `dch` and this port, comparing exit status,
stdout/stderr, and every generated file byte for byte.  It is skipped when
Perl or the reference script is unavailable.  Intentional divergences are
strict `xfail` tests so they cannot change silently.

## Project layout

- `dch_python/cli.py` — argument parsing and the action pipeline.
- `dch_python/parser.py`, `news.py` — changelog and NEWS parsing/writing.
- `dch_python/version.py`, `logic.py` — Debian version handling and
  upload-type rules.
- `dch_python/config.py`, `distributions.py` — devscripts configuration and
  vendor/distribution checks.
- `dch_python/editor.py` — temporary-file and editor workflow.
- `dch_python/bts.py` — BTS lookups for `--closes`.
- `tests/golden/` — Perl differential harness and scenario catalog.
- `tests/test_acceptance.py` — final end-to-end acceptance gate.
- `man/dch-python.1` — manual page.

## License

This port is distributed under the GNU General Public License, version 2 or
later, matching the original `dch` from devscripts.  The original code is
copyright 1999–2003 by Julian Gilbey and was based on code by Christoph
Lameter.
