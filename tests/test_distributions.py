from types import SimpleNamespace

import pytest

import dch_python.cli as cli_module
import dch_python.distributions as distributions_module
from dch_python.distributions import (
    debian_backports,
    infer_vendor,
    ubuntu_release_valid,
    ubuntu_supported_releases,
)


class FakeDebianInfo:
    def __init__(self, stable, old):
        self._stable = stable
        self._old = old

    def stable(self):
        return self._stable

    def old(self):
        return self._old


class FakeUbuntuInfo:
    def __init__(self, valid=(), supported=()):
        self._valid = set(valid)
        self._supported = list(supported)

    def valid(self, release):
        return release in self._valid

    def supported(self):
        return list(self._supported)


def install_debian_info(monkeypatch, stable="trixie", old="bookworm"):
    monkeypatch.setattr(
        distributions_module, "_debian_info", FakeDebianInfo(stable, old)
    )
    monkeypatch.setattr(distributions_module, "_info_loaded", True)


def install_ubuntu_info(
    monkeypatch, valid=("jammy", "noble"), supported=("jammy", "noble")
):
    monkeypatch.setattr(
        distributions_module,
        "_ubuntu_info",
        FakeUbuntuInfo(valid, supported),
    )
    monkeypatch.setattr(distributions_module, "_info_loaded", True)


@pytest.mark.parametrize(
    "distribution,expected",
    [
        ("bookworm", "Debian"),
        ("trixie-backports", "Debian"),
        ("sid", "Debian"),
        ("jammy", "Ubuntu"),
        ("jammy-updates", "Ubuntu"),
        ("noble-security", "Ubuntu"),
        ("UNRELEASED", None),
        ("experimental", None),
        ("bananas", None),
    ],
)
def test_infer_vendor(distribution, expected):
    assert infer_vendor(distribution) == expected


def write_origin(directory, filename, vendor):
    (directory / filename).write_text(
        f"Vendor: {vendor}\n", encoding="utf-8"
    )


def test_current_vendor_reads_default_origin(tmp_path, monkeypatch):
    write_origin(tmp_path, "default", "Derivative")
    monkeypatch.setenv("DPKG_ORIGINS_DIR", str(tmp_path))
    monkeypatch.delenv("DEB_VENDOR", raising=False)
    assert distributions_module.current_vendor() == "Derivative"


def test_current_vendor_uses_deb_vendor(tmp_path, monkeypatch):
    write_origin(tmp_path, "default", "Debian")
    write_origin(tmp_path, "ubuntu", "Ubuntu")
    monkeypatch.setenv("DPKG_ORIGINS_DIR", str(tmp_path))
    monkeypatch.setenv("DEB_VENDOR", "Ubuntu")
    assert distributions_module.current_vendor() == "Ubuntu"


def test_unknown_deb_vendor_falls_back_to_default(tmp_path, monkeypatch):
    write_origin(tmp_path, "default", "Ubuntu")
    monkeypatch.setenv("DPKG_ORIGINS_DIR", str(tmp_path))
    monkeypatch.setenv("DEB_VENDOR", "Nonexistent")
    assert distributions_module.current_vendor() == "Ubuntu"


def test_empty_deb_vendor_uses_default(tmp_path, monkeypatch):
    write_origin(tmp_path, "default", "Ubuntu")
    monkeypatch.setenv("DPKG_ORIGINS_DIR", str(tmp_path))
    monkeypatch.setenv("DEB_VENDOR", "")
    assert distributions_module.current_vendor() == "Ubuntu"


def test_deb_vendor_origin_without_vendor_field_returns_none(
    tmp_path, monkeypatch
):
    (tmp_path / "broken").write_text("Bugs: example\n", encoding="utf-8")
    write_origin(tmp_path, "default", "Ubuntu")
    monkeypatch.setenv("DPKG_ORIGINS_DIR", str(tmp_path))
    monkeypatch.setenv("DEB_VENDOR", "broken")
    assert distributions_module.current_vendor() is None


def test_vendor_filename_variants(tmp_path, monkeypatch):
    write_origin(tmp_path, "my-vendor", "My Vendor")
    monkeypatch.setenv("DPKG_ORIGINS_DIR", str(tmp_path))
    monkeypatch.setenv("DEB_VENDOR", "My Vendor")
    assert distributions_module.current_vendor() == "My Vendor"


