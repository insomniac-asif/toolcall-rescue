"""Offline regressions for calls interleaved across tool-call dialects."""

import json

import pytest

from toolcall_rescue import rescue, rescue_first, strip


@pytest.mark.parametrize(
    "operation, expected",
    [
        (rescue, [
            {"name": "first", "arguments": {"n": 1}},
            {"name": "second", "arguments": {"n": 2}},
        ]),
        (strip, ""),
    ],
    ids=["rescue-ordered-calls", "strip-removes-both"],
)
def test_hermes_followed_by_bare_json(operation, expected):
    content = (
        '<tool_call>{"name":"first","arguments":{"n":1}}</tool_call>\n'
        '{"name":"second","arguments":{"n":2}}'
    )
    assert operation(content) == expected


@pytest.mark.parametrize(
    "comment",
    [
        '// </tool_call> {"name":"comment_only","arguments":{}}\n',
        '/* </tool_call> {"name":"comment_only","arguments":{}} */\n',
    ],
    ids=["line-comment", "block-comment"],
)
@pytest.mark.parametrize(
    "operation, expected",
    [
        (rescue, [
            {"name": "first", "arguments": {}},
            {"name": "second", "arguments": {}},
        ]),
        (strip, ""),
    ],
    ids=["rescue-ordered-calls", "strip-removes-both"],
)
def test_hermes_trailing_comment_cannot_close_wrapper(comment, operation, expected):
    content = (
        '<tool_call>{"name":"first","arguments":{}} ' + comment
        + '</tool_call>\n{"name":"second","arguments":{}}'
    )
    assert operation(content) == expected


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


@pytest.mark.parametrize("beside_call", [False, True])
@pytest.mark.parametrize(
    "data",
    [
        json.dumps({"name": "record", "note": "<tool_call>{name:'inner'}</tool_call>"}),
        "{name:'record', note:'<invoke name=\"inner\"></invoke>'}",
    ],
    ids=["hermes-string", "invoke-string"],
)
def test_markup_inside_ordinary_json_is_data(data, beside_call):
    content = data
    expected = []
    if beside_call:
        content += '\n<invoke name="actual"></invoke>'
        expected = [{"name": "actual", "arguments": {}}]
    assert rescue(content) == expected
    assert rescue_first(content) == (expected[0] if expected else None)
    assert strip(content) == data
    assert strip(strip(content)) == data


@pytest.mark.parametrize("reverse", [False, True])
def test_interleaved_dsml_preserves_unrelated_fullwidth_and_json(reverse):
    prose = "before \uff1cvalue\uff1e \uff5c after"
    data = json.dumps({"note": "\uff1cvalue\uff1e <tool_calls> <|DSML|marker>"},
                      ensure_ascii=False)
    blocks = [
        ('{"name":"bare","arguments":{}}', "bare"),
        ('\uff1c\uff5cDSML\uff5ctool_calls\uff1e'
         '\uff1c\uff5cDSML\uff5cinvoke name="first"\uff1e'
         '\uff1c\uff5cDSML\uff5cinvoke\uff1e'
         '\uff1c\uff5cDSML\uff5ctool_calls\uff1e', "first"),
        ('```json\n{"name":"fenced","arguments":{}}\n```', "fenced"),
        ('<tool_calls><invoke name="second"></invoke></tool_calls>', "second"),
        ('<tool_call>{"name":"hermes"}</tool_call>', "hermes"),
    ]
    if reverse:
        blocks.reverse()
    content = prose + "\n" + "".join(block for block, _ in blocks) + "\n" + data
    expected = [{"name": name, "arguments": {}} for _, name in blocks]
    assert rescue(content) == expected
    assert rescue_first(content) == expected[0]
    assert strip(content) == prose + "\n\n" + data
    assert rescue(strip(content)) == []
    assert strip(strip(content)) == strip(content)


def test_fenced_body_offsets_do_not_escape_the_fence():
    prefix = "prefix " * 20
    body = (
        '{"name":"record","age":3}\nplain text\n'
        '<invoke name="first"><parameter name="payload">'
        '{"name":"inner","arguments":{}}</parameter></invoke>\n'
        '<tool_call>{"name":"second"}</tool_call>\n'
        '{"name":"third","arguments":{}}'
    )
    content = (prefix + "\n```text\n" + body + '\n```\n'
               '{"name":"last","arguments":{}}\nsuffix')
    expected = [
        {"name": "first", "arguments": {"payload": {"name": "inner", "arguments": {}}}},
        {"name": "second", "arguments": {}},
        {"name": "third", "arguments": {}},
        {"name": "last", "arguments": {}},
    ]
    assert rescue(content) == expected
    assert rescue_first(content) == expected[0]
    assert strip(content) == prefix.rstrip() + "\n\nsuffix"


