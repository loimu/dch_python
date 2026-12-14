import argparse
import sys
import os
import re
import datetime
import time
import glob
from .errors import fatal, warn
from .version import DebianVersion, split_version_suffix, version_is_valid
from .logic import DEBIAN_DISTS, VersionIncrementer
from .boilerplate import build_boilerplate
from .distributions import (
    UBUNTU_DEVEL_RELEASE,
    current_vendor,
    debian_backports,
    infer_vendor,
    ubuntu_distro_info_available,
    ubuntu_release_valid,
    ubuntu_supported_releases,
)
from .parser import ChangelogParser, format_stanza_header
from .formatting import format_changelog_entries
from .news import NewsParser, build_news_entry
from .config import modified_config_message, read_config
from .directory import rename_working_directory
from .editor import run_pipeline
from .bts import resolve_closes
from .usage import program_name, usage_text, version_text
from .utils import (
    decode_utf8,
    fqdn_hostname,
    get_passwd_info,
    read_identity_environment,
    read_mailname,
)

# dch's environment expressions require whitespace before ``<`` and keep the
# captured name untouched.  A value without that shape is a plain address.
_MAIL_ADDRESS_RE = re.compile(r"^(.*)\s+<(.*)>$")


def _split_mail_address(value):
    """Split ``Name <email>`` exactly like dch's environment parser."""
    match = _MAIL_ADDRESS_RE.match(value)
    if not match:
        return None
    return match.group(1), match.group(2)


def decode_entry_text(arguments):
    """Mirror dch's ``$TEXT``/``$EMPTY_TEXT`` command-line handling.

    Returns ``(text, empty_text)``.  An explicitly empty argument is
    distinguishable from no argument at all.  Perl's ``decode_utf8`` uses its
    default check mode, which replaces malformed byte sequences with U+FFFD
    instead of rejecting them.
    """
    joined = " ".join(arguments)
    if not arguments:
        return "", False
    if any(0xD800 <= ord(char) <= 0xDFFF for char in joined):
        joined = joined.encode(
            "utf-8", "surrogateescape"
        ).decode("utf-8", "replace")
    if not joined:
        return "", True
    return joined, False


def get_maintainer(
    vendor="Debian", env=None, default_name="MAINTAINER", default_email="EMAIL"
):
    """Determine the maintainer identity like the original dch.

    ``env`` is the validated identity environment.  ``default_name`` and
    ``default_email`` are the values dch already has: the previous changelog
    trailer, or the MAINTAINER/EMAIL placeholders used by --create.
    """
    if env is None:
        env = read_identity_environment()
    else:
        env = dict(env)

    def parse(variable):
        value = env.get(variable)
        if value is None:
            return
        parsed = _split_mail_address(value)
        if parsed is None:
            return
        env.setdefault("DEBFULLNAME", parsed[0])
        env[variable] = parsed[1]

    # DEBEMAIL is parsed first.  EMAIL is only parsed while DEBEMAIL or
    # DEBFULLNAME is still missing, then UBUMAIL is parsed last.
    parse("DEBEMAIL")
    if "DEBEMAIL" not in env or "DEBFULLNAME" not in env:
        parse("EMAIL")
    parse("UBUMAIL")

    name = env.get("DEBFULLNAME")
    if name is None:
        name = env.get("NAME")
    if name is None:
        _, fullname = get_passwd_info()
        if fullname:
            fullname = decode_utf8(fullname)
            if fullname and fullname != "0":
                name = fullname.split(",", 1)[0]
            else:
                warn(
                    f"passwd full name field for uid {os.getuid()}\n"
                    "is not UTF-8 encoded; ignoring"
                )
    if name is None:
        name = default_name

    if vendor == "Ubuntu" and "UBUMAIL" in env:
        email = env["UBUMAIL"]
    elif "DEBEMAIL" in env:
        email = env["DEBEMAIL"]
    elif "EMAIL" in env:
        email = env["EMAIL"]
    else:
        warn("neither DEBEMAIL nor EMAIL environment variable is set")
        address = read_mailname()
        if address:
            warn("building email address from username and mailname")
        else:
            warn("building email address from username and FQDN")
            address = fqdn_hostname()
        email = None
        if address:
            user, _ = get_passwd_info()
            if user:
                email = f"{user}@{address}"
        if email is None:
            email = default_email

    return name, email


def _control_maintainer():
    """Read the Maintainer field for -M/--controlmaint."""
    control_maintainer = read_control_field("Maintainer")
    if not control_maintainer:
        fatal("Missing file debian/control or Maintainer field")
    parsed = _split_mail_address(control_maintainer)
    if parsed is None:
        fatal("Invalid debian/control Maintainer field value")
    return parsed


def resolve_maintainer(args, vendor, env, default_name, default_email):
    """Choose the maintainer using -M, -m, or the environment defaults."""
    if args.controlmaint:
        return _control_maintainer()
    if args.maintmaint:
        return default_name, default_email
    return get_maintainer(vendor, env, default_name, default_email)


def get_date(args):
    if args.date:
        pattern = (
            r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun),? \d{1,2} "
            r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
            r"\d{4} \d{2}:\d{2}(:\d{2})? [+-]\d{4}$"
        )
        if not re.match(pattern, args.date):
            example = datetime.datetime.now().astimezone().strftime("%a, %d %b %Y %H:%M:%S %z")
            fatal(f"Date '{args.date}' is not in RFC 5322 format. Example: {example}")
        return args.date
    if args.tz:
        os.environ["TZ"] = args.tz
        try:
            time.tzset()
        except AttributeError:
            pass
    return datetime.datetime.now().astimezone().strftime("%a, %d %b %Y %H:%M:%S %z")


_VERSION_SPLIT_RE = re.compile(r"(?<=\d)(?=\D)|(?<=\D)(?=\d)")


def _version_split_digits(value):
    return _VERSION_SPLIT_RE.split(value)


def _version_order(char):
    if char == "~":
        return -1
    if "0" <= char <= "9":
        return ord(char) - ord("0") + 1
    if ("A" <= char <= "Z") or ("a" <= char <= "z"):
        return ord(char)
    return ord(char) + 256


def _compare_version_string(left, right):
    for index in range(max(len(left), len(right))):
        left_order = _version_order(left[index]) if index < len(left) else 0
        right_order = _version_order(right[index]) if index < len(right) else 0
        if left_order != right_order:
            return -1 if left_order < right_order else 1
    return 0


