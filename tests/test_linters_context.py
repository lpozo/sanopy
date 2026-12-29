"""Tests for context extraction."""

import ast
from pathlib import Path

import pytest

from sanopy.linters import context as context_module
from sanopy.linters.context import (
    CONTENT_NOT_SUPPLIED,
    ContentCache,
    SnippetProvider,
    SourceAnalyzer,
    get_linter_context,
    read_file_content,
)

CLASS_FUNC_CONTENT = "class MyClass:\n    def my_func(self):\n        pass\n"


def _write(tmp_path: Path, name: str, content: str) -> Path:
    """Write a file into tmp_path and return its path."""
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def test_read_file_content(tmp_path) -> None:
    """read_file_content returns text or None for unreadable files."""
    test_file = _write(tmp_path, "test.py", "x = 1\n")
    assert read_file_content(test_file) == "x = 1\n"

    assert read_file_content(tmp_path / "missing.py") is None

    binary = tmp_path / "binary.py"
    binary.write_bytes(b"\xff\xfe\xfd")
    assert read_file_content(binary) is None


@pytest.mark.parametrize(
    "content, line_start, line_end, context_lines, expected",
    [
        # Basic extraction with surrounding context
        (
            "def foo():\n    pass\n\ndef bar():\n    return 1\n",
            2,
            None,
            1,
            "def foo():\n    pass\n",
        ),
        # Explicit line end with no surrounding context
        ("1\n2\n3\n4\n5\n", 2, 4, 0, "2\n3\n4"),
        # Line start beyond file length
        ("line1\nline2\nline3", 10, None, 5, ""),
        # Context wider than the file is clamped
        ("line1\nline2\nline3", 1, None, 10, "line1\nline2\nline3"),
        # Zero context lines without an explicit end
        ("1\n2\n3", 2, None, 0, "2"),
    ],
)
def test_snippet_provider_extract(
    tmp_path,
    content: str,
    line_start: int,
    line_end: int | None,
    context_lines: int,
    expected: str,
) -> None:
    """Test extracting raw snippets from files."""
    test_file = _write(tmp_path, "test.py", content)

    snippet = SnippetProvider.extract(
        test_file, line_start, line_end, context_lines
    )

    assert snippet == expected


@pytest.mark.parametrize(
    "snippet, start_line, expected",
    [
        ("line1\nline2", 10, "  10 | line1\n  11 | line2"),
        ("", 1, ""),
        ("single", 5, "   5 | single"),
        ("a\nb\nc", 0, "   0 | a\n   1 | b\n   2 | c"),
    ],
)
def test_snippet_provider_format(
    snippet: str, start_line: int, expected: str
) -> None:
    """Test formatting snippets with line numbers."""
    assert SnippetProvider.format(snippet, start_line) == expected


def test_snippet_provider_extract_uses_provided_content(tmp_path) -> None:
    """Extract uses caller-supplied content instead of re-reading the file."""
    test_file = _write(tmp_path, "test.py", "real content\n")

    snippet = SnippetProvider.extract(
        test_file, 1, context_lines=0, content="caller content\n"
    )

    assert snippet == "caller content"


def test_explicit_none_content_skips_the_disk(tmp_path, mocker) -> None:
    """content=None means known-unreadable and must never touch the file."""
    test_file = _write(tmp_path, "test.py", "x = 1\n")
    spy = mocker.spy(context_module, "read_file_content")

    assert SnippetProvider.extract(test_file, 1, content=None) == ""
    assert SourceAnalyzer.find_context_bounds(test_file, 1, content=None) == (
        0,
        "unknown context",
    )
    raw, start, info = get_linter_context(test_file, 1, content=None)
    assert raw == ""
    assert start == 1
    assert info == "unknown context"
    spy.assert_not_called()