def test_outer_json_call_owns_embedded_markup():
    call = {"name": "outer", "arguments": {"text": "<tool_call>{name:'inner'}</tool_call>"}}
    content = json.dumps(call) + '<invoke name="last"></invoke>'
    assert rescue(content) == [call, {"name": "last", "arguments": {}}]
    assert rescue_first(content) == call
    assert strip(content) == ""


@pytest.mark.parametrize(
    "malformed",
    ['<tool_call>{"name":"broken","arguments":',
     '```json\n{"name":"broken","arguments":'],
    ids=["unclosed-hermes", "unclosed-fence"],
)
def test_malformed_wrapper_does_not_hide_a_later_call(malformed):
    content = malformed + '\n<invoke name="actual"></invoke>'
    expected = {"name": "actual", "arguments": {}}
    assert rescue(content) == [expected]
    assert rescue_first(content) == expected
    assert strip(content) == malformed


def test_overlapping_invokes_keep_each_opening_call():
    content = ('<invoke name="first"><parameter name="value">1</parameter>'
               '<invoke name="second"></invoke></invoke>'
               '{"name":"third","arguments":{}}')
    assert rescue(content) == [
        {"name": "first", "arguments": {"value": "1"}},
        {"name": "second", "arguments": {}},
        {"name": "third", "arguments": {}},
    ]
    # The unmatched closing tag is outside every recovered span.
    assert strip(content) == "</invoke>"


@pytest.mark.parametrize(
    "hidden, wrapped",
    [
        ("<tool_call>", '<tool_call>{"name":"actual"}</tool_call>'),
        ("```text", '```text\n<tool_call>{"name":"actual"}</tool_call>\n```'),
    ],
    ids=["hermes", "fence"],
)
def test_json_string_cannot_consume_a_following_wrapper(hidden, wrapped):
    data = json.dumps({"name": "record", "note": hidden})
    content = data + "\n" + wrapped
    assert rescue(content) == [{"name": "actual", "arguments": {}}]
    assert strip(content) == data


@pytest.mark.parametrize(
    "wrapper, marker",
    [("<tool_call>{}</tool_call>", "</tool_call>"), ("```json\n{}\n```", "```")],
    ids=["hermes", "fence"],
)
def test_wrapper_closer_in_json_argument_is_data(wrapper, marker):
    call = {"name": "actual", "arguments": {"text": marker}}
    content = wrapper.format(json.dumps(call)) + '<invoke name="last"></invoke>'
    assert rescue(content) == [call, {"name": "last", "arguments": {}}]
    assert strip(content) == ""


def test_invoke_delimiters_inside_json_parameter_are_data():
    payload = {"text": '</parameter></invoke><invoke name="inner"></invoke>'}
    content = ('<invoke name="outer"><parameter name="payload">'
               + json.dumps(payload) + '</parameter></invoke>'
               '<tool_call>{"name":"last"}</tool_call>')
    assert rescue(content) == [
        {"name": "outer", "arguments": {"payload": payload}},
        {"name": "last", "arguments": {}},
    ]
    assert strip(content) == ""


def test_span_merge_precedence_ties_partial_overlap_and_adjacency():
    from toolcall_rescue.core import _merge_candidates

    def candidate(start, end, name):
        return ((start, end), name, [{"name": name, "arguments": {}}])

    candidates = [
        candidate(8, 10, "nested"),
        candidate(0, 4, "same-start-inner"),
        candidate(0, 12, "outer"),
        candidate(0, 12, "later-parser-tie"),
        candidate(11, 15, "partial-overlap"),
        candidate(12, 14, "adjacent"),
        candidate(14, 16, "last"),
    ]
    names, calls, spans = _merge_candidates(candidates)
    assert names == ["outer", "adjacent", "last"]
    assert calls == [{"name": name, "arguments": {}} for name in names]
    assert spans == [(0, 12), (12, 14), (14, 16)]
