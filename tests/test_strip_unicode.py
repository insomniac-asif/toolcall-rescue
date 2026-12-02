"""Regression checks for preserving prose around XML/DSML calls."""

import pytest

from toolcall_rescue import strip


@pytest.mark.parametrize(
    "markup",
    [
        pytest.param(
            '<tool_calls><invoke name="ping">'
            '<parameter name="value">sample</parameter>'
            '</invoke></tool_calls>',
            id="xml",
        ),
        pytest.param(
            '＜｜｜DSML｜｜tool_calls＞＜｜｜DSML｜｜invoke name="ping"＞'
            '＜｜｜DSML｜｜parameter name="value"＞sample＜｜DSML｜parameter＞'
            '＜｜DSML｜invoke＞＜｜DSML｜tool_calls＞',
            id="fullwidth-dsml",
        ),
    ],
)
def test_strip_preserves_fullwidth_prose_around_invoke(markup):
    before = "Before 🧭: ＜literal｜value＞"
    after = "After: ｜keep＜these＞ e\u0301"
    content = before + "\n" + markup + "\n" + after

    assert strip(content) == before + "\n\n" + after


def test_strip_preserves_fullwidth_prose_between_multiple_invokes():
    content = (
        '＜first｜literal＞<invoke name="first"></invoke>'
        '＜middle｜literal＞＜｜DSML｜invoke name="second"＞'
        '＜｜DSML｜invoke＞＜last｜literal＞'
    )

    assert strip(content) == "＜first｜literal＞＜middle｜literal＞＜last｜literal＞"


def test_strip_removes_wrappers_and_markers_and_tidies_whitespace():
    content = (
        "  before \t\n"
        "＜｜DSML｜begin＞\n<tool_calls>\n"
        '＜｜DSML｜invoke name="ping"＞＜｜DSML｜invoke＞\n'
        "</tool_calls>\n＜｜DSML｜end＞\n"
        "\n\nafter  "
    )

    assert strip(content) == "before\n\nafter"


@pytest.mark.parametrize(
    "content",
    [
        " \t＜literal｜value＞ 🧭 e\u0301\n\n\n  ",
        " \n＜｜DSML｜tool_calls＞＜｜DSML｜begin＞＜literal｜value＞"
        "＜｜DSML｜tool_calls＞\n\t ",
    ],
    ids=["prose", "wrappers-without-call"],
)
def test_strip_without_call_preserves_exact_content(content):
    assert strip(content) == content
