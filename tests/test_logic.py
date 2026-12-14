import pytest
from dch_python.version import DebianVersion
from dch_python.logic import VersionIncrementer

def test_new_version_override():
    v = DebianVersion("1.0-1")
    inc = VersionIncrementer(v, "Debian", "unstable")
    result = inc.increment(new_version="2.0-1")
    assert str(result) == "2.0-1"

def test_plain_increment():
    v = DebianVersion("1.0-1")
    inc = VersionIncrementer(v, "Debian", "unstable")
    result = inc.increment()
    assert str(result) == "1.0-2"

def test_nmu_increment():
    v = DebianVersion("1.0-1")
    inc = VersionIncrementer(v, "Debian", "unstable")
    result = inc.increment(nmu=True)
    assert str(result) == "1.0-1.1"

def test_qa_increment():
    v = DebianVersion("1.0-1+nmu1")
    inc = VersionIncrementer(v, "Debian", "unstable")
    result = inc.increment(qa=True)
    assert str(result) == "1.0-1+nmu2"

def test_local_suffix():
    v = DebianVersion("1.0-1")
    inc = VersionIncrementer(v, "Debian", "unstable")
    result = inc.increment(local_suffix="+local")
    assert str(result) == "1.0-1+local1"

def test_from_dirname_placeholder():
    v = DebianVersion("1.0-1")
    inc = VersionIncrementer(v, "Debian", "unstable")
    # from_dirname not implemented yet; should behave like plain increment
    result = inc.increment(from_dirname="mypkg-1.1")
    assert str(result) == "1.0-2"


@pytest.mark.parametrize(
    "version,expected",
    [
        ("1.0-1.1", "1.0-2"),
        ("1.0-1~", "1.0-2~"),
        ("1.0-1+", "1.0-2+"),
        ("1.0-1+b1", "1.0-1+b2"),
        ("1.0-1ubuntu1", "1.0-1ubuntu2"),
        ("1.0", "1.1"),
        ("1:1.0", "1:1.1"),
        (
            "4:2.10.0~dev~git20261128-1~stonking1",
            "4:2.10.0~dev~git20261128-1~stonking2",
        ),
    ],
)
def test_plain_increment_uses_core_algorithm(version, expected):
    inc = VersionIncrementer(DebianVersion(version), "Debian", "unstable")
    assert str(inc.increment()) == expected