def _compare_version_part(left, right):
    left_parts = _version_split_digits(left)
    right_parts = _version_split_digits(right)
    for index in range(max(len(left_parts), len(right_parts))):
        left_part = left_parts[index] if index < len(left_parts) else "0"
        right_part = right_parts[index] if index < len(right_parts) else "0"
        if left_part.isdigit() and right_part.isdigit():
            left_number = int(left_part)
            right_number = int(right_part)
            if left_number != right_number:
                return -1 if left_number < right_number else 1
        else:
            result = _compare_version_string(left_part, right_part)
            if result:
                return result
    return 0


def _parse_version_for_comparison(version):
    remainder = version
    match = re.match(r"^([^:]*):(.+)$", remainder)
    if match:
        epoch = match.group(1)
        remainder = match.group(2)
    else:
        epoch = "0"

    if "-" in remainder:
        upstream, revision = remainder.rsplit("-", 1)
    else:
        upstream, revision = remainder, "0"
    return epoch, upstream, revision


def compare_versions(v1, v2):
    """Return True if v1 < v2, using Dpkg::Version's comparison rules."""
    parts1 = _parse_version_for_comparison(v1)
    parts2 = _parse_version_for_comparison(v2)
    for left, right in zip(parts1, parts2):
        result = _compare_version_part(left, right)
        if result:
            return result < 0
    return False


def validate_version(version):
    """Reject invalid versions like Dpkg::Version does."""
    if not version_is_valid(version):
        # Dpkg::ErrorHandling::error() writes this prefix and exits 25, so
        # match both the text and the status rather than using fatal().
        print(
            f"dch-python: error: {version} is not a valid version",
            file=sys.stderr,
        )
        sys.exit(25)


def warn_native_transition(old_version, new_version, suppress_new_non_native=False):
    """Warn when an increment changes between native and non-native packaging."""
    old = DebianVersion(old_version)
    new = DebianVersion(new_version)
    if new.is_native() and not old.is_native():
        warn(
            "New package version is Debian native whilst previous version was not"
        )
    elif (
        not new.is_native()
        and old.is_native()
        and not suppress_new_non_native
    ):
        warn(
            "Previous package version was Debian native whilst new version is not"
        )


# dch's hardcoded Debian distribution expression.  Backports are handled
# separately because they depend on the current stable/oldstable releases.
DEBIAN_DISTRIBUTION_RE = re.compile(
    r"^(experimental|unstable|sid|UNRELEASED|"
    r"((old){0,2}stable|testing|buster|bullseye|bookworm|trixie|forky)"
    r"(-proposed-updates|-security)?|proposed-updates)$"
)


def _debian_distribution_warning(backports):
    """Build dch's invalid Debian distribution warning.

    The double ``}}`` before ``-security`` is present in the original dch
    text and is kept for warning parity.
    """
    suffix = "".join(f", {release}" for release in backports)
    return (
        "Recognised distributions are: \n"
        "experimental, unstable, testing, stable, oldstable, oldoldstable,\n"
        "{forky,trixie,bookworm,bullseye,buster}-proposed-updates,\n"
        "{testing,stable,oldstable,oldoldstable}-proposed-updates,\n"
        "{forky,trixie,bookworm,bullseye,buster}-security,\n"
        f"{{testing,stable,oldstable,oldoldstable}}}}-security{suffix} "
        "and UNRELEASED.\n"
        "Using your request anyway."
    )


def check_ubuntu_distribution(distribution, force=False):
    """Warn about unknown Ubuntu releases, as the original dch does."""
    if distribution == "UNRELEASED":
        return
    release = re.sub(
        r"(-updates|-security|-proposed|-backports)$", "", distribution
    )
    if not ubuntu_distro_info_available():
        # Perl warns even when it has to fall back to its static release
        # names for vendor inference.
        warn(
            f"Unable to determine if {release} is a valid Ubuntu release."
        )
        return
    if ubuntu_release_valid(release):
        return
    supported = ",".join(ubuntu_supported_releases())
    warn(
        "Recognised distributions are:\n"
        f"{{{supported}}}{{,-updates,-security,-proposed,-backports}} "
        "and UNRELEASED.\n"
        "Using your request anyway."
    )


def check_distribution(distribution, force, vendor="Debian"):
    """Validate *distribution*, printing dch's warning when it is unknown.

    ``force`` only suppresses Perl's warning counter and the resulting
    press-RETURN prompt; the warning itself is always printed.
    """
    if vendor == "Ubuntu":
        check_ubuntu_distribution(distribution, force)
        return
    if vendor != "Debian":
        # Unknown vendors are not checked by dch.
        return
    if DEBIAN_DISTRIBUTION_RE.fullmatch(distribution):
        return
    backports = debian_backports()
    if backports is None:
        warn("Unable to determine Debian's backport distributions.")
        backports = []
    elif distribution in backports:
        return
    warn(_debian_distribution_warning(backports))


def check_dirname(package, regex):
    raw_regex = r"PACKAGE(-.+)?" if regex is None else regex
    pattern = raw_regex.replace("PACKAGE", re.escape(package))
    target = os.getcwd() if "/" in pattern else os.path.basename(os.getcwd())
    try:
        matched = re.fullmatch(pattern, target)
    except re.error:
        # The Perl original evaluates the user-supplied regex in an eval and
        # treats an invalid expression as a non-match.
        matched = None
    if not matched:
        fatal(
            f"Found debian/changelog for package {package} in the directory\n"
            f"  {os.getcwd()}\n"
            f"but this directory name does not match the package name according to the\n"
            f"regex  {raw_regex}.\n\n"
            "To run dch-python on this package, see the --check-dirname-level and\n"
            "--check-dirname-regex options; run dch-python --help for more info."
        )


