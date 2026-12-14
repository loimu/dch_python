import pytest

from dch_python.version import (
    DebianVersion,
    VersionParseError,
    increment_version_token,
    split_version_suffix,
)


@pytest.mark.parametrize(
    "version,epoch,upstream,revision",
    [
        ("1.0-1", None, "1.0", "1"),
        ("4:2.10.0-1", "4", "2.10.0", "1"),
        ("1.0-dev-1", None, "1.0-dev", "1"),
        ("1.0", None, "1.0", ""),
        ("1:1.0", "1", "1.0", ""),
        (
            "4:2.10.0~dev~git20261128-1~stonking1",
            "4",
            "2.10.0~dev~git20261128",
            "1~stonking1",
        ),
    ],
)
def test_version_parsing(version, epoch, upstream, revision):
    parsed = DebianVersion(version)
    assert parsed.epoch == epoch
    assert parsed.upstream == upstream
    assert parsed.debian_revision == revision
    assert str(parsed) == version


@pytest.mark.parametrize(
    "version,sversion,uversion",
    [
        ("1.0-1", "1.0-1", "1.0"),
        ("4:2.10.0-1", "2.10.0-1", "2.10.0"),
        ("1.0", "1.0", "1.0"),
        ("1:1.0", "1.0", "1.0"),
        ("1.0-1+foo2", "1.0-1+foo2", "1.0"),
    ],
)
def test_sversion_and_uversion(version, sversion, uversion):
    parsed = DebianVersion(version)
    assert parsed.sversion == sversion
    assert parsed.uversion == uversion


@pytest.mark.parametrize(
    "version,native",
    [
        ("1.0", True),
        ("1.0~rc1", True),
        ("1:1.0", True),
        ("1.0-1", False),
        ("4:2.10.0-1", False),
        ("1.0-1+nmu1", False),
    ],
)
def test_native_detection(version, native):
    assert DebianVersion(version).is_native() is native


@pytest.mark.parametrize(
    "version,start,end,extra",
    [
        ("1.0-1", "1.0-", "1", ""),
        ("1.0-1.1", "1.0-1.", "1", ""),
        ("1.0-1+nmu1", "1.0-1+nmu", "1", ""),
        ("1.0-1+b1", "1.0-1+b", "1", ""),
        ("1.0-1~", "1.0-", "1", "~"),
        ("1.0-1+", "1.0-", "1", "+"),
        ("1.0", "1.", "0", ""),
        (
            "4:2.10.0~dev~git20261128-1~stonking1",
            "4:2.10.0~dev~git20261128-1~stonking",
            "1",
            "",
        ),
    ],
)
def test_split_version_suffix(version, start, end, extra):
    assert split_version_suffix(version) == (start, end, extra)


@pytest.mark.parametrize("version", ["", "1.0-1z", "1.0-1zz", "...z"])
def test_split_version_suffix_rejects_unparseable_versions(version):
    with pytest.raises(VersionParseError):
        split_version_suffix(version)


@pytest.mark.parametrize(
    "token,expected",
    [
        ("1", "2"),
        ("9", "10"),
        ("01", "02"),
        ("099", "100"),
        ("0099", "0100"),
        ("native", "nativf"),
        ("yz", "za"),
        ("z", "aa"),
        ("Z", "AA"),
        ("Zz", "AAa"),
    ],
)
def test_increment_version_token(token, expected):
    assert increment_version_token(token) == expected


@pytest.mark.parametrize(
    "version,expected",
    [
        # Plain revisions.
        ("1.0-1", "1.0-2"),
        ("1.0-9", "1.0-10"),
        ("1.0-01", "1.0-02"),
        ("1.0-1native", "1.0-1nativf"),
        ("1.0-1yz", "1.0-1za"),
        # Fold an existing NMU revision into the next revision.
        ("1.0-1.1", "1.0-2"),
        ("1.0-1.1~", "1.0-2~"),
        ("1.0-1+nmu1", "1.0-1+nmu2"),
        # Trailing components are incremented in place.
        ("1.0-1ubuntu1", "1.0-1ubuntu2"),
        ("1.0-1+b1", "1.0-1+b2"),
        ("1.0-1~bpo12+1", "1.0-1~bpo12+2"),
        # Extras are preserved.
        ("1.0-1~", "1.0-2~"),
        ("1.0-1+", "1.0-2+"),
        ("1.0~rc1", "1.0~rc2"),
        ("1.0~", "1.1~"),
        # Native versions.
        ("1.0", "1.1"),
        ("1:1.0", "1:1.1"),
        # Epochs and complex suffixes.
        ("1:1.0-1", "1:1.0-2"),
        (
            "4:2.10.0~dev~git20261128-1~stonking1",
            "4:2.10.0~dev~git20261128-1~stonking2",
        ),
    ],
)
def test_plain_increment(version, expected):
    parsed = DebianVersion(version)
    assert parsed.increment_debian_revision() == expected
    assert str(parsed) == expected


@pytest.mark.parametrize(
    "version,suffix,expected",
    [
        ("1.0-1", "nmu", "1.0-2+nmu"),
        ("1.0-1+nmu1", "qa", "1.0-2+qa"),
    ],
)
def test_suffix_increment_is_unchanged(version, suffix, expected):
    # The upload-type rules still use this transitional path and will be
    # replaced when the upload flags are wired into the incrementer.
    assert DebianVersion(version).increment_debian_revision(suffix) == expected


def test_unparseable_increment_exits_with_fatal_error(caplog):
    with pytest.raises(SystemExit) as excinfo:
        DebianVersion("1.0-1z").increment_debian_revision()
    assert excinfo.value.code == 2
    assert "Error parsing version number: 1.0-1z" in caplog.text


def test_dirname_increment_does_not_fold_nmu_revision():
    parsed = DebianVersion("1.0-1.1")
    assert parsed.increment_dirname_revision() == "1.0-1.2"


def test_dirname_increment_rejects_trailing_extra(caplog):
    with pytest.raises(SystemExit) as excinfo:
        DebianVersion("1.0-1~").increment_dirname_revision()
    assert excinfo.value.code == 2
    assert "Cannot determine new Debian revision" in caplog.text
