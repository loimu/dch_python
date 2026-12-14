import os
import re
from typing import Any, Dict, List, Optional

from .utils import read_utf8_text, write_utf8_text


def format_stanza_header(package: str, version: str, distribution: str,
                         urgency: str, binary_only: bool = False) -> str:
    """Build a changelog stanza header, optionally marking a binary upload."""
    header = f"{package} ({version}) {distribution}; urgency={urgency}"
    if binary_only:
        header += ", binary-only=yes"
    return header


# Matches the heading syntax accepted by dpkg's changelog parser closely
# enough for dch's needs: one or more distribution names, optional spaces
# around the semicolon, and an urgency field.
_HEADING_RE = re.compile(
    r"^(?P<source>\S+)\s+\((?P<version>[^()\s]+)\)\s+"
    r"(?P<distribution>[^;]+?)\s*;\s*urgency=(?P<urgency>[A-Za-z0-9]+)"
    r"(?P<extra>(?:\s*,\s*[^,]+)*)\s*$",
    re.IGNORECASE,
)

_FOOTER_RE = re.compile(r"^ --\s+(?P<name>.*?)\s*<(?P<email>[^>]+)>")
_BLOCK_RE = re.compile(r"^  \[ (.*) \]$")
_ANY_BLOCK_RE = re.compile(r"^\s+\[\s+([^\]]+?)\s+\]\s*$", re.MULTILINE)
_MM_LABEL_RE = re.compile(r"^(  .+)$", re.MULTILINE)

# The stanza-boundary check dch uses while scanning a changelog.  It is
# intentionally separate from the Dpkg-style heading parser: it only needs to
# recognise a plausible next stanza and is not anchored at the end of the
# line.
_STANZA_HEADER_RE = re.compile(
    r"^\w[-+0-9a-z.]* \([^\(\) \t]+\)(?:\s+[-+0-9a-z.]+)+;\s+urgency=\w+",
    re.IGNORECASE | re.MULTILINE,
)