def test_sentinel_content_reads_once(tmp_path, mocker) -> None:
    """The default sentinel triggers a single read of the file."""
    test_file = _write(tmp_path, "test.py", "def foo():\n    pass\n")
    spy = mocker.spy(context_module, "read_file_content")

    snippet = SnippetProvider.extract(
        test_file, 2, content=CONTENT_NOT_SUPPLIED
    )

    assert snippet == "def foo():\n    pass"
    spy.assert_called_once_with(test_file)


def test_content_cache_reads_once_and_caches_misses(tmp_path, mocker) -> None:
    """ContentCache reads each path at most once, misses included."""
    test_file = _write(tmp_path, "test.py", "x = 1\n")
    missing = tmp_path / "missing.py"
    spy = mocker.spy(context_module, "read_file_content")
    cache = ContentCache()

    assert cache.get(test_file) == "x = 1\n"
    assert cache.get(test_file) == "x = 1\n"
    assert len(spy.call_args_list) == 1

    assert cache.get(missing) is None
    assert cache.get(missing) is None
    assert len(spy.call_args_list) == 2


def test_context_cache_parses_each_file_once(tmp_path, mocker) -> None:
    """Semantic context is parsed once and reused across findings."""
    test_file = _write(
        tmp_path,
        "test.py",
        "def foo():\n    x = 1\n    return x\n",
    )
    cache = ContentCache()
    parse_spy = mocker.spy(ast, "parse")

    first = get_linter_context(test_file, 2, cache=cache)
    second = get_linter_context(test_file, 3, cache=cache)

    parse_spy.assert_called_once()
    assert first[2] == "in def foo"
    assert second[2] == "in def foo"


@pytest.mark.parametrize(
    "content, line_start, expected_fragment",
    [
        # Inside a method
        (CLASS_FUNC_CONTENT, 3, "in def my_func"),
        # At class level
        (CLASS_FUNC_CONTENT, 1, "in class MyClass"),
        # Method header line resolves to the method
        (CLASS_FUNC_CONTENT, 2, "in def my_func"),
        # Module scope
        ("x = 1\ny = 2\n", 2, "in module scope"),
        # Async function
        ("async def my_async():\n    pass\n", 2, "in def my_async"),
        # Innermost nested function wins
        ("def outer():\n    def inner():\n        pass\n", 3, "in def inner"),
        # Method inside a class
        ("class A:\n    def m(self):\n        pass\n", 2, "in def m"),
    ],
)
def test_find_context_bounds(
    tmp_path, content: str, line_start: int, expected_fragment: str
) -> None:
    """Test semantic context detection for a line."""
    test_file = _write(tmp_path, "context.py", content)

    _, info = SourceAnalyzer.find_context_bounds(test_file, line_start)

    assert expected_fragment in info


def test_find_context_bounds_uses_provided_content(tmp_path) -> None:
    """find_context_bounds uses caller-supplied content, not the file."""
    test_file = _write(
        tmp_path,
        "context.py",
        "def real_func():\n    pass\n",
    )

    _, info = SourceAnalyzer.find_context_bounds(
        test_file, 2, content="class CallerClass:\n    pass\n"
    )

    assert "in class CallerClass" in info


def test_find_context_bounds_fallback_uses_provided_content(tmp_path) -> None:
    """The AST-failure fallback uses caller content instead of re-reading."""
    test_file = _write(
        tmp_path,
        "context.py",
        "def real_func(\n    pass\n",
    )

    _, info = SourceAnalyzer.find_context_bounds(
        test_file, 2, content="def caller_func(\n    pass\n"
    )

    assert "in def caller_func" in info


@pytest.mark.parametrize(
    "content, line_start, expected_fragment",
    [
        # Fallback string search for invalid syntax
        ("def unmatched_paren(\n    pass\n", 2, "in def unmatched_paren"),
        # No class/def found falls back to module scope
        ("print('hello')\nprint('world')", 2, "in module scope"),
        # Line index beyond the file falls back to module scope
        ("line1", 10, "in module scope"),
    ],
)
def test_find_context_bounds_fallback(
    tmp_path, content: str, line_start: int, expected_fragment: str
) -> None:
    """Test context detection when AST parsing fails or cannot locate."""
    test_file = _write(tmp_path, "fallback.py", content)

    idx, info = SourceAnalyzer.find_context_bounds(test_file, line_start)

    assert idx == 0
    assert expected_fragment in info


