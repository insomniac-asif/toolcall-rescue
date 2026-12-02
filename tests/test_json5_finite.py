"""Focused numeric finiteness tests for the tolerant JSON parser."""

import pytest

from toolcall_rescue._json5 import JSON5Error, loads


@pytest.mark.parametrize("number", ["1e999", "-1e999"])
def test_rejects_exponent_overflow(number):
    with pytest.raises(JSON5Error):
        loads(number)


@pytest.mark.parametrize("number", ["1e999", "-1e999"])
def test_rejects_exponent_overflow_inside_call_argument(number):
    call = f'{{"name": "measure", "arguments": {{"value": {number}}}}}'

    with pytest.raises(JSON5Error):
        loads(call)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1e308", 1e308), ("+2.5e-3", 2.5e-3), ("-0.5", -0.5)],
)
def test_preserves_finite_float_parsing(text, expected):
    value = loads(text)

    assert value == expected
    assert isinstance(value, float)


@pytest.mark.parametrize(
    "text",
    ["9007199254740993", "9223372036854775807", "-9223372036854775808"],
)
def test_preserves_boundary_sized_integers_without_coercion(text):
    value = loads(text)

    assert value == int(text)
    assert isinstance(value, int)
