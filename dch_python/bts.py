"""Debian BTS querying and ``Closes:`` entry generation.

dch asks the bug-tracking system for titles before formatting ``--closes``
entries.  The BTS exposes a SOAP API at ``/cgi-bin/soap.cgi``; this module
uses the standard library for that request so the Python port does not need
SOAP::Lite or a third-party SOAP package.
"""

import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, List, Optional
from xml.sax.saxutils import escape

from .errors import warn

BTS_ENDPOINT = "https://bugs.debian.org/cgi-bin/soap.cgi"
SOAP_NAMESPACE = "Debbugs/SOAP/"
SOAP_ENVELOPE = "http://schemas.xmlsoap.org/soap/envelope/"
SOAP_ENCODING = "http://schemas.xmlsoap.org/soap/encoding/"
XML_SCHEMA = "http://www.w3.org/2001/XMLSchema"
XML_SCHEMA_INSTANCE = "http://www.w3.org/2001/XMLSchema-instance"
DEFAULT_TIMEOUT = 20
STATUS_BATCH_SIZE = 500


class BtsError(Exception):
    """The BTS could not be queried or returned an invalid response."""


@dataclass(frozen=True)
class BugStatus:
    """The subset of a BTS status record used by dch."""

    subject: str = ""
    package: str = ""
    source: str = ""
    archived: bool = False


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _direct_child(element: ET.Element, name: str) -> Optional[ET.Element]:
    for child in list(element):
        if _local_name(child.tag) == name:
            return child
    return None


def _child_text(element: ET.Element, name: str) -> str:
    child = _direct_child(element, name)
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def _find_response(root: ET.Element, method: str) -> ET.Element:
    for element in root.iter():
        if _local_name(element.tag) == f"{method}Response":
            return element
    for element in root.iter():
        if _local_name(element.tag) == "Fault":
            message = _child_text(element, "faultstring")
            raise BtsError(f"SOAP fault: {message or 'unknown error'}")
    raise BtsError(f"SOAP response did not contain {method}Response")


def _build_envelope(body: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<SOAP-ENV:Envelope '
        f'xmlns:SOAP-ENV="{SOAP_ENVELOPE}" '
        f'xmlns:ns1="{SOAP_NAMESPACE}" '
        f'xmlns:xsd="{XML_SCHEMA}" '
        f'xmlns:xsi="{XML_SCHEMA_INSTANCE}" '
        f'xmlns:SOAP-ENC="{SOAP_ENCODING}" '
        f'SOAP-ENV:encodingStyle="{SOAP_ENCODING}">'
        f"<SOAP-ENV:Body>{body}</SOAP-ENV:Body>"
        "</SOAP-ENV:Envelope>"
    ).encode("utf-8")


def _build_get_bugs_request(parameters: Dict[str, str]) -> bytes:
    parts = []
    position = 1
    for key, value in parameters.items():
        parts.append(
            f'<v{position} xsi:type="xsd:string">'
            f"{escape(str(key))}</v{position}>"
            f'<v{position + 1} xsi:type="xsd:string">'
            f"{escape(str(value))}</v{position + 1}>"
        )
        position += 2
    if parts:
        body = f"<ns1:get_bugs>{''.join(parts)}</ns1:get_bugs>"
    else:
        body = "<ns1:get_bugs />"
    return _build_envelope(body)


def _build_get_status_request(bug_numbers: Iterable[str]) -> bytes:
    numbers = [str(number) for number in bug_numbers]
    items = "".join(
        f'<item xsi:type="xsd:int">{escape(number)}</item>'
        for number in numbers
    )
    body = (
        "<ns1:get_status>"
        f'<bugnumber xmlns:SOAP-ENC="{SOAP_ENCODING}" '
        f'SOAP-ENC:arrayType="xsd:int[{len(numbers)}]" '
        f'xsi:type="SOAP-ENC:Array">{items}</bugnumber>'
        "</ns1:get_status>"
    )
    return _build_envelope(body)


def _parse_get_bugs_response(root: ET.Element) -> List[str]:
    response = _find_response(root, "get_bugs")
    numbers = []
    for element in response.iter():
        if _local_name(element.tag) != "item":
            continue
        value = (element.text or "").strip()
        if value:
            numbers.append(value)
    return numbers


def _parse_get_status_response(root: ET.Element) -> Dict[str, BugStatus]:
    response = _find_response(root, "get_status")
    statuses: Dict[str, BugStatus] = {}
    for item in response.iter():
        if _local_name(item.tag) != "item":
            continue
        key = _child_text(item, "key")
        value = _direct_child(item, "value")
        # Nested maps in a status record (for example its "found" history)
        # also contain item/key/value elements.  Bug keys are always numeric.
        if not key.isdigit() or value is None:
            continue
        statuses[key] = BugStatus(
            subject=_child_text(value, "subject"),
            package=_child_text(value, "package"),
            source=_child_text(value, "source"),
            archived=_child_text(value, "archived") == "1",
        )
    return statuses