def read_control_field(field):
    if not os.path.exists("debian/control"):
        return None
    with open("debian/control", "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith(field + ":"):
                return line.split(":", 1)[1].strip()
    return None


def get_vendor(args):
    vendor = args.vendor
    if not vendor and args.distribution:
        vendor = infer_vendor(args.distribution)
    if not vendor:
        vendor = current_vendor()
    vendor = vendor or "Debian"

    # Debian-specific upload types on Ubuntu are treated as Debian uploads.
    if vendor == "Ubuntu" and any((
        args.nmu, args.bin_nmu, args.qa, args.bpo, args.sloppy, args.stable,
        args.lts,
    )):
        vendor = "Debian"
    return vendor


def find_previous_distribution(rest):
    """Return the distribution of the stanza below the top one, if any.

    The original dch stops at the first older stanza and treats an
    ``UNRELEASED`` distribution there as unknown.
    """
    for line in rest.splitlines():
        match = re.match(r"^\S+ \([^)]+\) ([^;]+);", line)
        if match:
            distribution = match.group(1).strip()
            return None if distribution == "UNRELEASED" else distribution
    return None


def find_dist_indicator(changes, version=None):
    """Guess the target distribution from the changelog contents.

    The version suffix is checked first, then an explicit
    ``Upload to``/``Rebuild for`` line overrides it, matching dch.
    """
    indicator = None
    if version:
        match = re.search(r"~bpo(\d+)\+", version)
        if match and int(match.group(1)) in DEBIAN_DISTS:
            indicator = f"{DEBIAN_DISTS[int(match.group(1))]}-backports"
        match = re.search(r"\+deb(\d+)u", version)
        if match and int(match.group(1)) in DEBIAN_DISTS:
            indicator = DEBIAN_DISTS[int(match.group(1))]

    for line in changes:
        match = re.match(r"^  \* (?:Upload to|Rebuild for) (\S+)", line)
        if match:
            indicator = re.sub(r"[!:.,;]$", "", match.group(1))
    return indicator


def format_entry_parts(parts):
    """Format independently bulleted changelog parts.

    Perl calls ``format_line`` once for each ``--closes`` entry and once
    more for the command-line text, so each part gets its own bullet.
    """
    return format_changelog_entries(parts).rstrip("\n")


def top_stanza_footer_line(parser):
    """Return the zero-based line number of the top stanza's trailer.

    Perl scans the changelog until the next stanza header, so the editor
    starts at the trailer of the stanza being edited rather than at line 1.
    """
    for index, line in enumerate(parser.full_content.split("\n")):
        if line.startswith(" --"):
            return index
    return 1


def should_auto_nmu(args, distribution):
    """Mirror the conditions under which dch considers an automatic NMU."""
    if not args.auto_nmu:
        return False
    if any((
        args.newversion, args.local, args.security, args.lts, args.team,
        args.qa, args.rebuild, args.bpo, args.sloppy, args.bin_nmu, args.nmu,
        args.stable, args.controlmaint, args.create, args.append,
        args.release, args.edit, args.changelog,
    )):
        return False
    if os.environ.get("CHANGELOG"):
        return False
    if args.release_heuristic == "changelog" and distribution == "UNRELEASED" and not args.increment:
        return False
    if get_vendor(args) in ("Ubuntu", "Tanglu"):
        return False
    return True



def auto_nmu(package, maintainer, email, current_maintainer):
    control_maintainer = read_control_field("Maintainer")
    if not control_maintainer:
        return False
    uploaders = read_control_field("Uploaders") or ""
    packager = f"{maintainer} <{email}>"
    known = [control_maintainer] + [u.strip() for u in uploaders.split(",") if u.strip()]
    if "<packages@qa.debian.org>" in control_maintainer:
        return False
    return packager not in known and packager != current_maintainer


def _no_conf_positions(arguments):
    """Return positions of --no-conf/--noconf before a ``--`` terminator."""
    positions = []
    for index, argument in enumerate(arguments):
        if argument == "--":
            break
        if argument in ("--no-conf", "--noconf"):
            positions.append(index)
    return positions


def _read_config_defaults(arguments):
    """Read devscripts configuration, skipping it when --no-conf is first."""
    positions = _no_conf_positions(arguments)
    no_conf_first = bool(positions) and positions[0] == 0
    config = read_config(no_conf=no_conf_first)
    return config, no_conf_first


def main():
    config, no_conf_first = _read_config_defaults(sys.argv[1:])
    parser = argparse.ArgumentParser(
        prog=program_name(),
        description="Python port of the Debian changelog utility dch",
        add_help=False,
    )
    # The real help is printed by usage_text() so it can match dch's layout
    # and report config-file overrides.  argparse still recognises the flags
    # so that option parsing and the --no-conf ordering check stay unchanged.
    parser.add_argument(
        "-h", "--help", action="store_true",
        help="Display this help message and exit",
    )
    parser.add_argument(
        "--version", action="store_true",
        help="Display version information",
    )
    # Positional argument for the changelog entry text
    parser.add_argument(
        "changelog_entry",
        nargs="*",
        help="The changelog entry text (if any)"
    )

    action_group = parser.add_mutually_exclusive_group()
    action_group.add_argument("-a", "--append", action="store_true", help="Append a new entry to the current changelog")
    action_group.add_argument("-i", "--increment", action="store_true", help="Increase the Debian release number")
    action_group.add_argument("-e", "--edit", action="store_true", help="Don't change version/add entry, just open editor")
    action_group.add_argument("-r", "--release", action="store_true", help="Update the changelog timestamp")
    
    # Group: Creation
    create_group = parser.add_argument_group("Creation options")
    create_group.add_argument("--create", action="store_true", help="Create a new changelog")
    create_group.add_argument("--empty", action="store_true", help="Create an empty changelog")

    # Group: Versioning
    version_group = parser.add_argument_group("Version options")
    version_group.add_argument("-v", "--newversion", metavar="VERSION", help="Add a new changelog entry with version number specified")
    version_group.add_argument("-d", "--fromdirname", action="store_true", help="Add a new changelog entry with version taken from the directory name")
    version_group.add_argument("-l", "--local", metavar="SUFFIX", help="Add a suffix to the Debian version number for a local build")
    version_group.add_argument("-b", "--force-bad-version", action="store_true", help="Force a version to be less than the current one")
    version_group.add_argument("--allow-lower-version", metavar="PATTERN", help="Allow a version to be less than the current one if it matches pattern")

    # Group: Distribution and Vendor
    dist_group = parser.add_argument_group("Distribution and Vendor")
    dist_group.add_argument("-D", "--distribution", metavar="DIST", help="Use the specified distribution in the changelog entry")
    dist_group.add_argument("--vendor", metavar="VENDOR", help="Override the distributor ID from dpkg-vendor")
    dist_group.add_argument("-p", "--preserve", action="store_true", help="Preserve the directory name")
    dist_group.add_argument("--no-preserve", action="store_false", dest="preserve", help="Do not preserve the directory name")
    dist_group.add_argument("--force-distribution", action="store_true", help="Force the provided distribution to be used")

    # Group: Upload Types
    upload_group = parser.add_argument_group("Upload types")
    upload_group.add_argument("-n", "--nmu", action="store_true", help="Increment the Debian release number for a non-maintainer upload")
    upload_group.add_argument("--bin-nmu", action="store_true", help="Increment the Debian release number for a binary non-maintainer upload")
    upload_group.add_argument("-U", "--upstream", action="store_true", help="Increment the Debian release number without any appended derivative distribution name")
    upload_group.add_argument("-q", "--qa", action="store_true", help="Increment the Debian release number for a Debian QA Team upload")
    upload_group.add_argument("-R", "--rebuild", action="store_true", help="Increment the Debian release number for a no-change rebuild")
    upload_group.add_argument("-s", "--security", action="store_true", help="Increment the Debian release number for a Debian Security Team upload")
    upload_group.add_argument("--lts", action="store_true", help="Increment the Debian release number for a LTS Security Team upload")
    upload_group.add_argument("--team", action="store_true", help="Increment the Debian release number for a team upload")
    upload_group.add_argument("--bpo", action="store_true", help="Increment the Debian release number for a backports upload")
    upload_group.add_argument("--sloppy", action="store_true", help="Increment the Debian release number for a sloppy upload")
    upload_group.add_argument("--stable", action="store_true", help="Increment the Debian release number for a stable upload")

    # Group: Other parameters
    param_group = parser.add_argument_group("Other parameters")
    param_group.add_argument("-u", "--urgency", metavar="URGENCY", choices=["low", "medium", "high", "critical", "emergency"], help="Urgency of the change")
    param_group.add_argument("-c", "--changelog", metavar="PATH", help="Specify the name of the changelog to use")
    param_group.add_argument("--news", nargs="?", const="debian/NEWS", metavar="NEWSFILE", help="Edit the NEWS file (default debian/NEWS)")
    param_group.add_argument("--newsfile", dest="news", metavar="PATH", help="Specify the name of the newsfile")
    param_group.add_argument("--package", metavar="PACKAGE", help="Specify the package name when using --create")
    param_group.add_argument("--closes", metavar="BUGNUMS", action="append", help="Add entries for closing these bug numbers")
    param_group.add_argument("--query", action="store_true", help="Try contacting the BTS to get bug titles")
    param_group.add_argument("--check-dirname-level", type=int, choices=[0, 1, 2], default=1, help="How much to check directory names")
    param_group.add_argument("--check-dirname-regex", metavar="REGEX", help="What constitutes a matching directory name")
    param_group.add_argument("--date", metavar="DATE", help="Use the specified date in the changelog entry (RFC 5322)")
    param_group.add_argument("--tz", metavar="TZ", help="Timezone for the date")
    param_group.add_argument("--auto-nmu", action="store_true", help="Attempt to intelligently determine NMU")
    param_group.add_argument("--no-auto-nmu", action="store_false", dest="auto_nmu", help="Do not attempt to determine NMU")
    param_group.add_argument("--no-conf", "--noconf", action="store_true", dest="no_conf", help="Don't read devscripts config files (must be the first option)")
    param_group.add_argument("--release-heuristic", choices=["log", "changelog"], default="changelog", help="Select heuristic used to determine if a package has been released")
    param_group.add_argument("-M", "--controlmaint", action="store_true", help="Use maintainer name and email from the debian/control Maintainer field")
    param_group.add_argument("-m", "--maintmaint", action="store_true", help="Don't change the maintainer details")
    param_group.add_argument("-t", "--mainttrailer", action="store_true", dest="mainttrailer", default=None, help="Don't change the trailer line in the changelog")
    param_group.add_argument("--no-mainttrailer", action="store_false", dest="mainttrailer", help="Change the trailer line in the changelog")
    param_group.add_argument("--multimaint", "--multi-maint", action="store_true", dest="multimaint", help="Indicate that multiple maintainers are involved")
    param_group.add_argument("--no-multimaint", "--no-multi-maint", action="store_false", dest="multimaint", help="Do not indicate that multiple maintainers are involved")
    param_group.add_argument("--multimaint-merge", "--multi-maint-merge", action="store_true", dest="multimaint_merge", help="Merge entries into an existing maintainer section")
    param_group.add_argument("--no-multimaint-merge", "--no-multi-maint-merge", action="store_false", dest="multimaint_merge", help="Do not merge entries into an existing maintainer section")
    param_group.add_argument("--force-save-on-release", action="store_true", dest="force_save_on_release", help="Require the editor to save on release")
    param_group.add_argument("--no-force-save-on-release", action="store_false", dest="force_save_on_release", help="Do not require the editor to save on release")
    param_group.add_argument("--no-query", action="store_false", dest="query", help="Do not contact the BTS")

    # Command-line options override these defaults because argparse only
    # changes a value when the option is present.
    parser.set_defaults(
        **{key: value for key, value in config.items() if key != "raw"}
    )

    # Perl consumes --no-conf only when it is the first raw argument.  Check
    # this before parse_args so that --help and --version cannot bypass it.
    no_conf_positions = _no_conf_positions(sys.argv[1:])
    if any(index != 0 for index in no_conf_positions):
        fatal("--no-conf is only acceptable as the first command-line option!")

    args = parser.parse_args()

    if args.no_conf and not no_conf_first:
        fatal("--no-conf is only acceptable as the first command-line option!")

    # dch handles help and version immediately after the --no-conf check,
    # before validating option combinations or urgency values.
    if args.help:
        sys.stdout.write(
            usage_text(modified_config_message(config, no_conf_first))
        )
        return 0
    if args.version:
        sys.stdout.write(version_text())
        return 0

    # Getopt::Long's ``news:s`` treats an explicitly empty value as the
    # default NEWS path.  argparse does the same for ``--news=`` but not for
    # a separate empty argument.
    if args.news is not None and args.news == "":
        args.news = "debian/NEWS"

    # Defaults that depend on other options.
    if args.mainttrailer is None:
        args.mainttrailer = args.release_heuristic == "changelog"
    if args.security or args.lts:
        # dch forces security/LTS uploads to high urgency, overriding an
        # explicit -u value (see the FIXME in the original source).
        args.urgency = "high"

    actions = [
        args.append, args.increment, args.edit, args.release,
        bool(args.newversion), args.fromdirname, args.nmu, args.bin_nmu,
        args.qa, args.rebuild, args.security, args.lts, args.team,
        args.bpo, args.sloppy, args.stable, bool(args.local),
    ]
    if sum(1 for action in actions if action) > 1:
        fatal(
            "Only one of -a, -i, -e, -r, -v, -d, -n/--nmu, --bin-nmu, "
            "-q/--qa, -R/--rebuild, -s/--security, --lts, --team, --bpo, "
            "--sloppy, --stable, -l/--local is allowed;\n"
            "try dch-python --help for more help"
        )

    if args.news and args.closes:
        fatal("--closes should not be used with --news; put bug numbers in the changelog not the NEWS file")
    if args.package and not (args.create or args.increment or args.newversion):
        fatal("--package can only be used with --create, --increment and --newversion")
    if args.package and args.news:
        fatal("--package cannot be used when creating a NEWS file")
    if args.create and args.package and args.fromdirname:
        fatal("Can only use one of --package and -d")
    if args.create and any((
        args.append, args.increment, args.edit, args.release,
        args.force_bad_version, args.allow_lower_version, args.nmu,
        args.bin_nmu, args.qa, args.rebuild, args.security, args.lts,
        args.team, args.bpo, args.sloppy, args.stable, args.local,
    )):
        warn(
            "ignoring -a/-i/-e/-r/-b/--allow-lower-version/-n/--bin-nmu/"
            "-q/--qa/-R/-s/--lts/--team/--bpo/--sloppy/--stable,-l options with --create"
        )

    real_changelog_path = (
        args.changelog or os.environ.get("CHANGELOG") or "debian/changelog"
    )
    changelog_path = args.news if args.news else real_changelog_path
    if changelog_path != "debian/changelog" and not args.news:
        args.check_dirname_level = 0

    entry_text, empty_text = decode_entry_text(args.changelog_entry)
    # Perl distinguishes an empty argument from whitespace-only text: the
    # latter goes through the format machinery and becomes a bare bullet
    # (changelogs) or a blank paragraph (NEWS).
    whitespace_only = bool(entry_text) and not entry_text.strip()
    closes_lines = []
    vendor = get_vendor(args)
    identity_env = read_identity_environment()

    if args.create:
        parent = os.path.dirname(changelog_path) or "."
        if not os.path.isdir(parent):
            fatal(f"Cannot find {parent} directory!\nAre you in the correct directory?")
        if os.path.exists(changelog_path):
            fatal(f"File {changelog_path} already exists!")
        if not os.access(parent, os.W_OK):
            fatal(f"Cannot find {parent} directory!\nAre you in the correct directory?")
        if os.path.exists(changelog_path + ".dch"):
            fatal(
                f"The backup file {changelog_path}.dch already exists --\n"
                "please move it before trying again"
            )
        if args.news and not os.path.isfile("debian/changelog"):
            fatal(f"I can't create {args.news} without debian/changelog present")

        package = "PACKAGE"
        version_str = "VERSION"
        if args.news:
            # dch reads the literal debian/changelog for the NEWS stanza's
            # package and distribution, then reads the real changelog (which
            # may be -c/CHANGELOG) for its version and urgency.  -v and -D
            # are ignored when creating a NEWS file.
            base_data = ChangelogParser("debian/changelog").parse()
            for field, message in (
                ("Source", "No package name in changelog!"),
                ("Version", "No version number in changelog!"),
                ("Distribution", "No distribution in changelog!"),
            ):
                if base_data.get(field, "unknown") == "unknown":
                    fatal(message)
            clog_data = ChangelogParser(real_changelog_path).parse()
            if clog_data.get("Version", "unknown") == "unknown":
                fatal("No version number in changelog!")
            package = base_data["Source"]
            version_str = clog_data["Version"].rstrip("~")
            distribution = (
                UBUNTU_DEVEL_RELEASE
                if vendor == "Ubuntu"
                else base_data["Distribution"]
            )
            urgency = args.urgency or clog_data.get("Urgency", "medium")
        else:
            if args.fromdirname:
                cwd = os.path.basename(os.getcwd())
                match = re.match(
                    r"^([a-z0-9][a-z0-9+.-]+)-([0-9][0-9a-zA-Z+.~:-]*)$",
                    cwd,
                )
                if match:
                    package = match.group(1)
                    version_str = f"{match.group(2)}-1"
                elif re.match(r"^[a-z0-9][a-z0-9+.-]+$", cwd):
                    package = cwd
            if args.package:
                if re.match(r"^[a-z0-9][a-z0-9+.-]+$", args.package):
                    package = args.package
                else:
                    warn(f"illegal package name used with --package: {args.package}")
            if args.newversion:
                version_str = args.newversion

            distribution = args.distribution or "UNRELEASED"
            urgency = args.urgency or "medium"

        # Perl checks -D even for --news --create, where the value is then
        # ignored when building the NEWS header.
        if args.distribution is not None:
            check_distribution(
                args.distribution, args.force_distribution, vendor
            )
        maintainer_name, maintainer_email = resolve_maintainer(
            args, vendor, identity_env, "MAINTAINER", "EMAIL"
        )
        closes_lines = resolve_closes(package, args.closes, args.query)
        date_str = get_date(args)
        create_text_present = bool(entry_text) or whitespace_only

        if args.news:
            header = format_stanza_header(
                package, version_str, distribution, urgency
            )
            new_entry = build_news_entry(
                header, entry_text, maintainer_name, maintainer_email, date_str
            )
        else:
            text_parts = closes_lines + ([entry_text] if entry_text else [])
            # dch adds its placeholder whenever a new stanza has no text and
            # is not --empty, even when --closes supplied other bullets.  A
            # WNPP RFP/ITP query uses "Initial release." itself and suppresses
            # the placeholder.
            initial_release = any(
                line.startswith("Initial release.") for line in closes_lines
            )
            if (
                not entry_text
                and not whitespace_only
                and not args.empty
                and not empty_text
                and not initial_release
            ):
                text_parts.append("Initial release. (Closes: #XXXXXX)")
            if text_parts:
                entry_text = format_entry_parts(text_parts)
            elif whitespace_only:
                # Perl's create branch checks $TEXT before --empty, so a
                # whitespace-only argument still produces the bare bullet.
                entry_text = "  *"
            elif args.empty:
                entry_text = ""
            elif empty_text:
                entry_text = "  * "

            new_entry = (
                f"{package} ({version_str}) {distribution}; urgency={urgency}\n"
            )
            if entry_text:
                new_entry += f"\n{entry_text}\n"
            else:
                # dch prints the header's blank line and the trailer's
                # leading newline separately when --empty suppresses the
                # body, leaving two blank lines before the trailer.
                new_entry += "\n"
            new_entry += (
                f"\n -- {maintainer_name} <{maintainer_email}>  {date_str}\n"
            )

        def render_created(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(new_entry)

        run_pipeline(
            changelog_path,
            render_created,
            line=1,
            text_present=create_text_present,
            empty_text=empty_text,
            closes_present=bool(closes_lines),
            create=True,
            empty_create=args.empty,
            package_known=package != "PACKAGE",
            version_known=version_str != "VERSION",
            release=False,
            force_save_on_release=args.force_save_on_release,
        )
        return 0

    chdir_happened = False
    if changelog_path == "debian/changelog" or args.news:
        while not os.path.isfile(changelog_path):
            parent = os.path.dirname(os.getcwd())
            if parent == os.getcwd():
                fatal(
                    f"Cannot find {changelog_path} anywhere!\n"
                    "Are you in the source code tree?\n"
                    "(You could use --create if you wish to create this file.)"
                )
            os.chdir(parent)
            chdir_happened = True
        if not os.access(changelog_path, os.W_OK):
            fatal(f"{changelog_path} is not writable!")
    else:
        if not os.path.isfile(changelog_path):
            fatal(
                f"Cannot find {changelog_path}!\n"
                "Are you in the correct directory?\n"
                "(You could use --create if you wish to create this file.)"
            )
        if not os.access(changelog_path, os.W_OK):
            fatal(f"{changelog_path} is not writable!")

    backup_path = changelog_path + ".dch"
    if os.path.exists(backup_path):
        fatal(
            f"The backup file {backup_path} already exists --\n"
            "please move it before trying again"
        )

    changelog_parser = (
        NewsParser(changelog_path) if args.news else ChangelogParser(changelog_path)
    )
    data = changelog_parser.parse()
    if data.get("Source", "unknown") == "unknown":
        fatal("No package name in changelog!")
    if data.get("Version", "unknown") == "unknown":
        fatal("No version number in changelog!")
    if data.get("Distribution", "unknown") == "unknown":
        fatal("No distribution in changelog!")
    package = data.get("Source", "unknown")
    if args.package:
        if re.match(r"^[a-z0-9][a-z0-9+.-]+$", args.package):
            package = args.package
        else:
            warn(f"illegal package name used with --package: {args.package}")
    current_distribution = data.get("Distribution", "UNRELEASED")
    news_version_raw = None
    news_base_raw = None
    cl_urgency = None
    if args.news:
        # NEWS versioning and urgency follow the real changelog, while the
        # NEWS file supplies the package, distribution and existing body.
        clog_data = ChangelogParser(real_changelog_path).parse()
        if clog_data.get("Version", "unknown") == "unknown":
            fatal("No version number in changelog!")
        news_base_raw = clog_data["Version"].rstrip("~")
        news_version_raw = data.get("Version", "")
        current_version = DebianVersion(news_base_raw)
        cl_urgency = clog_data.get("Urgency", "medium")
    else:
        current_version = DebianVersion(data.get("Version", "0.0.0"))
        cl_urgency = data.get("Urgency", "medium")
    default_distribution = (
        UBUNTU_DEVEL_RELEASE
        if vendor == "Ubuntu"
        else current_distribution
    )
    if args.append or args.release or args.edit:
        distribution = args.distribution or current_distribution
    else:
        distribution = args.distribution or (
            "UNRELEASED"
            if args.release_heuristic == "changelog"
            else default_distribution
        )
    if args.news:
        urgency = args.urgency or cl_urgency or "medium"
    else:
        urgency = args.urgency or (
            cl_urgency
            if (args.append or args.release or args.edit)
            else "medium"
        )

    # dch automatically chooses an action for NEWS files whenever neither
    # -i nor -a was passed.  This happens even when other upload-type flags
    # are present, and it overrides -e.
    news_auto_action = None
    if args.news and not args.increment and not args.append:
        if (
            news_version_raw == news_base_raw
            and not args.newversion
            and not args.local
        ):
            args.append = True
            news_auto_action = "append"
        else:
            args.increment = True
            news_auto_action = "increment"
        if args.edit:
            args.edit = False

    news_auto_append = news_auto_action == "append"
    explicit_action = any(actions) or news_auto_action is not None

    # dch merges into the existing NEWS stanza when it is still marked
    # UNRELEASED and a version-changing action (-i/-v/-l/-d) is in effect.
    news_merge = bool(
        args.news
        and (args.increment or args.newversion or args.local or args.fromdirname)
        and args.release_heuristic == "changelog"
        and current_distribution == "UNRELEASED"
    )
    if not explicit_action:
        if args.release_heuristic == "log":
            sversion = current_version.as_string()
            if current_version.epoch is not None:
                sversion = sversion.split(":", 1)[1]
            uploads = glob.glob(f"../{package}_{sversion}_*.upload")
            if len(uploads) > 1:
                fatal(
                    "Found more than one appropriate .upload file!\n"
                    "Please use an explicit -a, -i or -v option instead."
                )
            if not uploads:
                args.append = True
            else:
                success = False
                try:
                    with open(uploads[0], "r", encoding="utf-8", errors="ignore") as f:
                        for line in f:
                            if re.match(
                                rf"^(s|Successfully uploaded) (/\S*/)?"
                                rf"{re.escape(package)}_{re.escape(sversion)}_[\w\-+]+\.changes ",
                                line,
                            ):
                                success = True
                                break
                except OSError as exc:
                    fatal(
                        f"Couldn't open .upload file for reading: {exc}\n"
                        "Please use an explicit -a, -i or -v option instead."
                    )
                if success:
                    args.increment = True
                else:
                    warn(
                        "A successful upload of the current version was not logged\n"
                        "in the upload log file; adding log entry to current version."
                    )
                    args.append = True
        elif current_distribution == "UNRELEASED":
            args.append = True
        else:
            args.increment = True

    if args.news and args.append and not args.distribution:
        # An automatic NEWS append keeps the existing NEWS distribution.
        distribution = current_distribution

    existing_maintainer = ""
    existing_email = ""
    default_name = "MAINTAINER"
    default_email = "EMAIL"
    if changelog_parser.footer:
        m = re.match(r"^ -- (.*?) <([^>]+)>", changelog_parser.footer)
        if m:
            existing_maintainer = m.group(1).strip()
            existing_email = m.group(2).strip()
            default_name = existing_maintainer
            default_email = existing_email
    maintainer_name, maintainer_email = resolve_maintainer(
        args, vendor, identity_env, default_name, default_email
    )

    if should_auto_nmu(args, current_distribution):
        if not os.path.isfile("debian/control"):
            fatal("Missing file debian/control")
        current_maintainer = (
            f"{existing_maintainer} <{existing_email}>" if existing_maintainer else ""
        )
        if auto_nmu(package, maintainer_name, maintainer_email, current_maintainer):
            args.nmu = True
            args.append = False

    guessed_distribution = None

    if args.newversion:
        version_str = args.newversion
    elif args.fromdirname:
        cwd = os.path.basename(os.getcwd())
        version_chars = "0-9a-zA-Z+.~"
        if current_version.epoch is not None:
            version_chars += ":"
        if current_version.debian_revision:
            version_chars += "-"
        match = re.match(
            rf"^{re.escape(package)}-([0-9][{version_chars}]*)$", cwd
        )
        if not match:
            fatal(
                "The directory name must be <package>-<version> for -d to work!\n"
                "No underscores allowed!"
            )
        dir_version_str = match.group(1)
        sversion = current_version.as_string()
        if current_version.epoch is not None:
            sversion = sversion.split(":", 1)[1]
        if dir_version_str == current_version.upstream:
            if sversion == current_version.upstream:
                fatal(
                    f"New version taken from directory ({dir_version_str}) is equal to\n"
                    f"the current version number ({current_version.upstream})!"
                )
            warn(
                "Incrementing Debian revision without altering\n"
                "upstream version number."
            )
            next_version = DebianVersion(current_version.as_string())
            version_str = next_version.increment_dirname_revision()
        else:
            version_str = dir_version_str
            if current_version.epoch is not None:
                version_str = f"{current_version.epoch}:{version_str}"
            version_str += "-1"
    elif args.append or args.release or args.edit:
        version_str = current_version.as_string()
    elif args.news:
        # dch deliberately does not bump a NEWS stanza's version for a plain
        # increment; it uses the version from the real changelog instead.
        # Upload types that Perl applies before its NEWS guard still change
        # the version, while --team/-U do not.
        news_upload_flags = any((
            args.nmu, args.bin_nmu, args.qa, args.rebuild, args.security,
            args.lts, args.bpo, args.sloppy, args.stable, args.local,
        ))
        if args.increment and news_upload_flags:
            incrementer = VersionIncrementer(
                current_version, vendor, distribution, current_distribution
            )
            version_str = str(incrementer.increment(
                nmu=args.nmu,
                bin_nmu=args.bin_nmu,
                qa=args.qa,
                rebuild=args.rebuild,
                security=args.security,
                lts=args.lts,
                team=args.team,
                bpo=args.bpo,
                sloppy=args.sloppy,
                stable=args.stable,
                upstream=args.upstream,
                local_suffix=args.local,
            ))
            # dch's NEWS path skips the plain revision bump at the end of its
            # version chain.  For -q and Debian -R the special branch is the
            # only thing that can change the version, so revert when it did
            # not apply.
            if args.qa:
                start, _, _ = split_version_suffix(
                    current_version.as_string()
                )
                if not re.search(r"-(\d+)\.$", start):
                    version_str = current_version.as_string()
            if args.rebuild and vendor not in ("Ubuntu", "Tanglu"):
                version_str = current_version.as_string()
            # In dch's NEWS path only the unconditional backports/stable
            # fallbacks and the LTS branch apply; security distribution
            # guessing lives in the changelog-only branch.  Merging keeps the
            # existing NEWS distribution instead.
            if (
                incrementer.guessed_distribution
                and not args.distribution
                and not news_merge
            ):
                if args.bpo or args.sloppy or args.stable:
                    distribution = incrementer.guessed_distribution
                    guessed_distribution = incrementer.guessed_distribution
                elif args.lts and version_str != current_version.as_string():
                    distribution = incrementer.guessed_distribution
                    guessed_distribution = incrementer.guessed_distribution
        else:
            version_str = current_version.as_string()
    else:
        incrementer = VersionIncrementer(
            current_version, vendor, distribution, current_distribution
        )
        version_str = str(incrementer.increment(
            nmu=args.nmu,
            bin_nmu=args.bin_nmu,
            qa=args.qa,
            rebuild=args.rebuild,
            security=args.security,
            lts=args.lts,
            team=args.team,
            bpo=args.bpo,
            sloppy=args.sloppy,
            stable=args.stable,
            upstream=args.upstream,
            local_suffix=args.local,
        ))
        if incrementer.guessed_distribution and not args.distribution:
            distribution = incrementer.guessed_distribution
        guessed_distribution = incrementer.guessed_distribution

    if args.newversion or args.fromdirname:
        validate_version(current_version.as_string())
        validate_version(version_str)
        if compare_versions(version_str, current_version.as_string()):
            allowed = args.allow_lower_version and re.search(
                args.allow_lower_version, version_str
            )
            if not args.force_bad_version and not allowed:
                fatal(
                    f"New version specified ({version_str}) is less than\n"
                    f"the current version number ({current_version.as_string()})!  Use -b to force."
                )
            warn(
                f"new version ({version_str}) is less than\n"
                f"the current version number ({current_version.as_string()})."
            )

    warn_native_transition(
        current_version.as_string(),
        version_str,
        suppress_new_non_native=args.nmu or args.security,
    )

    # dch merges version-changing actions into the existing submission while
    # the top changelog stanza is still UNRELEASED.
    merge = bool(
        not args.news
        and (args.newversion or args.increment or args.local or args.fromdirname)
        and args.release_heuristic == "changelog"
        and current_distribution == "UNRELEASED"
    )

    if args.release:
        if current_distribution == "UNRELEASED":
            if args.distribution:
                distribution = args.distribution
            else:
                body = (
                    changelog_parser.body
                    if args.news
                    else changelog_parser.changes
                )
                indicator = find_dist_indicator(
                    body,
                    news_version_raw if args.news else current_version.as_string(),
                )
                if indicator:
                    distribution = indicator
                elif vendor == "Ubuntu":
                    distribution = UBUNTU_DEVEL_RELEASE
                else:
                    distribution = (
                        find_previous_distribution(changelog_parser.rest)
                        or "unstable"
                    )
        elif args.distribution:
            warn(
                "ignoring distribution passed to --release as changelog has "
                "already been released"
            )
            distribution = current_distribution

    if args.distribution is not None:
        check_distribution(
            args.distribution, args.force_distribution, vendor
        )
    if args.check_dirname_level == 2 or (
        args.check_dirname_level == 1 and chdir_happened
    ):
        check_dirname(package, args.check_dirname_regex)
    date_str = get_date(args)
    closes_lines = resolve_closes(package, args.closes, args.query)

    text_present = bool(entry_text) or whitespace_only

    def maybe_rename(committed):
        """Rename after a successful copy-back, as dch does at the end."""
        if not committed:
            return
        rename_working_directory(
            package,
            current_version.uversion,
            # dch sets $opt_p for -d to avoid renaming in that case.
            preserve=args.preserve or args.fromdirname,
            create=args.create,
        )

    if args.edit:
        # For NEWS files dch's automatic -a/-i choice overrides -e, so this
        # branch is only reachable for changelogs.  The temporary file is
        # always rendered, even when the entry text suppresses the editor.
        if not args.mainttrailer:
            changelog_parser.update_footer(maintainer_name, maintainer_email, date_str)
        else:
            changelog_parser.refresh_footer()

        def render_edited(path):
            changelog_parser.write(path)

        committed = run_pipeline(
            changelog_path,
            render_edited,
            line=0,
            text_present=text_present,
            empty_text=empty_text,
            closes_present=bool(closes_lines),
            release=False,
            force_save_on_release=args.force_save_on_release,
        )
        maybe_rename(committed)
        return 0

    if args.release:
        if args.multimaint and not args.news:
            changelog_parser.apply_multimaint_label(
                existing_maintainer or None, maintainer_name, True
            )
        changelog_parser.update_header(package, version_str, distribution, urgency)
        if not (args.news and news_auto_append and args.mainttrailer):
            changelog_parser.update_footer(
                maintainer_name, maintainer_email, date_str
            )

        def render_released(path):
            changelog_parser.write(path, normalize_rest=True)

        committed = run_pipeline(
            changelog_path,
            render_released,
            line=1,
            text_present=text_present,
            empty_text=empty_text,
            closes_present=bool(closes_lines),
            release=True,
            force_save_on_release=args.force_save_on_release,
        )
        maybe_rename(committed)
        return 0

    if args.append or merge:
        if args.news:
            # NEWS appends use a free-form paragraph, never a bullet, and
            # always refresh the top stanza from the changelog values.
            changelog_parser.update_header(
                package, version_str, distribution, urgency
            )
            changelog_parser.append_paragraph(entry_text)
            if not args.mainttrailer:
                changelog_parser.update_footer(
                    maintainer_name, maintainer_email, date_str
                )

            def render_news_append(path):
                changelog_parser.write(path, normalize_rest=True)

            news_append_line = top_stanza_footer_line(changelog_parser)
            if not text_present and not empty_text:
                # Perl prints the new NEWS paragraph and increments $line
                # before starting the editor.
                news_append_line += 1
            committed = run_pipeline(
                changelog_path,
                render_news_append,
                line=news_append_line,
                text_present=text_present,
                empty_text=empty_text,
                closes_present=False,
                release=False,
                force_save_on_release=args.force_save_on_release,
            )
            maybe_rename(committed)
            return 0

        text_parts = closes_lines + ([entry_text] if entry_text else [])
        if text_parts:
            entry_lines = format_entry_parts(text_parts).splitlines()
        elif empty_text:
            entry_lines = []
        elif whitespace_only:
            entry_lines = ["  *"]
        else:
            entry_lines = ["  * "]
        if merge or args.distribution or args.urgency:
            changelog_parser.update_header(package, version_str, distribution, urgency)
        added_block = changelog_parser.append_to_top(
            entry_lines,
            maintainer=maintainer_name,
            existing_maintainer=existing_maintainer or None,
            multimaint=args.multimaint,
            multimaint_merge=args.multimaint_merge,
            add_block=bool(
                closes_lines or entry_text or args.news or not empty_text
            ),
        )
        # Perl only preserves the old trailer for -a (with --mainttrailer);
        # version-changing merges always get the new maintainer and date.
        if args.mainttrailer and args.append:
            changelog_parser.refresh_footer()
        else:
            changelog_parser.update_footer(
                maintainer_name, maintainer_email, date_str
            )

        def render_append(path):
            changelog_parser.write(path, normalize_rest=True)

        append_line = top_stanza_footer_line(changelog_parser)
        if added_block:
            # Perl advances the editor line past the inserted maintainer
            # header.
            append_line += 2
        committed = run_pipeline(
            changelog_path,
            render_append,
            line=append_line,
            text_present=text_present,
            empty_text=empty_text,
            closes_present=bool(closes_lines),
            release=False,
            force_save_on_release=args.force_save_on_release,
        )
        maybe_rename(committed)
        return 0

    header = format_stanza_header(
        package, version_str, distribution, urgency, binary_only=args.bin_nmu
    )
    if args.news:
        if news_merge:
            # Keep the existing UNRELEASED stanza and merge the new text and
            # version into it, as dch does for -i/-v/-l/-d.
            changelog_parser.update_header(
                package, version_str, distribution, urgency
            )
            changelog_parser.append_paragraph(entry_text)
            if not (news_auto_append and args.mainttrailer):
                changelog_parser.update_footer(
                    maintainer_name, maintainer_email, date_str
                )

            def render_entry(path):
                changelog_parser.write(path, normalize_rest=True)
        elif empty_text:
            # An explicit empty argument suppresses even the placeholder
            # body line in a fresh NEWS stanza.
            new_entry = (
                f"{header}\n\n\n"
                f" -- {maintainer_name} <{maintainer_email}>  {date_str}\n"
            )

            def render_entry(path):
                changelog_parser.prepend_entry(new_entry, path)
        else:
            new_entry = build_news_entry(
                header, entry_text, maintainer_name, maintainer_email, date_str
            )

            def render_entry(path):
                changelog_parser.prepend_entry(new_entry, path)
    else:
        text_parts = closes_lines + ([entry_text] if entry_text else [])
        if text_parts:
            entry_text = format_entry_parts(text_parts)
        elif empty_text:
            entry_text = ""
        elif whitespace_only:
            entry_text = "  *"
        else:
            entry_text = "  * "
        boilerplate_lines = build_boilerplate(
            args, vendor, guessed_distribution
        )
        new_entry = f"{header}\n\n"
        if boilerplate_lines:
            new_entry += "\n".join(boilerplate_lines) + "\n"
        # Perl prints the trailer after the body.  With no body at all the
        # header's blank line is followed directly by the trailer's leading
        # newline, so emit only one separator newline.
        if entry_text:
            new_entry += f"{entry_text}\n\n"
        else:
            new_entry += "\n"
        new_entry += (
            f" -- {maintainer_name} <{maintainer_email}>  {date_str}\n"
        )

        def render_entry(path):
            changelog_parser.append_entry(new_entry, path)

    committed = run_pipeline(
        changelog_path,
        render_entry,
        line=1,
        text_present=text_present,
        empty_text=empty_text,
        closes_present=bool(closes_lines),
        release=False,
        force_save_on_release=args.force_save_on_release,
    )
    maybe_rename(committed)
    return 0

if __name__ == "__main__":
    sys.exit(main())
