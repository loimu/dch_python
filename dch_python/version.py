import re

from .errors import fatal


class VersionParseError(ValueError):
    """Raised when the dch version suffix pattern cannot be matched."""


def version_is_valid(version):
    """Return whether *version* is valid according to Dpkg::Version rules."""
    if not version:
        return False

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

    if not epoch or not upstream or not revision:
        return False
    if re.match(r"^[^0-9]", upstream):
        return False
    if re.search(r"[^-+:.0-9a-zA-Z~]", version):
        return False
    if not re.match(r"^[0-9]*$", epoch):
        return False
    return True


def split_version_suffix(version: str):
    """Split a version like Perl's ``(.*?)([a-yA-Y][a-zA-Z]*|\\d+)([+~])?$``.

    Returns ``(start, end, extra)``.  ``end`` is the component which the
    original dch increments; ``extra`` is a trailing ``+`` or ``~`` which is
    preserved for most actions.
    """
    match = re.search(
        r"(.*?)([a-yA-Y][a-zA-Z]*|\d+)([+~])?$", version, re.IGNORECASE
    )
    if not match:
        raise VersionParseError(f"Error parsing version number: {version}")
    return match.group(1), match.group(2), match.group(3) or ""


def increment_version_token(token: str) -> str:
    """Increment a version token using Perl's ``++`` semantics.

    Numeric tokens are incremented as decimal strings (leading zeroes are
    retained).  Alphabetic tokens use Perl's "magic" string increment, e.g.
    ``z -> aa`` and ``Zz -> AAa``.
    """
    if token.isdigit():
        incremented = str(int(token) + 1)
        if len(token) > 1 and token.startswith("0"):
            incremented = incremented.zfill(len(token))
        return incremented

    if not token or not token.isalpha() or not token.isascii():
        raise VersionParseError(f"Error parsing version number: {token}")

    characters = list(token)
    index = len(characters) - 1
    while index >= 0:
        character = characters[index]
        if "a" <= character < "z":
            characters[index] = chr(ord(character) + 1)
            return "".join(characters)
        if character == "z":
            characters[index] = "a"
            index -= 1
            continue
        if "A" <= character < "Z":
            characters[index] = chr(ord(character) + 1)
            return "".join(characters)
        if character == "Z":
            characters[index] = "A"
            index -= 1
            continue
        raise VersionParseError(f"Error parsing version number: {token}")

    # The whole token carried (e.g. "z" -> "aa", "Z" -> "AA").
    prefix = "A" if token[0].isupper() else "a"
    return prefix + "".join(characters)


class DebianVersion:
    """
  Class to represent and manipulate Debian version numbers.
  Handles epoch, upstream, and debian_revision.
  """
    def __init__(self, version_str: str):
        self.original_string = version_str
        self.epoch = None
        self.upstream = ""
        self.debian_revision = ""
        self._parse(version_str)

    def _parse(self, version_str: str):
        """
        Parses the version string into epoch, upstream, and debian_revision.
        """
        working_version = version_str

        # 1. Extract Epoch
        epoch_match = re.match(r"^(\d+):(.*)$", working_version)
        if epoch_match:
            self.epoch = epoch_match.group(1)
            working_version = epoch_match.group(2)

        # 2. Extract Debian Revision (the part after the LAST hyphen)
        if "-" in working_version:
            parts = working_version.rsplit("-", 1)
            self.upstream = parts[0]
            self.debian_revision = parts[1]
        else:
            self.upstream = working_version
            self.debian_revision = ""

    def _set_version(self, version_str: str) -> None:
        """Replace this object's parsed components with a new version."""
        self.original_string = version_str
        self.epoch = None
        self.upstream = ""
        self.debian_revision = ""
        self._parse(version_str)

    @property
    def sversion(self) -> str:
        """The full version without the epoch, like Perl's $SVERSION."""
        version = self.as_string()
        if self._has_epoch():
            return version.split(":", 1)[1]
        return version

    @property
    def uversion(self) -> str:
        """The upstream version without epoch, like Perl's $UVERSION."""
        if self.debian_revision:
            return self.sversion.rsplit("-", 1)[0]
        return self.sversion

    def increment_debian_revision(self, suffix: str = None) -> str:
        """
        Increment the version using dch's start/end/extra algorithm.

        Without a suffix, the final component of the complete version is
        incremented, trailing ``+``/``~`` characters are retained, and an
        existing NMU revision such as ``1.0-1.1`` is folded into a plain
        revision increment (``1.0-2``).  The suffix form is retained for the
        upload-type rules implemented in :mod:`dch_python.logic`.
        """
        if suffix is not None:
            # Upload-type suffix handling is replaced by the full upload rules
            # in the version-increment engine.
            if not self.debian_revision:
                new_rev = "1"
            else:
                match = re.match(r"^(\d+)(.*)$", self.debian_revision)
                if match:
                    num = int(match.group(1))
                    rest = match.group(2)
                    new_rev = f"{num + 1}{rest}"
                else:
                    new_rev = f"{self.debian_revision}1"

            if "+" in new_rev:
                parts = new_rev.split("+", 1)
                new_rev = f"{parts[0]}+{suffix}"
            else:
                new_rev = f"{new_rev}+{suffix}"

            self.debian_revision = new_rev
            return self.as_string()

        version = self.as_string()
        try:
            start, end, extra = split_version_suffix(version)
            end = increment_version_token(end)
        except VersionParseError:
            fatal(f"Error parsing version number: {version}")

        # Fold an NMU revision ("1.0-1.1") into the next real revision.
        match = re.match(r"(.*?)-(\d+)\.$", start)
        if match:
            start = "{}-{}".format(
                match.group(1), increment_version_token(match.group(2))
            )
            end = ""

        self._set_version(start + end + extra)
        return self.as_string()

    def increment_dirname_revision(self) -> str:
        """Increment the last component for dch's ``-d`` path.

        Perl's ``-d`` branch increments the final version component directly
        instead of folding an NMU revision such as ``1.0-1.1`` into
        ``1.0-2``.  A trailing ``+``/``~`` leaves no component Perl can
        increment, so the original aborts with this message.
        """
        version = self.as_string()
        try:
            start, end, extra = split_version_suffix(version)
            if extra or not end:
                raise VersionParseError(version)
            end = increment_version_token(end)
        except VersionParseError:
            fatal("Cannot determine new Debian revision; please use -v option!")

        self._set_version(start + end)
        return self.as_string()

    def as_string(self, new_debian_revision: str = None) -> str:
        """
        Returns the full version string.
        """
        epoch_str = f"{self.epoch}:" if self._has_epoch() else ""
        rev = new_debian_revision if new_debian_revision is not None else self.debian_revision
        rev_str = f"-{rev}" if rev else ""
        return f"{epoch_str}{self.upstream}{rev_str}"

    def _has_epoch(self) -> bool:
        return self.epoch is not None

    def __str__(self) -> str:
        return self.as_string()

    def is_native(self) -> bool:
        return not self.debian_revision