class DebbugsClient:
    """Minimal standard-library client for the Debian BTS SOAP service."""

    def __init__(
        self,
        endpoint: str = BTS_ENDPOINT,
        timeout: int = DEFAULT_TIMEOUT,
        transport: Optional[Callable[[str, bytes, int], bytes]] = None,
    ):
        self.endpoint = endpoint
        self.timeout = timeout
        self._transport = transport or self._post

    @staticmethod
    def _post(endpoint: str, body: bytes, timeout: int) -> bytes:
        request = urllib.request.Request(
            endpoint,
            data=body,
            headers={
                "Content-Type": "text/xml; charset=utf-8",
                "SOAPAction": "",
                "User-Agent": "dch-python/0.1",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise BtsError(str(exc)) from exc

    def _call(self, method: str, body: bytes) -> ET.Element:
        try:
            response = self._transport(self.endpoint, body, self.timeout)
        except BtsError:
            raise
        except Exception as exc:  # transport adapters in tests and urllib
            raise BtsError(str(exc)) from exc
        if isinstance(response, str):
            response = response.encode("utf-8")
        try:
            root = ET.fromstring(response)
        except ET.ParseError as exc:
            raise BtsError(f"invalid SOAP response: {exc}") from exc
        _find_response(root, method)
        return root

    def get_bugs(self, **parameters: str) -> List[str]:
        """Return bug numbers matching the SOAP ``get_bugs`` query."""
        root = self._call("get_bugs", _build_get_bugs_request(parameters))
        return _parse_get_bugs_response(root)

    def get_status(
        self, bug_numbers: Iterable[str]
    ) -> Dict[str, BugStatus]:
        """Return status records for *bug_numbers*, batching large requests."""
        numbers = [str(number) for number in bug_numbers]
        result: Dict[str, BugStatus] = {}
        for start in range(0, len(numbers), STATUS_BATCH_SIZE):
            batch = numbers[start:start + STATUS_BATCH_SIZE]
            root = self._call(
                "get_status", _build_get_status_request(batch)
            )
            result.update(_parse_get_status_response(root))
        return result


def split_bug_numbers(values: Optional[Iterable[str]]) -> List[str]:
    """Split repeated ``--closes`` values and remove leading ``#`` marks."""
    if not values:
        return []
    result = []
    for value in values:
        for bug in str(value).split(","):
            if bug.startswith("#"):
                bug = bug[1:]
            if bug:
                result.append(bug)
    return result


def plain_closes_lines(bug_numbers: Iterable[str]) -> List[str]:
    """Build plain ``Closes:`` lines without contacting the BTS."""
    lines = []
    for bug in bug_numbers:
        if not re.match(r"^\d{3,}$", bug):
            warn(f"Bug number {bug} is invalid; ignoring")
            continue
        lines.append(f"Closes: #{bug}: ")
    return lines


def _clean_title(title: str, bug: BugStatus, package: str) -> str:
    prefixes = []
    for prefix in (bug.package, package):
        if prefix and prefix not in prefixes:
            prefixes.append(prefix)
    if not prefixes:
        return title
    pattern = "^(?:" + "|".join(re.escape(prefix) for prefix in prefixes) + "): "
    return re.sub(pattern, "", title, count=1)


def _format_queried_bug(
    number: str, bug: BugStatus, package: str
) -> Optional[str]:
    # dch only strips a package prefix from titles of bugs selected through
    # the source-package query.  The fallback paths below keep the raw title.
    title = bug.subject
    if bug.source == package:
        warn(
            f"bug #{number} appears to be already archived,\n"
            "  disabling closing changelog entry"
        )
        return f"Closes?? #{number}: ALREADY ARCHIVED?  {title}!!"

    if bug.package in ("wnpp", "src:wnpp"):
        if re.match(r"^(O|RFA|ITA): ", title):
            return f"New maintainer. (Closes: #{number}: {title})"
        if re.match(r"^(RFP|ITP): ", title):
            return f"Initial release. (Closes: #{number}: {title})"
        return None

    bug_package = bug.package or "?"
    bug_source = bug.source or "?"
    warn(
        f"bug #{number} belongs to package {bug_package} (src {bug_source}),\n"
        f"  not to {package}: disabling closing changelog entry"
    )
    return f"Closes?? #{number}: WRONG PACKAGE!!  {title}"


def query_bts_closes(
    package: str,
    bug_numbers: Iterable[str],
    client: Optional[DebbugsClient] = None,
) -> List[str]:
    """Query the BTS and return changelog lines for the requested bugs."""
    client = client or DebbugsClient()
    numbers = [str(number) for number in bug_numbers]

    source_bugs = client.get_bugs(src=package)
    statuses = client.get_status(source_bugs) if source_bugs else {}
    if not statuses:
        warn(f"No bugs found for package {package}")

    lines: List[str] = []
    for number in numbers:
        status = statuses.get(number)
        if status is not None:
            title = _clean_title(status.subject, status, package)
            lines.append(
                f'Fix "{title}" <explain what you changed and why> '
                f"(Closes: #{number})"
            )
            continue

        if not number.isdigit():
            single = {}
        else:
            single = client.get_status([number])
        bug = single.get(number)
        if bug is None:
            warn(
                f"unknown bug #{number} does not belong to {package},\n"
                "  disabling closing changelog entry"
            )
            lines.append(
                f"Closes?? #{number}: UNKNOWN BUG IN WRONG PACKAGE!!"
            )
            continue

        formatted = _format_queried_bug(number, bug, package)
        if formatted is not None:
            lines.append(formatted)

    return lines


def resolve_closes(
    package: str,
    values: Optional[Iterable[str]],
    query: bool,
    client: Optional[DebbugsClient] = None,
) -> List[str]:
    """Resolve ``--closes`` values, falling back to plain entries on failure."""
    numbers = split_bug_numbers(values)
    if not numbers:
        return []
    if query:
        try:
            return query_bts_closes(package, numbers, client=client)
        except BtsError as exc:
            warn(f"could not query the bug-tracking system: {exc}")
    return plain_closes_lines(numbers)