def test_find_context_bounds_fallback_skips_lines_beyond_file(
    tmp_path,
) -> None:
    """Fallback scans past the last line without index error.

    With a syntax error and a line_start far beyond the file, the fallback
    must skip indices past the end of the line list before matching.
    """
    test_file = _write(tmp_path, "fallback.py", "x = (1\n")

    idx, info = SourceAnalyzer.find_context_bounds(test_file, 50)

    assert idx == 39
    assert "in module scope" in info


@pytest.mark.parametrize(
    "content, line_start, context_lines, expected_start",
    [
        ("line 1\nline 2\nline 3\n", 2, 1, 1),
        ("x = 1\ny = 2\nz = 3\n", 2, 5, 1),
    ],
)
def test_get_linter_context(
    tmp_path,
    content: str,
    line_start: int,
    context_lines: int,
    expected_start: int,
) -> None:
    """Test the unified context helper wrapper."""
    test_file = _write(tmp_path, "test.py", content)

    raw, start, info = get_linter_context(
        test_file, line_start, context_lines=context_lines
    )

    assert raw
    assert start == expected_start
    assert "module scope" in info


def test_get_linter_context_uses_provided_content(tmp_path) -> None:
    """get_linter_context uses supplied content instead of reading the file."""
    test_file = _write(
        tmp_path,
        "test.py",
        "def real_func():\n    pass\n",
    )

    raw, start, info = get_linter_context(
        test_file,
        2,
        context_lines=1,
        content="class CallerClass:\n    def m(self):\n        pass\n",
    )

    assert raw == "class CallerClass:\n    def m(self):\n        pass"
    assert "in def m" in info


@pytest.mark.parametrize(
    "file_path",
    [Path("non_existent.py"), Path("missing/dir/other.py")],
)
def test_missing_file(file_path: Path) -> None:
    """Test that missing files degrade gracefully."""
    assert SnippetProvider.extract(file_path, 1) == ""

    idx, info = SourceAnalyzer.find_context_bounds(file_path, 1)
    assert idx == 0
    assert "unknown context" in info

    raw, start, info = get_linter_context(file_path, 1)
    assert raw == ""
    assert start == 1
    assert "unknown context" in info


def test_unicode_decode_error(tmp_path) -> None:
    """Test handling of non-UTF-8 files."""
    test_file = tmp_path / "binary.py"
    test_file.write_bytes(b"\xff\xfe\xfd")

    assert SnippetProvider.extract(test_file, 1) == ""

    idx, info = SourceAnalyzer.find_context_bounds(test_file, 1)
    assert idx == 0
    assert "unknown context" in info


@pytest.mark.parametrize(
    "line_end, expected",
    [
        pytest.param(None, "b = 2", id="open-ended"),
        pytest.param(3, "b = 2\nc = 3", id="explicit-end"),
    ],
)
def test_cached_linter_context_line_end(tmp_path, line_end, expected) -> None:
    """With a cache, the snippet honours an optional line_end."""
    test_file = _write(tmp_path, "test.py", "a = 1\nb = 2\nc = 3\n")

    raw, _, _ = get_linter_context(
        test_file, 2, line_end, 0, cache=ContentCache()
    )

    assert raw == expected


def test_cached_linter_context_reuses_fallback_lookup(tmp_path) -> None:
    """Repeated lookups in an unparseable file hit the fallback cache."""
    test_file = _write(tmp_path, "test.py", "def broken(:\n    pass\n")
    cache = ContentCache()

    first = get_linter_context(test_file, 2, cache=cache)
    second = get_linter_context(test_file, 2, cache=cache)

    assert first == second
    assert first[2] == "in def broken"
