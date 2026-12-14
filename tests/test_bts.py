"""Tests for Debian BTS querying and ``Closes:`` formatting."""

import pytest

from dch_python.bts import (
    BugStatus,
    BtsError,
    DebbugsClient,
    plain_closes_lines,
    query_bts_closes,
    resolve_closes,
    split_bug_numbers,
)


def soap_envelope(body):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:soapenc="http://schemas.xmlsoap.org/soap/encoding/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'xmlns:xsd="http://www.w3.org/2001/XMLSchema">'
        f"<soap:Body>{body}</soap:Body></soap:Envelope>"
    )


class FakeClient:
    def __init__(self, source_bugs=(), statuses=None, error=None):
        self.source_bugs = list(source_bugs)
        self.statuses = dict(statuses or {})
        self.error = error
        self.bug_queries = []
        self.status_requests = []

    def get_bugs(self, **parameters):
        self.bug_queries.append(parameters)
        if self.error:
            raise self.error
        return list(self.source_bugs)

    def get_status(self, bug_numbers):
        numbers = [str(number) for number in bug_numbers]
        self.status_requests.append(numbers)
        return {
            number: self.statuses[number]
            for number in numbers
            if number in self.statuses
        }


def test_split_bug_numbers_handles_repeated_and_hash_values():
    assert split_bug_numbers(["123456,#234567", "#345678"]) == [
        "123456",
        "234567",
        "345678",
    ]


def test_plain_closes_lines_validates_bug_numbers(caplog):
    assert plain_closes_lines(["123456", "12", "not-a-bug"]) == [
        "Closes: #123456: "
    ]
    assert "Bug number 12 is invalid; ignoring" in caplog.text
    assert "Bug number not-a-bug is invalid; ignoring" in caplog.text


def test_client_parses_get_bugs_response():
    requests = []

    def transport(endpoint, body, timeout):
        requests.append((endpoint, body, timeout))
        return soap_envelope(
            '<get_bugsResponse xmlns="Debbugs/SOAP/">'
            '<soapenc:Array soapenc:arrayType="xsd:int[2]" '
            'xsi:type="soapenc:Array">'
            '<item xsi:type="xsd:int">123456</item>'
            '<item xsi:type="xsd:int">234567</item>'
            "</soapenc:Array></get_bugsResponse>"
        ).encode()

    client = DebbugsClient(transport=transport)
    assert client.get_bugs(src="krusader") == ["123456", "234567"]
    assert requests[0][0] == "https://bugs.debian.org/cgi-bin/soap.cgi"
    assert b"<ns1:get_bugs>" in requests[0][1]
    assert b">src<" in requests[0][1]
    assert b">krusader<" in requests[0][1]


def test_client_parses_get_status_response():
    def transport(endpoint, body, timeout):
        return soap_envelope(
            '<get_statusResponse xmlns="Debbugs/SOAP/">'
            '<s-gensym3 xsi:type="apachens:Map">'
            "<item><key xsi:type=\"xsd:int\">123456</key><value>"
            "<subject>krusader: Fix the crash</subject>"
            "<package>krusader</package>"
            "<source>krusader</source>"
            "<archived>0</archived>"
            "<found><item><key>krusader/1.0</key><value /></item></found>"
            "</value></item>"
            "<item><key xsi:type=\"xsd:int\">234567</key><value>"
            "<subject>ITP: new package</subject>"
            "<package>wnpp</package>"
            "<source>wnpp</source>"
            "<archived>1</archived>"
            "</value></item>"
            "</s-gensym3></get_statusResponse>"
        ).encode()

    client = DebbugsClient(transport=transport)
    assert client.get_status(["123456", "234567"]) == {
        "123456": BugStatus(
            subject="krusader: Fix the crash",
            package="krusader",
            source="krusader",
            archived=False,
        ),
        "234567": BugStatus(
            subject="ITP: new package",
            package="wnpp",
            source="wnpp",
            archived=True,
        ),
    }


def test_client_raises_on_soap_fault():
    def transport(endpoint, body, timeout):
        return soap_envelope(
            "<soap:Fault><faultcode>soap:Server</faultcode>"
            "<faultstring>database unavailable</faultstring></soap:Fault>"
        ).encode()

    with pytest.raises(BtsError, match="database unavailable"):
        DebbugsClient(transport=transport).get_bugs(src="krusader")


