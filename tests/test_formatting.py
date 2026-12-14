"""Tests for the Perl-format-compatible changelog/NEWS filler."""

from dch_python.formatting import (
    format_changelog_entries,
    format_changelog_entry,
    format_news_text,
)


def test_changelog_first_line_uses_bullet_and_width_68():
    assert format_changelog_entry("simple") == "  * simple\n"
    text = "a" * 68
    assert format_changelog_entry(text) == "  * " + text + "\n"


def test_changelog_long_word_splits_at_field_width():
    text = "a" * 69
    assert format_changelog_entry(text) == (
        "  * " + "a" * 68 + "\n"
        "    a\n"
    )


def test_changelog_long_word_prefers_breaking_after_a_hyphen():
    text = "a" * 60 + "-" + "b" * 20
    assert format_changelog_entry(text) == (
        "  * " + "a" * 60 + "-\n"
        "    " + "b" * 20 + "\n"
    )


def test_changelog_word_moves_whole_to_the_continuation_line():
    text = "a" * 60 + " " + "b" * 20
    assert format_changelog_entry(text) == (
        "  * " + "a" * 60 + "\n"
        "    " + "b" * 20 + "\n"
    )


def test_changelog_preserves_first_line_leading_spaces():
    assert format_changelog_entry("   text") == "  *    text\n"


def test_changelog_internal_space_runs_are_kept():
    assert format_changelog_entry("one  two   three") == "  * one  two   three\n"


def test_changelog_trailing_whitespace_is_stripped():
    assert format_changelog_entry("trailing   ") == "  * trailing\n"


def test_changelog_newline_and_tab_become_spaces():
    assert format_changelog_entry("line1\nline2") == "  * line1 line2\n"
    assert format_changelog_entry("\tTabbed\ttext") == "  *  Tabbed text\n"


def test_changelog_carriage_return_is_a_hard_break():
    assert format_changelog_entry("line1\rline2") == (
        "  * line1\n"
        "    line2\n"
    )
    assert format_changelog_entry("line1\r\nline2") == (
        "  * line1\n"
        "    line2\n"
    )


def test_changelog_continuation_strips_leading_spaces_after_hard_break():
    assert format_changelog_entry("a\r  b") == "  * a\n    b\n"


def test_changelog_unicode_width_counts_characters():
    text = "é" * 69
    lines = format_changelog_entry(text).splitlines()
    assert [len(line) - 4 for line in lines] == [68, 1]


def test_changelog_empty_text_produces_nothing():
    assert format_changelog_entry("") == ""
    assert format_changelog_entry(" ") == "  *\n"


def test_changelog_entries_each_get_their_own_bullet():
    assert format_changelog_entries(["Closes: #123: ", "Fix it"]) == (
        "  * Closes: #123:\n"
        "  * Fix it\n"
    )


def test_news_first_line_uses_width_70_and_continuations_width_68():
    text = "x" * 71
    assert format_news_text(text) == (
        "  " + "x" * 70 + "\n"
        "  x"
    )


def test_news_word_moves_whole_and_keeps_prefix():
    text = "a" * 70 + " b"
    assert format_news_text(text) == "  " + "a" * 70 + "\n  b"


def test_news_preserves_leading_spaces_and_hard_breaks():
    assert format_news_text("  leading") == "    leading"
    assert format_news_text("line1\rline2") == "  line1\n  line2"


def test_news_unicode_wraps_by_character_count():
    assert format_news_text("é" * 69) == "  " + "é" * 69
    assert format_news_text("é" * 71) == (
        "  " + "é" * 70 + "\n  é"
    )


def test_news_whitespace_only_is_empty_after_stripping_final_newline():
    assert format_news_text("") == ""
    assert format_news_text("   ") == ""
