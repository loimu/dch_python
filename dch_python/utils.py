"""Shared file, process, and identity helpers."""

import os
import subprocess

from .errors import warn

MAILNAME_PATH = "/etc/mailname"

# Variables dch reads and validates before choosing the maintainer identity.
_IDENTITY_ENVIRONMENT = ("DEBFULLNAME", "NAME", "DEBEMAIL", "EMAIL", "UBUMAIL")


def read_utf8_text(path: str) -> str:
    """Read a text file as UTF-8, preserving invalid bytes.

    Perl's ``use open ':utf8'`` warns about bytes which do not map to
    Unicode but keeps copying them verbatim.  Decoding with
    ``surrogateescape`` gives the same byte-preserving behaviour, and the
    warning keeps the diagnostic visible without reproducing Perl's form
    padding corruption for malformed content.
    """
    with open(path, "rb") as f:
        data = f.read()
    text = data.decode("utf-8", "surrogateescape")
    invalid = sorted({
        ord(char) - 0xDC00
        for char in text
        if 0xDC80 <= ord(char) <= 0xDCFF
    })
    for byte in invalid:
        warn(f'utf8 "\\x{byte:02X}" does not map to Unicode in {path}')
    return text


def write_utf8_text(path: str, text: str) -> None:
    """Write UTF-8 while restoring bytes preserved by surrogateescape."""
    with open(path, "wb") as f:
        f.write(text.encode("utf-8", "surrogateescape"))


def decode_utf8(value: str) -> str:
    """Decode Latin-1-style byte-preserving text the way decode_utf8() does.

    Python decodes environment and passwd strings with ``surrogateescape``,
    so invalid bytes appear as lone surrogates.  Perl's ``decode_utf8`` uses
    the default check mode, which replaces malformed bytes with U+FFFD
    instead of rejecting the value.
    """
    return value.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def read_identity_environment():
    """Return the maintainer identity variables accepted by dch.

    This mirrors dch's ``check_env_utf8()``.  Variables are decoded with
    Perl's replacement semantics, empty variables are treated as unset, and
    a non-empty value which decodes to Perl's false string "0" is reported
    and ignored (the original tests decode_utf8()'s return value directly).
    The original checks DEBFULLNAME, NAME, DEBEMAIL, EMAIL and UBUMAIL in
    that order.
    """
    values = {}
    environb = getattr(os, "environb", None)
    for name in _IDENTITY_ENVIRONMENT:
        if name not in os.environ:
            continue
        if environb is not None:
            raw = environb.get(os.fsencode(name))
            if raw is None or raw == b"":
                continue
            value = raw.decode("utf-8", "replace")
        else:
            value = os.environ[name]
            if value == "":
                continue
            value = decode_utf8(value)
        if value == "0":
            warn(f"environment variable {name} not UTF-8 encoded; ignoring")
            continue
        values[name] = value
    return values


def read_mailname():
    """Return the first line of /etc/mailname, or None."""
    try:
        with open(
            MAILNAME_PATH, "r", encoding="utf-8", errors="surrogateescape"
        ) as handle:
            address = handle.readline()
    except OSError:
        return None
    if address.endswith("\n"):
        address = address[:-1]
    return address or None


def fqdn_hostname():
    """Return ``hostname --fqdn`` output, or None when the command fails."""
    try:
        result = subprocess.run(
            ["hostname", "--fqdn"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    address = result.stdout.decode("utf-8", "surrogateescape")
    if address.endswith("\n"):
        address = address[:-1]
    return address or None


def get_passwd_info():
    """Return the passwd user name and full-name field for this uid."""
    try:
        import pwd

        user = pwd.getpwuid(os.getuid())
        return user.pw_name, user.pw_gecos
    except (ImportError, KeyError):
        return None, None