def test_client_raises_on_invalid_xml():
    with pytest.raises(BtsError, match="invalid SOAP response"):
        DebbugsClient(transport=lambda *args: b"not xml").get_bugs(
            src="krusader"
        )


def test_query_active_source_bug_formats_a_fix_line():
    client = FakeClient(
        ["123456"],
        {
            "123456": BugStatus(
                subject="krusader: Fix the crash",
                package="krusader",
                source="krusader",
            )
        },
    )
    assert query_bts_closes("krusader", ["123456"], client) == [
        'Fix "Fix the crash" <explain what you changed and why> '
        "(Closes: #123456)"
    ]
    assert client.bug_queries == [{"src": "krusader"}]
    assert client.status_requests == [["123456"]]


def test_query_removes_binary_or_source_package_title_prefix():
    client = FakeClient(
        ["123456"],
        {
            "123456": BugStatus(
                subject="krusader-data: Fix the crash",
                package="krusader-data",
                source="krusader",
            )
        },
    )
    assert query_bts_closes("krusader", ["123456"], client) == [
        'Fix "Fix the crash" <explain what you changed and why> '
        "(Closes: #123456)"
    ]


def test_query_wnpp_rfa_and_itp_entries():
    statuses = {
        "123456": BugStatus(
            subject="RFA: krusader -- file manager",
            package="wnpp",
            source="wnpp",
        ),
        "234567": BugStatus(
            subject="ITP: krusader-next -- new file manager",
            package="wnpp",
            source="wnpp",
        ),
    }
    client = FakeClient([], statuses)
    assert query_bts_closes(
        "krusader", ["123456", "234567"], client
    ) == [
        "New maintainer. (Closes: #123456: RFA: krusader -- file manager)",
        "Initial release. "
        "(Closes: #234567: ITP: krusader-next -- new file manager)",
    ]
    assert client.status_requests == [["123456"], ["234567"]]


def test_query_archived_bug_is_disabled(caplog):
    client = FakeClient(
        [],
        {
            "123456": BugStatus(
                subject="krusader: old bug",
                package="src:krusader",
                source="krusader",
                archived=True,
            )
        },
    )
    assert query_bts_closes("krusader", ["123456"], client) == [
        "Closes?? #123456: ALREADY ARCHIVED?  krusader: old bug!!"
    ]
    assert "appears to be already archived" in caplog.text


def test_query_wrong_package_is_disabled(caplog):
    client = FakeClient(
        [],
        {
            "123456": BugStatus(
                subject="other: unrelated bug",
                package="other",
                source="other",
            )
        },
    )
    assert query_bts_closes("krusader", ["123456"], client) == [
        "Closes?? #123456: WRONG PACKAGE!!  other: unrelated bug"
    ]
    assert "belongs to package other" in caplog.text


def test_query_unknown_bug_is_disabled(caplog):
    client = FakeClient([], {})
    assert query_bts_closes("krusader", ["123456"], client) == [
        "Closes?? #123456: UNKNOWN BUG IN WRONG PACKAGE!!"
    ]
    assert "unknown bug #123456" in caplog.text


def test_query_with_no_source_bugs_warns_but_checks_each_bug(caplog):
    client = FakeClient(
        [],
        {
            "123456": BugStatus(
                subject="krusader: Fix the crash",
                package="krusader",
                source="krusader",
            )
        },
    )
    assert query_bts_closes("krusader", ["123456"], client) == [
        "Closes?? #123456: ALREADY ARCHIVED?  krusader: Fix the crash!!"
    ]
    assert "No bugs found for package krusader" in caplog.text


def test_resolve_closes_falls_back_when_the_bts_fails(caplog):
    client = FakeClient(error=BtsError("network unavailable"))
    assert resolve_closes(
        "krusader", ["123456"], True, client=client
    ) == ["Closes: #123456: "]
    assert "could not query the bug-tracking system: network unavailable" in (
        caplog.text
    )


def test_resolve_closes_no_query_does_not_contact_bts():
    client = FakeClient(error=AssertionError("must not be called"))
    assert resolve_closes(
        "krusader", ["123456"], False, client=client
    ) == ["Closes: #123456: "]