class ChangelogParser:
    """Parse and edit the first stanza of a Debian changelog.

    The rest of the file is kept verbatim.  dch deliberately reads the top
    stanza directly (rather than using dpkg's reformatted ``Changes`` field)
    so that comments, whitespace and line endings survive editing.
    """

    def __init__(self, filepath: str):
        self.filepath = filepath
        self.metadata: Dict[str, str] = {}
        self.header: str = ""
        self.changes: List[str] = []
        self.footer: str = ""
        self.rest: str = ""
        self.full_content: str = ""
        self.binary_only: bool = False

    def _split_lines(self, text: str):
        lines = text.split("\n")
        trailing_sentinel = bool(lines and lines[-1] == "")
        return lines, trailing_sentinel

    def parse(self) -> Dict[str, Any]:
        if not os.path.exists(self.filepath) or os.path.getsize(self.filepath) == 0:
            return {}

        self.full_content = read_utf8_text(self.filepath)

        lines, trailing_sentinel = self._split_lines(self.full_content)
        if trailing_sentinel:
            lines = lines[:-1]
        if not lines:
            return {}

        self.header = lines[0]
        footer_idx = None
        for index, line in enumerate(lines[1:], start=1):
            if line.startswith(" --"):
                footer_idx = index
                break

        if footer_idx is None:
            self.footer = ""
            self.changes = lines[1:]
            self.rest = ""
        else:
            self.footer = lines[footer_idx]
            self.changes = lines[1:footer_idx]
            rest_lines = lines[footer_idx + 1:]
            # Keep the exact remainder after the trailer line, including a
            # final newline when the file had one.  ``render`` drops it for
            # its historical no-final-newline API, while ``write`` uses the
            # raw text so blank lines at the end of the file survive.
            self.rest = "\n".join(rest_lines)
            if trailing_sentinel and rest_lines:
                self.rest += "\n"

        header_line = self.header.rstrip("\r")
        heading = _HEADING_RE.match(header_line)
        self.binary_only = bool(
            re.search(r",\s*binary-only=yes\s*$", header_line, re.IGNORECASE)
        )
        if heading:
            self.metadata["Source"] = heading.group("source")
            self.metadata["Version"] = heading.group("version")
            self.metadata["Distribution"] = heading.group("distribution").strip()
            self.metadata["Urgency"] = heading.group("urgency")
        else:
            # dch historically accepted looser headings when only the package
            # name and version were needed (and older tests rely on it).
            # Keep that leniency without pretending the heading is fully
            # dpkg-compliant.
            loose = re.match(
                r"^(?P<source>\S+)\s+\((?P<version>[^)]*)\)\s*(?P<tail>.*)$",
                header_line,
            )
            if loose:
                self.metadata["Source"] = loose.group("source")
                self.metadata["Version"] = loose.group("version").strip()
                tail = loose.group("tail")
                urgency_match = re.search(
                    r"urgency=([A-Za-z0-9]+)", tail, re.IGNORECASE
                )
                self.metadata["Urgency"] = (
                    urgency_match.group(1) if urgency_match else "medium"
                )
                distribution = tail.split(";", 1)[0].strip()
                self.metadata["Distribution"] = distribution or "unknown"
            else:
                self.metadata["Source"] = "unknown"
                self.metadata["Version"] = "unknown"
                self.metadata["Distribution"] = "unknown"
                self.metadata["Urgency"] = "medium"

        footer_match = _FOOTER_RE.match(self.footer.rstrip("\r"))
        if footer_match:
            maintainer = (
                f"{footer_match.group('name').strip()} "
                f"<{footer_match.group('email')}>"
            ).strip()
            self.metadata["Maintainer"] = maintainer

        return {
            **self.metadata,
            "Changes": "\n".join(self.changes).strip(),
        }

    def _render_raw(self, header: Optional[str] = None,
                    changes: Optional[List[str]] = None,
                    footer: Optional[str] = None,
                    rest: Optional[str] = None) -> str:
        """Render the file with exact trailing-newline behaviour."""
        header = self.header if header is None else header
        changes = self.changes if changes is None else changes
        footer = self.footer if footer is None else footer
        rest = self.rest if rest is None else rest

        parts = [header]
        parts.extend(changes)
        if footer:
            parts.append(footer)
        text = "\n".join(parts)
        if rest:
            text += "\n" + rest
        elif footer:
            # The trailer line itself is stored without its line ending.
            text += "\n"
        return text

    def render(self, header: Optional[str] = None,
               changes: Optional[List[str]] = None,
               footer: Optional[str] = None) -> str:
        """Render the file from the current or supplied top-stanza parts."""
        return self._render_raw(header, changes, footer).rstrip("\n")

    def append_rest(self) -> str:
        """Return the remainder dch keeps for append/release operations.

        dch scans to the next plausible stanza header, discarding comments
        and blank lines between the two stanzas, then copies the file from
        just after that header.  With no following stanza nothing after the
        current trailer is kept.
        """
        match = _STANZA_HEADER_RE.search(self.rest)
        if not match:
            return ""
        return "\n" + self.rest[match.start():]

    def write(self, path: Optional[str] = None,
              normalize_rest: bool = False) -> None:
        path = path or self.filepath
        rest = self.append_rest() if normalize_rest else self.rest
        text = self._render_raw(rest=rest)
        if not text.endswith("\n"):
            text += "\n"
        write_utf8_text(path, text)

    def _body_text(self) -> str:
        return "\n".join(self.changes)

    def _set_body_text(self, body: str) -> None:
        self.changes = body.split("\n")

    def _last_multimaint(self) -> Optional[str]:
        result = None
        for match in _ANY_BLOCK_RE.finditer(self._body_text()):
            result = match.group(1).strip()
        return result

    def _find_current_block(self, maintainer: str) -> Optional[int]:
        target = f"  [ {maintainer} ]"
        for index, line in enumerate(self.changes):
            if line == target:
                return index
        return None

    def _find_next_block(self, start: int):
        for index in range(start + 1, len(self.changes)):
            match = _BLOCK_RE.match(self.changes[index])
            if match:
                return index, match.group(1)
        return None, None

    def _label_existing_changes(self, existing_maintainer: str) -> None:
        """Insert a block for the previous author using dch's regex."""
        body = _MM_LABEL_RE.sub(
            f"  [ {existing_maintainer} ]\n\\1", self._body_text(), count=1
        )
        self._set_body_text(body)

    def apply_multimaint_label(self, existing_maintainer: Optional[str],
                               maintainer: Optional[str],
                               multimaint: bool = True) -> None:
        """Label unlabelled existing changes like dch's append/release path."""
        if (
            multimaint
            and maintainer is not None
            and existing_maintainer
            and existing_maintainer != maintainer
            and self._last_multimaint() is None
        ):
            self._label_existing_changes(existing_maintainer)

    def append_to_top(self, entry_lines: List[str],
                      maintainer: Optional[str] = None,
                      existing_maintainer: Optional[str] = None,
                      multimaint: bool = True,
                      multimaint_merge: bool = True,
                      add_block: bool = True) -> bool:
        """Append change lines to the existing top stanza.

        This is a direct translation of dch's multimaintainer string
        handling: entries merge into the first block belonging to the
        current maintainer when possible, a new block is added only when
        dch would add one, and unlabelled existing changes are attributed
        to the previous trailer author.  Returns whether a new maintainer
        block was emitted.
        """
        body = self._body_text()
        last_multimaint = self._last_multimaint()

        # dch marks unlabelled changes as belonging to the previous author
        # before deciding where the new entries go.
        if (
            multimaint
            and maintainer is not None
            and existing_maintainer
            and existing_maintainer != maintainer
            and last_multimaint is None
        ):
            body = _MM_LABEL_RE.sub(
                f"  [ {existing_maintainer} ]\n\\1", body, count=1
            )
            self._set_body_text(body)

        current_index = None
        next_index = None
        next_maintainer = None
        if multimaint_merge and maintainer is not None:
            current_index = self._find_current_block(maintainer)
            if current_index is not None:
                next_index, next_maintainer = self._find_next_block(current_index)

        active = False
        if (
            multimaint
            and last_multimaint is None
            and existing_maintainer
            and maintainer is not None
            and existing_maintainer != maintainer
        ):
            active = True
        elif last_multimaint is not None and last_multimaint != maintainer:
            active = True
        if next_maintainer is not None:
            active = True

        entries_text = "\n".join(entry_lines)

        if current_index is not None and next_index is not None:
            # dch prints the current block plus all but the last separator
            # line before the next maintainer, inserts the new changes and
            # then continues with the remaining lines.
            lines = body.split("\n")
            insert_at = next_index - 1
            new_lines = (
                lines[:insert_at] + list(entry_lines) + lines[insert_at:]
            )
            self._set_body_text("\n".join(new_lines))
            return False

        added_block = False
        if entry_lines:
            if (
                active
                and add_block
                and current_index is None
                and maintainer is not None
            ):
                # The block header begins with a newline, exactly like
                # dch's print statement.  If the existing stanza has no
                # final newline this can join lines, which matches Perl.
                body += f"\n  [ {maintainer} ]\n"
                added_block = True
            body += entries_text + "\n"
            self._set_body_text(body)
        return added_block

    def update_header(self, package: str, version: str, distribution: str,
                      urgency: str, binary_only: Optional[bool] = None) -> None:
        if binary_only is None:
            binary_only = self.binary_only
        self.header = format_stanza_header(
            package, version, distribution, urgency, binary_only=binary_only
        )
        self.binary_only = binary_only

    def update_footer(self, maintainer: str, email: str, date_str: str) -> None:
        self.footer = f" -- {maintainer} <{email}>  {date_str}"

    def refresh_footer(self) -> None:
        """Rebuild the trailer from its parsed fields.

        dch writes the old maintainer and date through ``print`` even when
        ``--mainttrailer`` keeps them, which normalises line endings and
        spacing in the trailer while leaving the body alone.
        """
        footer = self.footer.rstrip("\r")
        match = re.match(
            r"^ -- (?P<name>.*?) <(?P<email>[^>]+)>\s+(?P<date>.*)$",
            footer,
        )
        if match:
            self.footer = (
                f" -- {match.group('name').strip()} "
                f"<{match.group('email')}>  {match.group('date').strip()}"
            )

    def append_entry(self, entry_text: str, output_path: str) -> None:
        """Prepend a complete new stanza to the file."""
        existing_content = ""
        if os.path.exists(self.filepath):
            existing_content = read_utf8_text(self.filepath)

        new_content = entry_text.rstrip("\n") + "\n\n" + existing_content
        if not new_content.endswith("\n"):
            new_content += "\n"
        write_utf8_text(output_path, new_content)