def test_missing_vendor_metadata_returns_none(tmp_path, monkeypatch):
    monkeypatch.setenv("DPKG_ORIGINS_DIR", str(tmp_path))
    monkeypatch.delenv("DEB_VENDOR", raising=False)
    assert distributions_module.current_vendor() is None


def test_ubuntu_release_validity():
    assert ubuntu_release_valid("jammy")
    assert ubuntu_release_valid("resolute")
    assert not ubuntu_release_valid("bananas")


def test_ubuntu_supported_releases():
    releases = ubuntu_supported_releases()
    assert "jammy" in releases
    assert "resolute" in releases


def make_vendor_args(**overrides):
    values = {
        "vendor": None,
        "distribution": None,
        "nmu": False,
        "bin_nmu": False,
        "qa": False,
        "bpo": False,
        "sloppy": False,
        "stable": False,
        "lts": False,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize(
    "distribution,expected",
    [
        ("bookworm", "Debian"),
        ("jammy", "Ubuntu"),
    ],
)
def test_get_vendor_prefers_distribution_inference(distribution, expected):
    args = make_vendor_args(distribution=distribution)
    assert cli_module.get_vendor(args) == expected


def test_get_vendor_falls_back_to_current_vendor(monkeypatch):
    monkeypatch.setattr(cli_module, "current_vendor", lambda: "Ubuntu")
    args = make_vendor_args(distribution="UNRELEASED")
    assert cli_module.get_vendor(args) == "Ubuntu"


def test_explicit_vendor_wins_over_distribution():
    args = make_vendor_args(vendor="Tanglu", distribution="jammy")
    assert cli_module.get_vendor(args) == "Tanglu"


def test_debian_backports_are_oldstable_then_stable(monkeypatch):
    install_debian_info(monkeypatch, stable="trixie", old="bookworm")
    assert debian_backports() == [
        "bookworm-backports",
        "trixie-backports",
    ]


def test_debian_backports_unknown_without_distro_info(monkeypatch):
    monkeypatch.setattr(distributions_module, "_debian_info", None)
    monkeypatch.setattr(distributions_module, "_info_loaded", True)
    assert debian_backports() is None


@pytest.mark.parametrize(
    "distribution",
    [
        "experimental",
        "unstable",
        "sid",
        "UNRELEASED",
        "proposed-updates",
        "stable",
        "oldstable",
        "oldoldstable",
        "testing",
        "testing-proposed-updates",
        "testing-security",
        "buster",
        "bullseye",
        "bookworm",
        "trixie",
        "forky",
        "buster-security",
        "bullseye-proposed-updates",
        "bookworm-security",
        "trixie-proposed-updates",
        "forky-security",
        "bookworm-backports",
        "trixie-backports",
    ],
)
def test_debian_known_distribution_does_not_warn(
    monkeypatch, caplog, distribution
):
    install_debian_info(monkeypatch)
    caplog.set_level("WARNING", logger="dch_python")
    cli_module.check_distribution(distribution, False, "Debian")
    assert "Recognised distributions" not in caplog.text


def test_debian_invalid_distribution_warns_even_when_forced(
    monkeypatch, caplog
):
    install_debian_info(monkeypatch)
    caplog.set_level("WARNING", logger="dch_python")

    cli_module.check_distribution("bananas", False, "Debian")
    cli_module.check_distribution("bananas", True, "Debian")

    warnings = [
        record.message
        for record in caplog.records
        if "Recognised distributions" in record.message
    ]
    assert len(warnings) == 2
    assert warnings[0] == (
        "Recognised distributions are: \n"
        "experimental, unstable, testing, stable, oldstable, oldoldstable,\n"
        "{forky,trixie,bookworm,bullseye,buster}-proposed-updates,\n"
        "{testing,stable,oldstable,oldoldstable}-proposed-updates,\n"
        "{forky,trixie,bookworm,bullseye,buster}-security,\n"
        "{testing,stable,oldstable,oldoldstable}}-security, "
        "bookworm-backports, trixie-backports and UNRELEASED.\n"
        "Using your request anyway."
    )


def test_debian_backports_follow_current_stable_and_oldstable(
    monkeypatch, caplog
):
    install_debian_info(monkeypatch, stable="bookworm", old="bullseye")
    caplog.set_level("WARNING", logger="dch_python")

    cli_module.check_distribution("bookworm-backports", False, "Debian")
    assert "Recognised distributions" not in caplog.text

    cli_module.check_distribution("trixie-backports", False, "Debian")
    assert "Recognised distributions" in caplog.text
    assert "bullseye-backports, bookworm-backports" in caplog.text
    assert ", trixie-backports" not in caplog.text


def test_debian_missing_distro_info_warns_about_backports(
    monkeypatch, caplog
):
    monkeypatch.setattr(distributions_module, "_debian_info", None)
    monkeypatch.setattr(distributions_module, "_info_loaded", True)
    caplog.set_level("WARNING", logger="dch_python")

    cli_module.check_distribution("bananas", False, "Debian")

    assert (
        "Unable to determine Debian's backport distributions."
        in caplog.text
    )
    assert ", bookworm-backports" not in caplog.text


@pytest.mark.parametrize(
    "distribution",
    ["jammy", "jammy-updates", "noble-security", "noble-backports"],
)
def test_ubuntu_known_distribution_does_not_warn(
    monkeypatch, caplog, distribution
):
    install_ubuntu_info(
        monkeypatch,
        valid=("jammy", "noble"),
        supported=("jammy", "noble"),
    )
    caplog.set_level("WARNING", logger="dch_python")
    cli_module.check_ubuntu_distribution(distribution, False)
    assert "Recognised distributions" not in caplog.text


def test_ubuntu_invalid_distribution_warns_even_when_forced(
    monkeypatch, caplog
):
    install_ubuntu_info(
        monkeypatch,
        valid=("jammy", "noble"),
        supported=("jammy", "noble"),
    )
    caplog.set_level("WARNING", logger="dch_python")

    cli_module.check_ubuntu_distribution("bananas", False)
    cli_module.check_ubuntu_distribution("bananas", True)

    warnings = [
        record.message
        for record in caplog.records
        if "Recognised distributions" in record.message
    ]
    assert len(warnings) == 2
    assert warnings[0] == (
        "Recognised distributions are:\n"
        "{jammy,noble}{,-updates,-security,-proposed,-backports} "
        "and UNRELEASED.\n"
        "Using your request anyway."
    )


def test_ubuntu_distribution_check_is_case_sensitive(monkeypatch, caplog):
    install_ubuntu_info(monkeypatch, valid=("jammy",), supported=("jammy",))
    caplog.set_level("WARNING", logger="dch_python")
    cli_module.check_ubuntu_distribution("Jammy", False)
    assert "Recognised distributions" in caplog.text


def test_ubuntu_missing_distro_info_warns(monkeypatch, caplog):
    monkeypatch.setattr(distributions_module, "_ubuntu_info", None)
    monkeypatch.setattr(distributions_module, "_info_loaded", True)
    caplog.set_level("WARNING", logger="dch_python")

    cli_module.check_ubuntu_distribution("jammy", False)

    assert (
        "Unable to determine if jammy is a valid Ubuntu release."
        in caplog.text
    )


def test_unknown_vendor_is_not_checked(caplog):
    caplog.set_level("WARNING", logger="dch_python")
    cli_module.check_distribution("bananas", False, "Tanglu")
    assert "Recognised distributions" not in caplog.text


@pytest.mark.parametrize(
    "flag",
    ["nmu", "bin_nmu", "qa", "bpo", "sloppy", "stable", "lts"],
)
def test_ubuntu_upload_types_use_debian_rules(flag):
    args = make_vendor_args(vendor="Ubuntu", **{flag: True})
    assert cli_module.get_vendor(args) == "Debian"


def test_ubuntu_security_upload_keeps_ubuntu_vendor():
    args = make_vendor_args(vendor="Ubuntu", security=True)
    assert cli_module.get_vendor(args) == "Ubuntu"


def test_get_vendor_defaults_to_debian_without_vendor_metadata(monkeypatch):
    monkeypatch.setattr(cli_module, "current_vendor", lambda: None)
    args = make_vendor_args()
    assert cli_module.get_vendor(args) == "Debian"
