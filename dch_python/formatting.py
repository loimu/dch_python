"""Perl-format-compatible filling for changelog and NEWS entries.

dch writes new changelog and NEWS text through Perl ``format`` pictures.  A
filled field wraps on spaces and hyphens, keeps internal runs of whitespace,
and treats a carriage return as a hard line break.  This module reproduces
that behaviour without Perl, including the first-line widths used by the
``CHANGELOG`` and ``NEWS`` pictures in the original script.
"""

import re
from typing import List, Tuple

CHANGELOG_FIRST_PREFIX = "  * "
CHANGELOG_CONTINUATION_PREFIX = "    "
CHANGELOG_FIRST_WIDTH = 68
CHANGELOG_CONTINUATION_WIDTH = 68

NEWS_FIRST_PREFIX = "  "
NEWS_CONTINUATION_PREFIX = "  "
NEWS_FIRST_WIDTH = 70
NEWS_CONTINUATION_WIDTH = 68

# Whitespace which Perl's fill field folds into a single space.  Carriage
# return is deliberately excluded: it forces a new output line.
_SOFT_WHITESPACE = re.compile(r"[\t\n\v\f]")


def _soft_space(text: str) -> str:
    return _SOFT_WHITESPACE.sub(" ", text)


def _fill_lines(
    text: str,
    first_prefix: str,
    first_width: int,
    continuation_prefix: str,
    continuation_width: int,
) -> str:
    """Fill *text* into the visual layout of a Perl format picture."""
    if text == "":
        return ""

    segments = re.split(r"\r\n?", text)
    lines: List[Tuple[str, str]] = []
    prefix, width = first_prefix, first_width
    first_segment = True

    for segment in segments:
        segment = _soft_space(segment)
        if not first_segment:
            segment = segment.lstrip(" ")
            if not segment:
                continue
        elif segment == "":
            # The first picture line is emitted for any nonempty input, even
            # when a hard break arrives before the first character.
            lines.append((prefix, ""))
            prefix, width = continuation_prefix, continuation_width
            first_segment = False
            continue

        position = 0
        while position < len(segment):
            if lines and not first_segment:
                # Continuation lines never start with whitespace left over
                # from a forced split inside a word.
                while position < len(segment) and segment[position] == " ":
                    position += 1
                if position >= len(segment):
                    break

            remaining = segment[position:]
            if len(remaining) <= width:
                line = remaining
                position = len(segment)
            else:
                chunk = remaining[:width]
                if remaining[width] == " ":
                    # The word ends exactly at the field boundary; the
                    # following space is the break point.
                    line = chunk
                    position += width
                    while position < len(segment) and segment[position] == " ":
                        position += 1
                else:
                    space_at = chunk.rfind(" ")
                    hyphen_at = chunk.rfind("-")
                    if space_at > hyphen_at:
                        line = chunk[:space_at]
                        position += space_at
                        while (
                            position < len(segment)
                            and segment[position] == " "
                        ):
                            position += 1
                    elif hyphen_at >= 0:
                        # Perl breaks *after* a hyphen, keeping it on the
                        # current line.
                        line = chunk[: hyphen_at + 1]
                        position += hyphen_at + 1
                        while (
                            position < len(segment)
                            and segment[position] == " "
                        ):
                            position += 1
                    else:
                        line = chunk
                        position += width

            lines.append((prefix, line.rstrip()))
            prefix, width = continuation_prefix, continuation_width
            first_segment = False

        first_segment = False

    if not lines:
        lines.append((first_prefix, ""))
    return "".join(
        (line_prefix + content).rstrip() + "\n"
        for line_prefix, content in lines
    )


def format_changelog_entry(text: str) -> str:
    """Format one changelog change (one Perl ``format_line`` call)."""
    return _fill_lines(
        text,
        CHANGELOG_FIRST_PREFIX,
        CHANGELOG_FIRST_WIDTH,
        CHANGELOG_CONTINUATION_PREFIX,
        CHANGELOG_CONTINUATION_WIDTH,
    )


def format_changelog_entries(parts: List[str]) -> str:
    """Format several independently bulleted changelog parts."""
    blocks = [format_changelog_entry(part) for part in parts if part]
    return "".join(blocks)


def format_news_text(text: str) -> str:
    """Format one NEWS paragraph (one Perl ``format_line`` call).

    The returned paragraph has no final newline; callers add the blank line
    that separates it from the next paragraph or the trailer.
    """
    return _fill_lines(
        text,
        NEWS_FIRST_PREFIX,
        NEWS_FIRST_WIDTH,
        NEWS_CONTINUATION_PREFIX,
        NEWS_CONTINUATION_WIDTH,
    ).rstrip("\n")
