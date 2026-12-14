"""Upload-type boilerplate for newly created changelog stanzas."""

import subprocess


def get_build_arch():
    """Return the Debian build architecture, or an empty string if unknown.

    The original dch uses qx/dpkg-architecture -qDEB_BUILD_ARCH/ and
    chomp(), so only one trailing newline is removed and the command's exit
    status is ignored.  Leaving stderr inherited also matches qx, which lets
    a failing dpkg-architecture report its own diagnostics.
    """
    try:
        result = subprocess.run(
            ["dpkg-architecture", "-qDEB_BUILD_ARCH"],
            stdout=subprocess.PIPE,
            check=False,
        )
    except FileNotFoundError:
        return ""
    # Read bytes and decode manually: text mode would translate CRLF, while
    # Perl's qx and chomp only remove the final LF.
    arch = result.stdout.decode("utf-8", "surrogateescape")
    if arch.endswith("\n"):
        arch = arch[:-1]
    return arch


def build_boilerplate(args, vendor, guessed_distribution=None):
    """Return the boilerplate lines for the selected upload type.

    The original dch uses an if/elsif chain, so at most one upload type
    contributes boilerplate.  NEWS entries never receive any.
    """
    if args.news:
        return []

    if args.nmu:
        return ["  * Non-maintainer upload."]

    if args.bin_nmu:
        arch = get_build_arch()
        return [
            "  * Binary-only non-maintainer upload for "
            f"{arch}; no source changes."
        ]

    if args.qa:
        return ["  * QA upload."]

    if args.security:
        if vendor in ("Ubuntu", "Tanglu"):
            return ["  * SECURITY UPDATE:", "  * References"]
        return ["  * Non-maintainer upload by the Security Team."]

    if args.lts:
        return ["  * Non-maintainer upload by the LTS Security Team."]

    if args.team:
        return ["  * Team upload."]

    if args.bpo or args.sloppy:
        return [f"  * Rebuild for {guessed_distribution}."]

    return []
