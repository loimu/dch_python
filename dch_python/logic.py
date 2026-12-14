import re

from .version import (
    DebianVersion,
    VersionParseError,
    increment_version_token,
    split_version_suffix,
)
from .errors import fatal

# Debian release numbers and codenames, mirroring the original dch.
# These will become dynamic when the vendor/distribution detection is ported.
DEBIAN_DISTS = {
    10: "buster",
    11: "bullseye",
    12: "bookworm",
    13: "trixie",
    14: "forky",
}
LATEST_DIST = 13
OLD_DIST = 12
LTS_DIST = 11


def _add_point_one(token: str) -> str:
    """Mirror Perl's ``$end += 0.1`` for an NMU revision component."""
    if token.isdigit():
        return f"{int(token)}.1"
    # Perl treats a non-numeric component as zero when adding 0.1.
    return "0.1"


class VersionIncrementer:
    """
    Handles the complex logic of incrementing Debian versions based on various flags.
    """
    def __init__(self, current_version: DebianVersion, vendor: str,
                 distribution: str, current_distribution: str = None):
        self.current_version = current_version
        self.vendor = vendor
        self.distribution = distribution
        self.current_distribution = current_distribution or distribution
        # Distribution inferred from the upload type, or None.
        self.guessed_distribution = None

    def increment(self,
                  nmu: bool = False,
                  bin_nmu: bool = False,
                  qa: bool = False,
                  rebuild: bool = False,
                  security: bool = False,
                  lts: bool = False,
                  team: bool = False,
                  bpo: bool = False,
                  sloppy: bool = False,
                  stable: bool = False,
                  upstream: bool = False,
                  local_suffix: str = None,
                  new_version: str = None,
                  from_dirname: str = None) -> DebianVersion:
        """
        Determines the next version based on the provided flags.

        All upload-type flags are forwarded to :meth:`_apply_upload_type`;
        the full version rules for each type are implemented there.
        ``upstream`` is a modifier for the Ubuntu/Tanglu derivative rules.
        """
        
        # 1. If a new version is explicitly provided, use it.
        if new_version:
            return DebianVersion(new_version)

        # 2. Create a working version object
        next_version = DebianVersion(self.current_version.as_string())
        self.guessed_distribution = None

        # 3. Local uploads have their own suffix rule and are mutually
        #    exclusive with the upload-type flags in the CLI.
        if local_suffix:
            self._apply_local_suffix(next_version, local_suffix)
            return next_version

        # 4. Handle different upload types
        self._apply_upload_type(
            next_version,
            nmu=nmu,
            bin_nmu=bin_nmu,
            qa=qa,
            rebuild=rebuild,
            security=security,
            lts=lts,
            team=team,
            bpo=bpo,
            sloppy=sloppy,
            stable=stable,
            upstream=upstream,
        )

        return next_version

    def _apply_upload_type(self, version: DebianVersion, nmu: bool,
                           bin_nmu: bool, qa: bool, rebuild: bool,
                           security: bool, lts: bool, team: bool, bpo: bool,
                           sloppy: bool, stable: bool, upstream: bool) -> None:
        """Apply the original dch start/end/extra upload rules."""
        source = version.as_string()
        try:
            start, end, extra = split_version_suffix(source)
        except VersionParseError:
            fatal(f"Error parsing version number: {source}")

        useextra = False
        native = self.current_version.is_native()
        is_ubuntu = self.vendor == "Ubuntu"
        is_tanglu = self.vendor == "Tanglu"
        plain_increment = not any((
            nmu, bin_nmu, qa, rebuild, security, lts, team, bpo, sloppy,
            stable,
        ))

        if (
            (nmu or security)
            and not is_ubuntu
            and not is_tanglu
            and (
                (native and "+nmu" not in start)
                or (not native and not start.endswith("."))
            )
        ):
            # NMU/security upload: native packages get +nmu1, non-native
            # packages get an extra numeric component (1 -> 1.1).
            if native:
                end += "+nmu1"
            else:
                end = _add_point_one(end)
        elif bin_nmu and "+b" not in start:
            end += "+b1"
        elif qa:
            match = re.match(r"(.*?)-(\d+)\.$", start)
            if match:
                # Drop the NMU revision when doing a QA upload.
                start = "{}-{}".format(
                    match.group(1), increment_version_token(match.group(2))
                )
                end = ""
            else:
                end = increment_version_token(end)
        elif (
            rebuild
            and is_ubuntu
            and "build" not in start
            and "ubuntu" not in start
        ):
            if end.endswith("ubuntu"):
                # Separate an ubuntu-native rebuild into ubuntu.build1.
                end += "."
            end += "build1"
        elif (
            rebuild
            and is_tanglu
            and not re.search(r"(b\d+)$", start + end)
            and "tanglu" not in start
        ):
            end += "b1"
        elif bpo and not re.search(r"~bpo[0-9]+\+$", start):
            end += f"~bpo{LATEST_DIST}+1"
        elif sloppy and not re.search(r"~bpo[0-9]+\+$", start):
            end += f"~bpo{OLD_DIST}+1"
        elif stable and not re.search(r"\+deb\d+u", start):
            end += f"+deb{LATEST_DIST}u1"
        elif lts and not re.search(r"\+deb\d+u", start):
            end += f"+deb{LTS_DIST}u1"
            self.guessed_distribution = (
                f"{DEBIAN_DISTS[LTS_DIST]}-security"
            )
        else:
            # Ubuntu/Tanglu add a derivative suffix for normal increment and
            # security uploads unless -U/--upstream was requested.
            if (
                (plain_increment or security)
                and is_ubuntu
                and not re.search(r"(ubuntu|~ppa)(\d+\.)*$", start)
                and not upstream
            ):
                start, end = self._ubuntu_increment(start, end, source)
            elif (
                (plain_increment or security)
                and is_tanglu
                and not re.search(r"(tanglu)(\d+\.)*$", start)
                and not upstream
            ):
                start, end = self._tanglu_increment(start, end)
            else:
                end = increment_version_token(end)

            # Guess the target distribution from a stable/security/backport
            # version, falling back to the previous changelog distribution.
            if stable or bpo or sloppy or security or lts:
                self._guess_distribution(
                    start,
                    security=security,
                    lts=lts,
                    bpo=bpo,
                    sloppy=sloppy,
                    stable=stable,
                )

            # Fold an NMU revision into the next real revision, except for
            # NMU/security uploads and the Ubuntu/Tanglu derivative rules.
            if not (security or nmu or is_ubuntu or is_tanglu):
                match = re.match(r"(.*?)-(\d+)\.$", start)
                if match:
                    start = "{}-{}".format(
                        match.group(1),
                        increment_version_token(match.group(2)),
                    )
                    end = ""

            if not (qa or bpo or sloppy or stable):
                useextra = True

        # Default distributions for upload types whose branch did not set one.
        if bpo and not self.guessed_distribution:
            self.guessed_distribution = (
                f"{DEBIAN_DISTS[LATEST_DIST]}-backports"
            )
        if sloppy and not self.guessed_distribution:
            self.guessed_distribution = (
                f"{DEBIAN_DISTS[OLD_DIST]}-backports-sloppy"
            )
        if stable and not self.guessed_distribution:
            self.guessed_distribution = DEBIAN_DISTS[LATEST_DIST]

        new_version = start + end
        if useextra:
            new_version += extra
        version._set_version(new_version)

    def _apply_local_suffix(self, version: DebianVersion, suffix: str) -> None:
        """Apply the ``-l/--local`` suffix rule."""
        source = version.as_string()
        try:
            start, end, extra = split_version_suffix(source)
        except VersionParseError:
            fatal(f"Error parsing version number: {source}")

        if suffix not in start:
            end += suffix + "1"
            new_version = start + end
        else:
            # Already local: behave like a plain increment, including folding
            # an NMU revision, but dch's local rule does not preserve a
            # trailing '+' or '~'.
            match = None
            if self.vendor not in ("Ubuntu", "Tanglu"):
                match = re.match(r"(.*?)-(\d+)\.$", start)
            if match:
                start = "{}-{}".format(
                    match.group(1), increment_version_token(match.group(2))
                )
                end = ""
            else:
                end = increment_version_token(end)
            new_version = start + end

        version._set_version(new_version)

    @staticmethod
    def _ubuntu_increment(start: str, end: str, source: str):
        """Apply the Ubuntu derivative suffix/rebuild rules."""
        match = re.search(r"(.*?)(ubuntu)?(\.?build)", start)
        if match:
            # Drop an existing buildX suffix in favour of ubuntu/ubuntu1.
            start = match.group(1)
            end = match.group(2) or ""

        tail = re.match(r"(.*?)(\d+)$", start, re.IGNORECASE)
        if end.startswith("ubuntu") and tail:
            if "-" in source:
                fatal(
                    f"Version {source} suffix indicates native Ubuntu package, "
                    "but the included '-' suggests the contrary. "
                    "Perhaps you're missing a digit behind 'ubuntu'?"
                )
            start = tail.group(1) + increment_version_token(tail.group(2))
        else:
            end += "ubuntu1"
        return start, end

    @staticmethod
    def _tanglu_increment(start: str, end: str):
        """Apply the Tanglu derivative suffix/rebuild rules."""
        if re.search(r"(b\d+)$", start + end):
            # Drop a bX suffix in favour of tanglu1.
            start = re.sub(r"b$", "", start)
            end = ""
        end += "tanglu1"
        return start, end

    def _guess_distribution(self, start: str, security: bool, lts: bool,
                            bpo: bool, sloppy: bool, stable: bool) -> None:
        """Infer the distribution from the previous stable/backport version."""
        match = re.match(r"^.*[+~](?:deb|bpo)(\d+)(?:u\+)$", start)
        if match and int(match.group(1)) in DEBIAN_DISTS:
            codename = DEBIAN_DISTS[int(match.group(1))]
            if security or lts:
                self.guessed_distribution = f"{codename}-security"
            elif bpo:
                self.guessed_distribution = f"{codename}-backports"
            elif sloppy:
                self.guessed_distribution = (
                    f"{DEBIAN_DISTS[OLD_DIST]}-backports-sloppy"
                )
            elif stable:
                self.guessed_distribution = codename
        elif security:
            self.guessed_distribution = (
                f"{DEBIAN_DISTS[LATEST_DIST]}-security"
            )
        elif lts:
            self.guessed_distribution = (
                f"{DEBIAN_DISTS[LTS_DIST]}-security"
            )
        else:
            self.guessed_distribution = self.current_distribution

