"""Focused coverage for quote delimiters in XML invoke attributes."""

from toolcall_rescue import rescue, strip


def test_single_quoted_attributes_match_double_quoted_equivalent():
    single_quoted = (
        "before\n"
        "<tool_calls>"
        "<invoke name='lookup'>"
        "<parameter name='query'>fictional term</parameter>"
        "</invoke>"
        "</tool_calls>\n"
        "after"
    )
    double_quoted = single_quoted.replace("'", '"')
    expected = [
        {"name": "lookup", "arguments": {"query": "fictional term"}}
    ]

    assert rescue(single_quoted) == rescue(double_quoted) == expected
    assert strip(single_quoted) == "before\n\nafter"


def test_mismatched_invoke_attribute_quotes_do_not_produce_a_call():
    content = (
        "<invoke name='lookup\">"
        "<parameter name='query'>fictional term</parameter>"
        "</invoke>"
    )

    assert rescue(content) == []
    assert strip(content) == content


def test_unrelated_xml_does_not_produce_a_call():
    content = (
        "<request name='lookup'>"
        "<parameter name='query'>fictional term</parameter>"
        "</request>"
    )

    assert rescue(content) == []
    assert strip(content) == content
