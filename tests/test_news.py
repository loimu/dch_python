from dch_python.news import NewsParser, format_news_text


def test_format_news_text_uses_free_form_paragraph():
    assert format_news_text("A NEWS item") == "  A NEWS item"


def test_format_news_text_wraps_first_and_continuation_lines():
    text = (
        "This is a very long news item that should wrap across multiple "
        "lines because it exceeds the width of the NEWS format used by dch "
        "when it writes entries into the file."
    )
    lines = format_news_text(text).splitlines()
    assert lines == [
        "  This is a very long news item that should wrap across multiple lines",
        "  because it exceeds the width of the NEWS format used by dch when it",
        "  writes entries into the file.",
    ]
    assert all(len(line) <= 72 for line in lines)


def test_format_news_text_does_not_add_a_bullet():
    assert format_news_text("plain paragraph") == "  plain paragraph"
    assert format_news_text("plain paragraph").startswith("  p")


def test_format_news_text_empty():
    assert format_news_text("") == ""
    assert format_news_text("   ") == ""


def test_format_news_text_preserves_internal_spacing():
    assert format_news_text("one  two   three") == "  one  two   three"
    assert format_news_text("  leading spaces") == "    leading spaces"


def test_format_news_text_wraps_unicode_by_character_count():
    lines = format_news_text("café " * 40).splitlines()
    assert [len(line.split()) for line in lines] == [14, 13, 13]
    assert all(len(line) <= 72 for line in lines)


def test_format_news_text_splits_long_unicode_words_by_characters():
    accented = format_news_text("é" * 100).splitlines()
    assert [len(line) - 2 for line in accented] == [70, 30]
    assert all(line.startswith("  ") for line in accented)

    emoji = format_news_text("😀" * 20).splitlines()
    assert [len(line) - 2 for line in emoji] == [20]


def test_news_parser_round_trip(tmp_path):
    content = (
        "pkg (1.0-1) unstable; urgency=medium\n"
        "\n"
        "  A free-form paragraph.\n"
        "\n"
        "  Another paragraph.\n"
        "\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    )
    path = tmp_path / "NEWS"
    path.write_text(content, encoding="utf-8")

    parser = NewsParser(str(path))
    data = parser.parse()

    assert data["Source"] == "pkg"
    assert data["Version"] == "1.0-1"
    assert data["Distribution"] == "unstable"
    assert data["Urgency"] == "medium"
    assert "A free-form paragraph." in data["Body"]
    assert parser.render() == content.rstrip("\n")


def test_news_parser_preserves_following_stanzas(tmp_path):
    content = (
        "pkg (2.0-1) unstable; urgency=medium\n"
        "\n"
        "  Top paragraph.\n"
        "\n"
        " -- Top User <top@example.com>  Sun, 29 Nov 2026 12:00:00 +0000\n"
        "\n"
        "pkg (1.0-1) stable; urgency=low\n"
        "\n"
        "  Older paragraph.\n"
        "\n"
        " -- Old User <old@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    )
    path = tmp_path / "NEWS"
    path.write_text(content, encoding="utf-8")

    parser = NewsParser(str(path))
    parser.parse()

    assert parser.render() == content.rstrip("\n")
    assert "pkg (1.0-1) stable" in parser.rest


def test_news_parser_appends_paragraph_before_footer(tmp_path):
    content = (
        "pkg (1.0-1) unstable; urgency=medium\n"
        "\n"
        "  Existing paragraph.\n"
        "\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    )
    path = tmp_path / "NEWS"
    path.write_text(content, encoding="utf-8")
    parser = NewsParser(str(path))
    parser.parse()

    parser.append_paragraph("New text")
    parser.write()

    assert path.read_text(encoding="utf-8") == (
        "pkg (1.0-1) unstable; urgency=medium\n"
        "\n"
        "  Existing paragraph.\n"
        "\n"
        "  New text\n"
        "\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    )


def test_news_parser_prepends_stanza(tmp_path):
    content = (
        "pkg (1.0-1) unstable; urgency=medium\n"
        "\n"
        "  Existing paragraph.\n"
        "\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    )
    path = tmp_path / "NEWS"
    path.write_text(content, encoding="utf-8")
    parser = NewsParser(str(path))
    parser.parse()

    parser.prepend_entry(
        "pkg (2.0-1) UNRELEASED; urgency=high\n"
        "\n"
        "  New paragraph.\n"
        "\n"
        " -- Test User <test@example.com>  Sun, 29 Nov 2026 12:00:00 +0000\n",
        str(path),
    )

    assert path.read_text(encoding="utf-8").startswith(
        "pkg (2.0-1) UNRELEASED; urgency=high\n"
    )
    content = path.read_text(encoding="utf-8")
    assert content == (
        "pkg (2.0-1) UNRELEASED; urgency=high\n"
        "\n"
        "  New paragraph.\n"
        "\n"
        " -- Test User <test@example.com>  Sun, 29 Nov 2026 12:00:00 +0000\n"
        "\n"
        "pkg (1.0-1) unstable; urgency=medium\n"
        "\n"
        "  Existing paragraph.\n"
        "\n"
        " -- Test User <test@example.com>  Sat, 28 Nov 2026 12:00:00 +0000\n"
    )


def test_malformed_news_without_trailer_is_accepted_leniently(tmp_path):
    """NewsParser intentionally reuses ChangelogParser for malformed input.

    dch itself parses NEWS through Dpkg and then edits the verbatim file.
    This port keeps the shared lenient stanza splitter: a NEWS file with no
    trailer still parses its header/body, and the writer does not invent a
    trailer.  This is a documented safe divergence from Perl/Dpkg warnings.
    """
    content = (
        "pkg (1.0-1) unstable; urgency=medium\n"
        "\n"
        "  A paragraph without a trailer.\n"
    )
    path = tmp_path / "NEWS"
    path.write_text(content, encoding="utf-8")

    parser = NewsParser(str(path))
    data = parser.parse()

    assert data["Source"] == "pkg"
    assert data["Version"] == "1.0-1"
    assert parser.footer == ""
    assert parser.render() == content.rstrip("\n")

    parser.append_paragraph("Another paragraph")
    parser.write()
    rewritten = path.read_text(encoding="utf-8")
    assert "  Another paragraph\n" in rewritten
    assert " -- " not in rewritten
