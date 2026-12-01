"""Offline subprocess tests for the CLI's output and error contract."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
ENTRY_POINT = shutil.which("toolcall-rescue")
COMMANDS = [pytest.param([sys.executable, "-B", "-m", "toolcall_rescue.cli"], id="module")]
if ENTRY_POINT:
    COMMANDS.append(pytest.param([ENTRY_POINT], id="entry-point"))


@pytest.fixture(params=COMMANDS)
def run_cli(request, monkeypatch, tmp_path):
    # Both launchers must import this checkout, even from outside the source tree.
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")

    def run(*args, content="", io_encoding="utf-8:strict", stdout=subprocess.PIPE,
            closed_fd=None):
        monkeypatch.setenv("PYTHONIOENCODING", io_encoding)
        command = request.param + [str(arg) for arg in args]
        if closed_fd is not None:
            # Start the actual launcher with the descriptor already unavailable.
            # spawnv preserves the child's exit code on Windows as well as POSIX.
            bootstrap = (
                "import os, subprocess, sys\n"
                "command = sys.argv[2:]\n"
                "os.close(int(sys.argv[1]))\n"
                "if os.name == 'nt':\n"
                "    command = [subprocess.list2cmdline([arg]) for arg in command]\n"
                "raise SystemExit(os.spawnv(os.P_WAIT, sys.argv[2], command))\n"
            )
            command = [sys.executable, "-B", "-c", bootstrap, str(closed_fd)] + command
        return subprocess.run(
            command,
            input=content,
            stdout=stdout,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=tmp_path,
            timeout=10,
        )

    return run


def test_stdin_single_call(run_cli):
    result = run_cli(
        content='<tool_call>{"name":"ping","arguments":{}}</tool_call>'
    )
    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout) == [{"name": "ping", "arguments": {}}]


@pytest.mark.parametrize(
    "content",
    [
        '<tool_call>{"name":"first","arguments":{"n":1}}</tool_call>\n'
        '<tool_call>{"name":"second","arguments":{"n":2}}</tool_call>',
        '[{"name":"first","arguments":{"n":1}},'
        '{"name":"second","arguments":{"n":2}}]',
    ],
    ids=["hermes", "json-array"],
)
def test_stdin_multiple_calls_preserve_order(run_cli, content):
    result = run_cli(content=content)
    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout) == [
        {"name": "first", "arguments": {"n": 1}},
        {"name": "second", "arguments": {"n": 2}},
    ]


def test_utf8_file_takes_precedence_over_stdin(run_cli, tmp_path):
    source = tmp_path / "message with spaces.txt"
    source.write_text(
        '{"name":"weather","arguments":{"city":"Montr\u00e9al"}}',
        encoding="utf-8",
    )
    result = run_cli(source, content='{"name":"ignored","arguments":{}}')
    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout) == [
        {"name": "weather", "arguments": {"city": "Montr\u00e9al"}}
    ]
    assert "Montr\u00e9al" in result.stdout


@pytest.mark.parametrize(
    "value",
    [r"\ud83d\ude00", "\U0001f600"],
    ids=["escaped-surrogate-pair", "literal-non-bmp"],
)
def test_non_bmp_unicode_produces_json(run_cli, value):
    result = run_cli(content='{"name":"emoji","arguments":{"value":"' + value + '"}}')
    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout) == [
        {"name": "emoji", "arguments": {"value": "\U0001f600"}}
    ]


@pytest.mark.parametrize(
    "io_encoding",
    ["ascii:strict", "ascii:backslashreplace", "cp1252:strict", "cp1252:backslashreplace"],
)
def test_unicode_json_with_narrow_stdout_encoding(run_cli, tmp_path, io_encoding):
    call = {"name": "unicode", "arguments": {"value": "Montr\u00e9al \u0100 \U0001f600"}}
    source = tmp_path / "unicode.txt"
    source.write_text(json.dumps(call, ensure_ascii=False), encoding="utf-8")
    result = run_cli(source, io_encoding=io_encoding)
    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout) == [call]


def test_nested_arguments_produce_json(run_cli):
    value = "nested"
    for _ in range(10):
        value = [value]
    call = {"name": "nested", "arguments": {"value": value}}
    result = run_cli(content=json.dumps(call))
    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout) == [call]


@pytest.mark.parametrize("args", [[], ["--strip"]], ids=["json", "strip"])
def test_deeply_nested_input_has_sanitized_error(run_cli, args):
    content = "[" * 2000 + '{"name":"private-input-marker","arguments":{}}' + "]" * 2000
    result = run_cli(*args, content=content)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == "toolcall-rescue: error: input nesting is too deep\n"


@pytest.mark.parametrize("args", [[], ["--strip"]], ids=["json", "strip"])
def test_broken_output_pipe_has_sanitized_error(run_cli, args):
    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "wb") as pipe:
        result = run_cli(
            *args,
            content='private-input-marker <tool_call>{"name":"ping","arguments":{}}</tool_call>',
            stdout=pipe,
        )
    assert result.returncode == 1
    assert result.stdout is None
    assert result.stderr == "toolcall-rescue: error: unable to write output\n"


@pytest.mark.parametrize("args", [[], ["--strip"]], ids=["json", "strip"])
@pytest.mark.parametrize(
    "fd, error",
    [(0, "unable to read input"), (1, "unable to write output")],
    ids=["stdin", "stdout"],
)
def test_absent_standard_stream_has_sanitized_error(run_cli, args, fd, error):
    result = run_cli(
        *args,
        content='private-input-marker <tool_call>{"name":"ping","arguments":{}}</tool_call>',
        closed_fd=fd,
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == "toolcall-rescue: error: " + error + "\n"


@pytest.mark.parametrize("args", [[], ["--strip"]], ids=["json", "strip"])
@pytest.mark.parametrize(
    "stream, error",
    [("stdin", "unable to read input"), ("stdout", "unable to write output")],
)
def test_closed_standard_stream_has_sanitized_error(
    run_cli, monkeypatch, tmp_path, args, stream, error
):
    # Close the Python stream after interpreter startup in either real launcher.
    startup = tmp_path / "sitecustomize.py"
    startup.write_text("import sys\nsys." + stream + ".close()\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(tmp_path), str(ROOT)]))
    result = run_cli(
        *args,
        content='private-input-marker <tool_call>{"name":"ping","arguments":{}}</tool_call>',
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == "toolcall-rescue: error: " + error + "\n"


@pytest.mark.parametrize(
    "value",
    [r"\ud83d", r"\ude00", r"\ude00\ud83d", r"\ud83dx\ude00"],
    ids=["lone-high", "lone-low", "reversed-pair", "separated-pair"],
)
def test_unpaired_surrogate_has_sanitized_error(run_cli, value):
    result = run_cli(
        content='{"name":"private-input-marker","arguments":{"value":"' + value + '"}}'
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == "toolcall-rescue: error: unable to serialize rescued calls as JSON\n"


@pytest.mark.parametrize("value", ["1e999", "-1e999", "[1e999]", '{"nested":-1e999}'])
def test_non_finite_number_is_not_emitted_as_json(run_cli, value):
    result = run_cli(
        content='[{"name":"ping","arguments":{}},'
        '{"name":"private-input-marker","arguments":{"value":' + value + '}}]'
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == "toolcall-rescue: error: unable to serialize rescued calls as JSON\n"


@pytest.mark.parametrize("value", ["1e308", "-1e308", "1e-999"])
def test_finite_number_produces_strict_json(run_cli, value):
    def reject_constant(constant):
        pytest.fail("non-standard JSON constant: " + constant)

    content = '{"name":"measure","arguments":{"value":' + value + '}}'
    result = run_cli(content=content)
    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout, parse_constant=reject_constant) == [json.loads(content)]


@pytest.mark.parametrize(
    "content",
    ["", " \t\n", "ordinary prose", '{"name":"Bob","age":3}'],
    ids=["empty", "whitespace", "prose", "non-call-json"],
)
def test_no_call_produces_empty_json_array(run_cli, content):
    result = run_cli(content=content)
    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == "[]\n"


@pytest.mark.parametrize(
    "content",
    [
        "<tool_call>private-input-marker</tool_call>",
        '<tool_call>{"name":"ping","arguments":',
        '{"name":"ping","arguments": }',
        '```json\n{"name":"ping","arguments":\n```',
    ],
    ids=["invalid-hermes", "truncated", "missing-value", "invalid-fenced-json"],
)
def test_unrecoverable_content_is_not_an_execution_error(run_cli, content):
    result = run_cli(content=content)
    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == "[]\n"


def test_recoverable_dirty_json(run_cli):
    result = run_cli(content="{name: 'add', arguments: {a: 1, b: 2,}}")
    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout) == [
        {"name": "add", "arguments": {"a": 1, "b": 2}}
    ]


def test_indent_option(run_cli):
    result = run_cli("--indent", "0", content='{"name":"ping","arguments":{}}')
    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == '[\n{\n"name": "ping",\n"arguments": {}\n}\n]\n'


def test_maximum_indent_option(run_cli):
    result = run_cli("--indent", "16", content='{"name":"ping","arguments":{}}')
    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout) == [{"name": "ping", "arguments": {}}]
    assert result.stdout.splitlines() == [
        "[",
        " " * 16 + "{",
        " " * 32 + '"name": "ping",',
        " " * 32 + '"arguments": {}',
        " " * 16 + "}",
        "]",
    ]


@pytest.mark.parametrize("indent", ["-1", "17", "9223372036854775808"])
@pytest.mark.parametrize("args", [[], ["--strip"]], ids=["json", "strip"])
def test_out_of_range_indent_has_sanitized_error(run_cli, indent, args):
    result = run_cli(
        *args, "--indent", indent,
        content='{"name":"private-input-marker","arguments":{}}',
    )
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.startswith("usage: toolcall-rescue ")
    assert "toolcall-rescue: error: argument --indent: must be between 0 and 16\n" in result.stderr
    assert "Traceback" not in result.stderr
    assert "private-input-marker" not in result.stderr


@pytest.mark.parametrize(
    "content, expected",
    [
        ('before <tool_call>{"name":"ping","arguments":{}}</tool_call>', "before\n"),
        ("<tool_call>broken</tool_call>", "<tool_call>broken</tool_call>\n"),
    ],
    ids=["rescued", "malformed-preserved"],
)
def test_strip_stdin(run_cli, content, expected):
    result = run_cli("--strip", content=content)
    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == expected


@pytest.mark.parametrize(
    "args, error",
    [
        (["--indent", "invalid"], "argument --indent: invalid int value"),
        (["--unknown-option"], "unrecognized arguments: --unknown-option"),
    ],
    ids=["invalid-indent", "unknown-option"],
)
def test_invalid_arguments(run_cli, args, error):
    result = run_cli(*args, content="private-input-marker")
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.startswith("usage: toolcall-rescue ")
    assert "toolcall-rescue: error: " + error in result.stderr
    assert "Traceback" not in result.stderr
    assert "private-input-marker" not in result.stderr


@pytest.mark.parametrize("kind", ["missing", "directory", "invalid-utf8"])
def test_unreadable_file_has_sanitized_error(run_cli, tmp_path, kind):
    source = tmp_path / "private-input-marker.txt"
    if kind == "directory":
        source.mkdir()
    elif kind == "invalid-utf8":
        source.write_bytes(b"private-input-marker\xff")
    result = run_cli(source)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == "toolcall-rescue: error: unable to read input\n"
