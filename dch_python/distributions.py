"""Debian and Ubuntu distribution information helpers."""

import os
import re

# dch's Ubuntu release path hardcodes the then-current development release.
# Keep the same value as the reviewed Perl version rather than deriving it
# from distro-info, which would change the output of an existing installation.
UBUNTU_DEVEL_RELEASE = "resolute"

_FALLBACK_DEBIAN_RELEASES = {
    "buzz", "rex", "bo", "hamm", "slink", "potato", "woody", "sarge",
    "etch", "lenny", "squeeze", "wheezy", "jessie", "stretch", "buster",
    "bullseye", "bookworm", "trixie", "forky", "duke", "sid", "rc-buggy",
}

_FALLBACK_UBUNTU_RELEASES = {
    "warty", "hoary", "breezy", "dapper", "edgy", "feisty", "gutsy",
    "hardy", "intrepid", "jaunty", "karmic", "lucid", "maverick", "natty",
    "oneiric", "precise", "quantal", "raring", "saucy", "trusty", "utopic",
    "vivid", "wily", "xenial", "yakkety", "zesty", "artful", "bionic",
    "cosmic", "disco", "eoan", "focal", "groovy", "hirsute", "impish",
    "jammy", "kinetic", "lunar", "mantic", "noble", "oracular", "plucky",
    "questing", "resolute", "stonking", "tenacious",
}

_FALLBACK_UBUNTU_SUPPORTED = [
    "jammy", "noble", "resolute", "stonking", "tenacious",
]

_debian_info = None
_ubuntu_info = None
_info_loaded = False

# Dpkg::Vendor reads vendor metadata from $Dpkg::CONFDIR/origins.  Debian's
# dpkg uses /etc/dpkg/origins on every supported system; DPKG_ORIGINS_DIR is
# the module and dpkg-vendor override.
_DPKG_ORIGINS_DIR = "/etc/dpkg/origins"


def _origins_dir():
    """Return the dpkg origins directory, honoring DPKG_ORIGINS_DIR."""
    return os.environ.get("DPKG_ORIGINS_DIR") or _DPKG_ORIGINS_DIR


def _vendor_file_names(vendor):
    """Return the filenames Dpkg::Vendor::get_vendor_file() tries."""
    separated = re.sub(r"[^A-Za-z0-9]+", "-", vendor)
    names = [
        separated.lower(),
        separated,
        separated[:1].upper() + separated[1:].lower(),
        separated[:1].upper() + separated[1:],
    ]
    unique = []
    for name in names:
        if name and name not in unique:
            unique.append(name)
    return unique


def _parse_control_fields(path):
    """Read a dpkg control-format file into a field dictionary.

    Vendor origin files are ordinary control files.  Dpkg::Control strips
    trailing whitespace, ignores comments, joins continuation lines, and
    keeps field names as written.
    """
    fields = {}
    current = None
    started = False
    try:
        with open(
            path, "r", encoding="utf-8", errors="surrogateescape"
        ) as handle:
            for raw_line in handle:
                line = raw_line.rstrip()
                if not started and not line:
                    continue
                if line.startswith("#"):
                    continue
                started = True
                if line[:1].isspace():
                    if current is not None:
                        fields[current] += "\n" + line[1:]
                    continue
                name, separator, value = line.partition(":")
                if not separator:
                    continue
                name = name.rstrip()
                if not name or any(char.isspace() for char in name):
                    continue
                fields[name] = value.lstrip()
                current = name
    except OSError:
        return None
    return fields


def vendor_info(vendor=None):
    """Return parsed origins fields for *vendor*.

    This mirrors Dpkg::Vendor::get_vendor_info(): an omitted or empty vendor
    means the ``default`` origins file, and field names stay case-sensitive.
    """
    vendor = vendor or "default"
    origins = _origins_dir()
    for name in _vendor_file_names(vendor):
        path = os.path.join(origins, name)
        if os.path.exists(path):
            return _parse_control_fields(path)
    return None


def current_vendor():
    """Return the current dpkg vendor like Dpkg::Vendor::get_current_vendor.

    The original dch imports this function from Dpkg::Vendor.  It checks
    DEB_VENDOR when that variable exists, then falls back to the
    origins/default file.  None means no vendor metadata is available; dch
    then falls back to Debian.
    """
    if "DEB_VENDOR" in os.environ:
        info = vendor_info(os.environ["DEB_VENDOR"])
        if info is not None:
            return info.get("Vendor")
    info = vendor_info()
    if info is not None:
        return info.get("Vendor")
    return None


def _load_distro_info():
    """Load the optional ``distro_info`` module once."""
    global _debian_info, _ubuntu_info, _info_loaded
    if _info_loaded:
        return
    _info_loaded = True
    try:
        from distro_info import DebianDistroInfo, UbuntuDistroInfo
    except ImportError:
        return
    try:
        _debian_info = DebianDistroInfo()
    except Exception:
        _debian_info = None
    try:
        _ubuntu_info = UbuntuDistroInfo()
    except Exception:
        _ubuntu_info = None


def debian_release_valid(release):
    """Return whether *release* is a known Debian release name."""
    _load_distro_info()
    if _debian_info is not None:
        try:
            return bool(_debian_info.valid(release))
        except Exception:
            pass
    return release in _FALLBACK_DEBIAN_RELEASES


def ubuntu_release_valid(release):
    """Return whether *release* is a known Ubuntu release name."""
    _load_distro_info()
    if _ubuntu_info is not None:
        try:
            return bool(_ubuntu_info.valid(release))
        except Exception:
            pass
    return release in _FALLBACK_UBUNTU_RELEASES


def ubuntu_supported_releases():
    """Return the supported Ubuntu release names in release order."""
    _load_distro_info()
    if _ubuntu_info is not None:
        try:
            return list(_ubuntu_info.supported())
        except Exception:
            pass
    return list(_FALLBACK_UBUNTU_SUPPORTED)


def ubuntu_distro_info_available():
    """Return whether Ubuntu release metadata from distro-info is usable."""
    _load_distro_info()
    return _ubuntu_info is not None


def debian_backports():
    """Return the current ``oldstable`` and ``stable`` backports.

    dch accepts exactly the backports for the current oldstable and stable
    releases, in that order, and appends them to its invalid-distribution
    warning.  ``None`` means that distro-info is unavailable, so dch cannot
    determine either name.
    """
    _load_distro_info()
    if _debian_info is None:
        return None
    releases = []
    try:
        oldstable = _debian_info.old()
    except Exception:
        oldstable = None
    if oldstable:
        releases.append(f"{oldstable}-backports")
    try:
        stable = _debian_info.stable()
    except Exception:
        stable = None
    if stable:
        releases.append(f"{stable}-backports")
    return releases


def infer_vendor(distribution):
    """Infer Debian or Ubuntu from a distribution name, as dch does."""
    if not distribution:
        return None
    release = distribution.split("-", 1)[0]
    if debian_release_valid(release):
        return "Debian"
    if ubuntu_release_valid(release):
        return "Ubuntu"
    return None
