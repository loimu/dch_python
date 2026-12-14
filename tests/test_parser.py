import os
import pytest
from dch_python.parser import ChangelogParser, format_stanza_header

@pytest.fixture
def temp_changelog(tmp_path):
    """Creates a temporary changelog file for testing."""
    content = (
        "krus_test (4:2.10.0-1) un                            \n"
        "Maintainer <tester@example.com>                      \n"
        "\n"
        " * First changelog entry\n"
        " * Second changelog entry\n"
        "-- Tester <tester@example.com>  2026-11-28\n"
    )
    f = tmp_path / "Changelog"
    f.write_text(content, encoding="utf-8")
    return f

def test_parse_valid_changellog(temp_changelog):
    parser = ChangelogParser(str(temp_changelog))
    data = parser.parse()
    
    assert data["Source"] == "krus_test"
    assert "First changelog entry" in data["Changes"]
    assert "Second changelog entry" in data["Changes"]
    assert "Maintainer <tester@example.com>" in data["Changes"]

def test_append_entry(temp_changelog, tmp_path):
    parser = ChangelogParser(str(temp_changelog))
    new_entry_text = "* New entry\n\n"
    output_path = tmp_path / "Changelog.new"
    
    parser.append_entry(new_entry_text, str(output_path))
    
    with open(output_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    assert "* New entry" in content
    assert "krus_test (4:2.10.0-1)" in content


def test_format_stanza_header_binary_only():
    assert (
        format_stanza_header(
            "krusader", "1.0-1+b1", "UNRELEASED", "medium",
            binary_only=True,
        )
        == "krusader (1.0-1+b1) UNRELEASED; urgency=medium, "
        "binary-only=yes"
    )


def test_parse_binary_only_header(tmp_path):
    changelog = tmp_path / "changelog"
    changelog.write_text(
        "krusader (1.0-1+b1) UNRELEASED; urgency=medium, "
        "binary-only=yes\n\n"
        "  * Binary-only non-maintainer upload for amd64; no source changes.\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    parser = ChangelogParser(str(changelog))
    data = parser.parse()
    assert data["Urgency"] == "medium"
    assert parser.binary_only is True


def test_update_header_preserves_binary_only(tmp_path):
    changelog = tmp_path / "changelog"
    changelog.write_text(
        "krusader (1.0-1+b1) UNRELEASED; urgency=medium, "
        "binary-only=yes\n\n"
        "  * Entry\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    parser = ChangelogParser(str(changelog))
    parser.parse()
    parser.update_header("krusader", "1.0-1+b1", "unstable", "low")
    assert parser.header == (
        "krusader (1.0-1+b1) unstable; urgency=low, binary-only=yes"
    )


def test_indented_double_dash_is_body_text(tmp_path):
    changelog = tmp_path / "changelog"
    changelog.write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Entry\n"
        "  -- not a trailer\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    parser = ChangelogParser(str(changelog))
    parser.parse()
    assert parser.footer == (
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000"
    )
    assert "  -- not a trailer" in parser.changes


def test_write_preserves_trailing_blank_lines(tmp_path):
    content = (
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
        "\n\n"
    )
    path = tmp_path / "changelog"
    path.write_text(content, encoding="utf-8")
    parser = ChangelogParser(str(path))
    parser.parse()
    out = tmp_path / "out"
    parser.write(str(out))
    assert out.read_text(encoding="utf-8") == content


def test_write_preserves_crlf_line_endings(tmp_path):
    content = (
        "krusader (1.0-1) unstable; urgency=medium\r\n\r\n"
        "  * Old\r\n\r\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\r\n"
        "\r\n"
        "krusader (0.9-1) stable; urgency=low\r\n\r\n"
        "  * Older\r\n\r\n"
        " -- Old <old@example.com>  Fri, 27 Nov 2026 12:00:00 +0000\r\n"
    )
    path = tmp_path / "changelog"
    path.write_bytes(content.encode("utf-8"))
    parser = ChangelogParser(str(path))
    parser.parse()
    out = tmp_path / "out"
    parser.write(str(out))
    assert out.read_bytes() == content.encode("utf-8")


def test_append_rest_normalizes_gap_and_drops_comments(tmp_path):
    path = tmp_path / "changelog"
    path.write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
        "\n"
        "# comment between stanzas\n"
        "\n\n"
        "krusader (0.9-1) stable; urgency=low\n\n"
        "  * Older\n\n"
        " -- Old <old@example.com>  Fri, 27 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    parser = ChangelogParser(str(path))
    parser.parse()
    assert parser.append_rest() == (
        "\n"
        "krusader (0.9-1) stable; urgency=low\n\n"
        "  * Older\n\n"
        " -- Old <old@example.com>  Fri, 27 Nov 2026 12:00:00 +0000\n"
    )
    assert "# comment between stanzas" not in parser.append_rest()


def test_append_rest_is_empty_without_a_following_stanza(tmp_path):
    path = tmp_path / "changelog"
    path.write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
        "\ncomments after the trailer\n",
        encoding="utf-8",
    )
    parser = ChangelogParser(str(path))
    parser.parse()
    assert parser.append_rest() == ""


def test_append_to_top_merges_into_first_current_maintainer_block(tmp_path):
    path = tmp_path / "changelog"
    path.write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  [ Test User ]\n"
        "  * Current change.\n\n"
        "  [ Other Maint ]\n"
        "  * Other change.\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    parser = ChangelogParser(str(path))
    parser.parse()
    parser.append_to_top(
        ["  * New text"],
        maintainer="Test User",
        existing_maintainer="Old Maint",
    )
    out = tmp_path / "out"
    parser.write(str(out))
    assert out.read_text(encoding="utf-8") == (
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  [ Test User ]\n"
        "  * Current change.\n"
        "  * New text\n\n"
        "  [ Other Maint ]\n"
        "  * Other change.\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    )


def test_append_to_top_without_merge_adds_a_new_block(tmp_path):
    path = tmp_path / "changelog"
    path.write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  [ Test User ]\n"
        "  * Current change.\n\n"
        "  [ Other Maint ]\n"
        "  * Other change.\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    parser = ChangelogParser(str(path))
    parser.parse()
    added = parser.append_to_top(
        ["  * New text"],
        maintainer="Test User",
        existing_maintainer="Old Maint",
        multimaint_merge=False,
    )
    assert added is True
    out = tmp_path / "out"
    parser.write(str(out))
    text = out.read_text(encoding="utf-8")
    assert (
        "  [ Other Maint ]\n"
        "  * Other change.\n\n"
        "  [ Test User ]\n"
        "  * New text\n\n"
        " -- Old Maint"
    ) in text


def test_apply_multimaint_label_uses_first_indented_line(tmp_path):
    path = tmp_path / "changelog"
    path.write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old change.\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    parser = ChangelogParser(str(path))
    parser.parse()
    parser.apply_multimaint_label("Old Maint", "Test User", True)
    out = tmp_path / "out"
    parser.write(str(out))
    assert (
        "  [ Old Maint ]\n"
        "  * Old change.\n"
    ) in out.read_text(encoding="utf-8")


def test_append_to_top_treats_empty_maintainer_as_a_value(tmp_path):
    path = tmp_path / "changelog"
    path.write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old change.\n\n"
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n",
        encoding="utf-8",
    )
    parser = ChangelogParser(str(path))
    parser.parse()
    added = parser.append_to_top(
        ["  * New text"],
        maintainer="",
        existing_maintainer="Old Maint",
    )
    assert added is True
    out = tmp_path / "out"
    parser.write(str(out))
    assert (
        "  [ Old Maint ]\n"
        "  * Old change.\n\n"
        "  [  ]\n"
        "  * New text"
    ) in out.read_text(encoding="utf-8")


def test_refresh_footer_normalises_crlf(tmp_path):
    path = tmp_path / "changelog"
    path.write_bytes(
        b"krusader (1.0-1) unstable; urgency=medium\r\n\r\n"
        b"  * Old\r\n\r\n"
        b" -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\r\n"
    )
    parser = ChangelogParser(str(path))
    parser.parse()
    parser.refresh_footer()
    assert parser.footer == (
        " -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000"
    )


def test_invalid_utf8_file_is_preserved_with_a_warning(tmp_path, caplog):
    content = (
        b"krusader (1.0-1) unstable; urgency=medium\n\n"
        b"  * Old \xff change.\n\n"
        b" -- Old Maint <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    )
    path = tmp_path / "changelog"
    path.write_bytes(content)
    parser = ChangelogParser(str(path))
    parser.parse()
    out = tmp_path / "out"
    parser.write(str(out))
    assert out.read_bytes() == content
    assert "does not map to Unicode" in caplog.text



def test_trailer_detection_accepts_any_double_dash_line(tmp_path):
    path = tmp_path / "changelog"
    path.write_text(
        "krusader (1.0-1) unstable; urgency=medium\n\n"
        "  * Old\n"
        " -- malformed trailer without an address\n"
        "krusader (0.9-1) stable; urgency=low\n",
        encoding="utf-8",
    )
    parser = ChangelogParser(str(path))
    parser.parse()
    assert parser.footer == " -- malformed trailer without an address"
    assert parser.rest == "krusader (0.9-1) stable; urgency=low\n"
    assert "  * Old" in parser.changes
