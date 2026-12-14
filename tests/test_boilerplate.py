from types import SimpleNamespace

import pytest

from dch_python.boilerplate import build_boilerplate, get_build_arch


def make_args(**overrides):
    values = {
        "news": None,
        "nmu": False,
        "bin_nmu": False,
        "qa": False,
        "security": False,
        "lts": False,
        "team": False,
        "bpo": False,
        "sloppy": False,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize(
    "overrides,vendor,guessed_distribution,expected",
    [
        ({"nmu": True}, "Debian", None, ["  * Non-maintainer upload."]),
        ({"qa": True}, "Debian", None, ["  * QA upload."]),
        (
            {"security": True},
            "Debian",
            None,
            ["  * Non-maintainer upload by the Security Team."],
        ),
        (
            {"security": True},
            "Ubuntu",
            None,
            ["  * SECURITY UPDATE:", "  * References"],
        ),
        (
            {"security": True},
            "Tanglu",
            None,
            ["  * SECURITY UPDATE:", "  * References"],
        ),
        (
            {"lts": True},
            "Debian",
            None,
            ["  * Non-maintainer upload by the LTS Security Team."],
        ),
        ({"team": True}, "Debian", None, ["  * Team upload."]),
        (
            {"bpo": True},
            "Debian",
            "trixie-backports",
            ["  * Rebuild for trixie-backports."],
        ),
        (
            {"sloppy": True},
            "Debian",
            "bookworm-backports-sloppy",
            ["  * Rebuild for bookworm-backports-sloppy."],
        ),
    ],
)
def test_build_boilerplate(overrides, vendor, guessed_distribution, expected):
    args = make_args(**overrides)
    assert build_boilerplate(args, vendor, guessed_distribution) == expected


def test_bin_nmu_boilerplate_uses_build_arch(monkeypatch):
    monkeypatch.setattr(
        "dch_python.boilerplate.get_build_arch", lambda: "arm64"
    )
    assert build_boilerplate(make_args(bin_nmu=True), "Debian") == [
        "  * Binary-only non-maintainer upload for arm64; no source changes."
    ]


def test_only_the_first_upload_type_adds_boilerplate(monkeypatch):
    monkeypatch.setattr(
        "dch_python.boilerplate.get_build_arch", lambda: "amd64"
    )
    args = make_args(
        nmu=True,
        bin_nmu=True,
        qa=True,
        security=True,
        lts=True,
        team=True,
        bpo=True,
        sloppy=True,
    )
    assert build_boilerplate(args, "Debian", "trixie-backports") == [
        "  * Non-maintainer upload."
    ]


def test_news_entries_have_no_boilerplate():
    args = make_args(nmu=True, news="debian/NEWS")
    assert build_boilerplate(args, "Debian") == []


def test_get_build_arch(monkeypatch):
    recorded = {}

    class Result:
        stdout = b"amd64\n"

    def fake_run(command, **kwargs):
        recorded["command"] = command
        recorded["kwargs"] = kwargs
        return Result()

    monkeypatch.setattr("dch_python.boilerplate.subprocess.run", fake_run)
    assert get_build_arch() == "amd64"
    assert recorded["command"] == ["dpkg-architecture", "-qDEB_BUILD_ARCH"]


def test_get_build_arch_removes_only_one_newline(monkeypatch):
    class Result:
        stdout = b"amd64 \n"

    monkeypatch.setattr(
        "dch_python.boilerplate.subprocess.run",
        lambda command, **kwargs: Result(),
    )
    assert get_build_arch() == "amd64 "


def test_get_build_arch_keeps_output_on_failure(monkeypatch):
    class Result:
        returncode = 1
        stdout = b"amd64\n"

    monkeypatch.setattr(
        "dch_python.boilerplate.subprocess.run",
        lambda command, **kwargs: Result(),
    )
    assert get_build_arch() == "amd64"


def test_get_build_arch_missing_command(monkeypatch):
    def fake_run(command, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr("dch_python.boilerplate.subprocess.run", fake_run)
    assert get_build_arch() == ""