@pytest.mark.parametrize(
    "version,vendor,flags,expected",
    [
        # Debian NMU and security uploads.
        ("1.0-1", "Debian", {"nmu": True}, "1.0-1.1"),
        ("1.0", "Debian", {"nmu": True}, "1.0+nmu1"),
        ("1.0-1.1", "Debian", {"nmu": True}, "1.0-1.2"),
        ("1.0+nmu1", "Debian", {"nmu": True}, "1.0+nmu2"),
        ("1.0-1", "Debian", {"security": True}, "1.0-1.1"),
        ("1.0", "Debian", {"security": True}, "1.0+nmu1"),
        # Binary NMUs.
        ("1.0-1", "Debian", {"bin_nmu": True}, "1.0-1+b1"),
        ("1.0", "Debian", {"bin_nmu": True}, "1.0+b1"),
        ("1.0-1+b1", "Debian", {"bin_nmu": True}, "1.0-1+b2"),
        # QA uploads.
        ("1.0-1", "Debian", {"qa": True}, "1.0-2"),
        ("1.0-1.1", "Debian", {"qa": True}, "1.0-2"),
        # Rebuilds.
        ("1.0-1", "Debian", {"rebuild": True}, "1.0-2"),
        ("1.0-1", "Ubuntu", {"rebuild": True}, "1.0-1build1"),
        ("1.0", "Ubuntu", {"rebuild": True}, "1.0build1"),
        ("1.0-1", "Tanglu", {"rebuild": True}, "1.0-1b1"),
        # Backports, LTS, stable and team uploads.
        ("1.0-1", "Debian", {"bpo": True}, "1.0-1~bpo13+1"),
        ("1.0", "Debian", {"bpo": True}, "1.0~bpo13+1"),
        ("1.0-1", "Debian", {"sloppy": True}, "1.0-1~bpo12+1"),
        ("1.0-1", "Debian", {"stable": True}, "1.0-1+deb13u1"),
        ("1.0-1", "Debian", {"lts": True}, "1.0-1+deb11u1"),
        ("1.0-1", "Debian", {"team": True}, "1.0-2"),
        ("1.0-1~", "Debian", {"team": True}, "1.0-2~"),
        # Local versions use the suffix followed by 1.
        ("1.0-1", "Debian", {"local_suffix": "+local"}, "1.0-1+local1"),
        (
            "1.0-1+local1",
            "Debian",
            {"local_suffix": "+local"},
            "1.0-1+local2",
        ),
        # Ubuntu derivative rules.
        ("1.0-1", "Ubuntu", {}, "1.0-1ubuntu1"),
        ("1.0-1build1", "Ubuntu", {}, "1.0-1ubuntu1"),
        ("1.0-1ubuntu1", "Ubuntu", {}, "1.0-1ubuntu2"),
        ("1.0ubuntu", "Ubuntu", {}, "1.1ubuntu"),
        ("1.0-1", "Ubuntu", {"security": True}, "1.0-1ubuntu1"),
        ("1.0-1", "Ubuntu", {"upstream": True}, "1.0-2"),
        # Tanglu derivative rules.
        ("1.0-1", "Tanglu", {}, "1.0-1tanglu1"),
        ("1.0-1b1", "Tanglu", {}, "1.0-1tanglu1"),
        ("1.0-1tanglu1", "Tanglu", {}, "1.0-1tanglu2"),
        ("1.0-1", "Tanglu", {"upstream": True}, "1.0-2"),
    ],
)
def test_upload_version_rules(version, vendor, flags, expected):
    inc = VersionIncrementer(DebianVersion(version), vendor, "unstable")
    assert str(inc.increment(**flags)) == expected


@pytest.mark.parametrize(
    "version,flags,expected",
    [
        ("1.0-1", {"bpo": True}, "trixie-backports"),
        ("1.0-1", {"sloppy": True}, "bookworm-backports-sloppy"),
        ("1.0-1", {"stable": True}, "trixie"),
        ("1.0-1", {"lts": True}, "bullseye-security"),
        # An existing backport falls back to the previous distribution.
        ("1.0-1~bpo13+1", {"bpo": True}, "unstable"),
        # Security only guesses a distribution on the fallback path, as the
        # original dch does.
        ("1.0-1", {"security": True}, None),
        ("1.0-1.1", {"security": True}, "trixie-security"),
    ],
)
def test_upload_distribution_guessing(version, flags, expected):
    inc = VersionIncrementer(DebianVersion(version), "Debian", "unstable")
    inc.increment(**flags)
    assert inc.guessed_distribution == expected


UPLOAD_FLAG_NAMES = (
    "nmu",
    "bin_nmu",
    "qa",
    "rebuild",
    "security",
    "lts",
    "team",
    "bpo",
    "sloppy",
    "stable",
    "upstream",
)


def test_all_upload_flags_are_forwarded(monkeypatch):
    inc = VersionIncrementer(DebianVersion("1.0-1"), "Debian", "unstable")
    captured = {}

    def fake_apply(version, **flags):
        captured.update(flags)
        version.increment_debian_revision()

    monkeypatch.setattr(inc, "_apply_upload_type", fake_apply)
    flags = {name: True for name in UPLOAD_FLAG_NAMES}

    result = inc.increment(**flags)

    assert captured == flags
    assert str(result) == "1.0-2"


def test_upload_flags_default_to_false(monkeypatch):
    inc = VersionIncrementer(DebianVersion("1.0-1"), "Debian", "unstable")
    captured = {}

    def fake_apply(version, **flags):
        captured.update(flags)
        version.increment_debian_revision()

    monkeypatch.setattr(inc, "_apply_upload_type", fake_apply)
    inc.increment()

    assert set(captured) == set(UPLOAD_FLAG_NAMES)
    assert not any(captured.values())
