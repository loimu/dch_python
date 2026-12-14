"""NEWS file parsing and formatting helpers.

Debian NEWS files use the same stanza delimiters as changelogs, but their
bodies are free-form paragraphs rather than bullet lists.  dch formats new
NEWS text with a dedicated paragraph wrapper (the Perl ``format NEWS``
picture), so this module keeps that behaviour separate from the changelog
parser.
"""

from typing import Dict, List, Optional

from .formatting import format_news_text
from .parser import ChangelogParser, format_stanza_header
from .utils import read_utf8_text, write_utf8_text

NEWS_INDENT = "  "


def build_news_entry(header: str, text: str, maintainer: str, email: str,
                     date_str: str) -> str:
    """Build a complete NEWS stanza from a header and entry text."""
    body = format_news_text(text) if text else NEWS_INDENT
    return (
        f"{header}\n\n"
        f"{body}\n\n"
        f" -- {maintainer} <{email}>  {date_str}\n"
    )


class NewsParser:
    """Parse and edit a Debian NEWS file.

    NEWS bodies are free-form, but stanza headers and trailers use the same
    syntax as changelogs.  The original dch reuses its changelog parser for
    both, and so does this port; malformed NEWS input is handled by the same
    lenient stanza splitter rather than a separate tokenizer.
    """

    def __init__(self, filepath: str):
        self.filepath = filepath
        self.header = ""
        self.body: List[str] = []
        self.footer = ""
        self.rest = ""
        self.full_content = ""
        self.metadata: Dict[str, str] = {}
        self._changelog = ChangelogParser(filepath)

    def parse(self) -> Dict[str, str]:
        data = self._changelog.parse()
        self.header = self._changelog.header
        self.body = list(self._changelog.changes)
        self.footer = self._changelog.footer
        self.rest = self._changelog.rest
        self.full_content = self._changelog.full_content
        self.metadata = dict(self._changelog.metadata)
        result = dict(data)
        if data:
            result["Body"] = "\n".join(self.body).strip()
        return result

    def body_text(self) -> str:
        return "\n".join(self.body).strip()

    def _render_raw(self, header: Optional[str] = None,
                    body: Optional[List[str]] = None,
                    footer: Optional[str] = None,
                    rest: Optional[str] = None) -> str:
        header = self.header if header is None else header
        body = self.body if body is None else body
        footer = self.footer if footer is None else footer
        rest = self.rest if rest is None else rest

        parts = [header]
        parts.extend(body)
        if footer:
            parts.append(footer)
        text = "\n".join(parts)
        if rest:
            text += "\n" + rest
        elif footer:
            text += "\n"
        return text

    def render(self, header: Optional[str] = None,
               body: Optional[List[str]] = None,
               footer: Optional[str] = None) -> str:
        return self._render_raw(header, body, footer).rstrip("\n")

    def append_rest(self) -> str:
        old_rest = self._changelog.rest
        self._changelog.rest = self.rest
        try:
            return self._changelog.append_rest()
        finally:
            self._changelog.rest = old_rest

    def write(self, path: Optional[str] = None,
              normalize_rest: bool = False) -> None:
        path = path or self.filepath
        rest = self.append_rest() if normalize_rest else self.rest
        text = self._render_raw(rest=rest)
        if not text.endswith("\n"):
            text += "\n"
        write_utf8_text(path, text)

    def update_header(self, package: str, version: str, distribution: str,
                      urgency: str) -> None:
        self.header = format_stanza_header(
            package, version, distribution, urgency
        )

    def update_footer(self, maintainer: str, email: str, date_str: str) -> None:
        self.footer = f" -- {maintainer} <{email}>  {date_str}"

    def append_paragraph(self, text: str) -> None:
        """Append a paragraph to the top NEWS stanza.

        A news file without a blank line before its trailer gains the new
        paragraph directly after the existing body, matching dch's use of
        the verbatim first stanza.
        """
        formatted = format_news_text(text)
        if formatted:
            self.body.extend(formatted.splitlines())
        elif text:
            # Whitespace-only text goes through dch's NEWS format and
            # produces an empty paragraph, not the two-space placeholder
            # used when no text was supplied at all.
            self.body.append("")
        else:
            self.body.append("  ")
        self.body.append("")

    def prepend_entry(self, entry_text: str, output_path: str) -> None:
        """Prepend a complete NEWS stanza to the file."""
        existing_content = ""
        try:
            existing_content = read_utf8_text(self.filepath)
        except FileNotFoundError:
            pass

        new_content = entry_text.rstrip("\n") + "\n\n" + existing_content
        if not new_content.endswith("\n"):
            new_content += "\n"
        write_utf8_text(output_path, new_content)
