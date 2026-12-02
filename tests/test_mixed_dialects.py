"""Offline regressions for calls interleaved across tool-call dialects."""

import pytest

from toolcall_rescue import rescue, rescue_first, strip


def test_hermes_followed_by_bare_json():
    content = (
        '<tool_call>{"name":"first","arguments":{"n":1}}</tool_call>\n'
        '{"name":"second","arguments":{"n":2}}'
    )
    assert rescue(content) == [
        {"name": "first", "arguments": {"n": 1}},
        {"name": "second", "arguments": {"n": 2}},
    ]
    assert strip(content) == ""


@pytest.mark.parametrize("reverse", [False, True])
def test_all_dialects_follow_textual_order(reverse):
    blocks = [
        ('{"name":"bare","arguments":{}}', "bare"),
        ('<tool_call>{"name":"hermes","arguments":{}}</tool_call>', "hermes"),
        ('```json\n{"name":"fenced","arguments":{}}\n```', "fenced"),
        ('<invoke name="xml"></invoke>', "xml"),
    ]
    if reverse:
        blocks.reverse()
    content = "before\n" + "\n".join(block for block, _ in blocks) + "\nafter"
    expected = [{"name": name, "arguments": {}} for _, name in blocks]
    assert rescue(content) == expected
    assert rescue_first(content) == expected[0]
    assert strip(content) == "before\n\nafter"


def test_mixed_dialects_inside_one_fence():
    content = (
        '```text\n'
        '<tool_call>{"name":"first"}</tool_call>\n'
        '{"name":"second","arguments":{}}\n'
        '<invoke name="third"></invoke>\n'
        '```'
    )
    assert rescue(content) == [
        {"name": "first", "arguments": {}},
        {"name": "second", "arguments": {}},
        {"name": "third", "arguments": {}},
    ]
    assert strip(content) == ""


@pytest.mark.parametrize(
    "content",
    [
        '<tool_call>{"name":"only","arguments":{}}</tool_call>',
        '```json\n{"name":"only","arguments":{}}\n```',
        '```text\n<tool_call>{"name":"only"}</tool_call>\n```',
        '<invoke name="only"><parameter name="payload">'
        '{"name":"inner","arguments":{}}</parameter></invoke>',
    ],
    ids=["hermes", "fenced-json", "fenced-hermes", "invoke-json-parameter"],
)
def test_wrapped_call_is_returned_once(content):
    expected_args = (
        {"payload": {"name": "inner", "arguments": {}}}
        if content.startswith("<invoke") else {}
    )
    assert rescue(content) == [{"name": "only", "arguments": expected_args}]
    assert strip(content) == ""


def test_arrays_keep_all_calls_with_their_spans():
    content = (
        '[{"name":"first","arguments":{}},{"name":"second","arguments":{}}]\n'
        '<tool_call>[{"name":"third"},{"name":"fourth"}]</tool_call>\n'
        '```json\n{"tool_calls":[{"function":{"name":"fifth","arguments":{}}},'
        '{"function":{"name":"sixth","arguments":{}}}]}\n```'
    )
    assert rescue(content) == [
        {"name": name, "arguments": {}}
        for name in ("first", "second", "third", "fourth", "fifth", "sixth")
    ]
    assert strip(content) == ""


def test_identical_calls_at_distinct_spans_are_preserved():
    call = '{"name":"repeat","arguments":{}}'
    content = call + "\n<tool_call>" + call + "</tool_call>\n" + call
    assert rescue(content) == [{"name": "repeat", "arguments": {}}] * 3
    assert strip(content) == ""


def test_mixed_fullwidth_dsml_removes_wrappers():
    content = (
        'before\n```json\n{"name":"first","arguments":{}}\n```\n'
        '\uff1c\uff5cDSML\uff5ctool_calls\uff1e'
        '\uff1c\uff5cDSML\uff5cinvoke name="second"\uff1e'
        '\uff1c\uff5cDSML\uff5cparameter name="value"\uff1e7'
        '\uff1c\uff5cDSML\uff5cparameter\uff1e'
        '\uff1c\uff5cDSML\uff5cinvoke\uff1e'
        '\uff1c\uff5cDSML\uff5ctool_calls\uff1e\n'
        '{"name":"third","arguments":{}}\nafter'
    )
    assert rescue(content) == [
        {"name": "first", "arguments": {}},
        {"name": "second", "arguments": {"value": "7"}},
        {"name": "third", "arguments": {}},
    ]
    assert strip(content) == "before\n\nafter"


@pytest.mark.parametrize(
    "content",
    [
        '  {"name":"record","age":3}\n',
        '```json\n{"name":"record","age":3}\n```',
    ],
    ids=["bare", "fenced"],
)
def test_ordinary_json_is_unchanged(content):
    assert rescue(content) == []
    assert strip(content) == content


def test_ordinary_json_survives_beside_rescued_calls():
    data = '{"name":"record","age":3}'
    content = (
        data + '\n<tool_call>{"name":"first"}</tool_call>\n'
        '{"name":"second","arguments":{}}'
    )
    assert rescue(content) == [
        {"name": "first", "arguments": {}},
        {"name": "second", "arguments": {}},
    ]
    assert strip(content) == data
