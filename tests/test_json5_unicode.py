"""Focused Unicode escape tests for the tolerant JSON parser."""

from __future__ import annotations

import json

import pytest

from toolcall_rescue._json5 import loads


def test_escaped_surrogate_pair_matches_json_and_encodes_as_utf8():
    source = r'"\uD83D\uDE00"'

    value = loads(source)

    assert value == json.loads(source)
    assert value.encode("utf-8") == b"\xf0\x9f\x98\x80"


def test_escaped_surrogate_pair_with_adjacent_text():
    source = r'"before\uD83D\uDE00after"'

    assert loads(source) == json.loads(source) == "before\U0001f600after"


def test_bmp_unicode_escape_is_unchanged():
    source = r'"\u263A"'

    assert loads(source) == json.loads(source) == "\u263a"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (r'"\uD83D"', "\ud83d"),
        (r'"\uDE00"', "\ude00"),
        (r'"\uD83D\u0041"', "\ud83dA"),
        (r'"\uD83Dx"', "\ud83dx"),
    ],
)
def test_lone_or_mismatched_surrogate_escapes_are_preserved(source, expected):
    assert loads(source) == json.loads(source) == expected
