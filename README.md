<div align="center">

<h1>toolcall-rescue</h1>

**Salvage tool calls that leaked into `message.content` — XML, fenced markdown, dirty JSON, Hermes tags, fullwidth unicode. Zero dependencies.**

<img src="https://img.shields.io/badge/python-3.8%2B-DC143C" alt="Python 3.8+"> <img src="https://img.shields.io/badge/dependencies-0-DC143C" alt="Zero dependencies"> <img src="https://img.shields.io/badge/tests-32%20offline-DC143C" alt="32 offline tests"> <img src="https://img.shields.io/badge/license-MIT-DC143C" alt="MIT license">

<img src="assets/demo.svg" alt="rescue() turning leaked markup back into tool calls" width="720">

</div>

```python
from toolcall_rescue import rescue

rescue('<tool_call>{"name": "get_weather", "arguments": {"city": "NYC"}}</tool_call>')
# [{'name': 'get_weather', 'arguments': {'city': 'NYC'}}]
```

## Why this exists

I run models that don't always play nice with the OpenAI tool-calling contract — local models behind llama.cpp, quantized fine-tunes, hosted models like DeepSeek. The failure mode is always the same: the model *did* make a tool call, but the structured `tool_calls` field comes back empty and the call is sitting in `message.content` as text. The SDK sees a plain string, the tool never fires, and the agent fails silently. That silent part is what bothered me enough to build this.

`toolcall-rescue` is a small salvage layer: it recognizes the common leaked shapes and canonicalizes each one into `{"name": str, "arguments": dict}`. No dependencies, no network, no model. It is deliberately a fallback, not a framework — check your `tool_calls` field first, and reach for `rescue` only when it comes back empty:

```python
calls = message.tool_calls or rescue(message.content or "")
```

## Before / after

Every row below is drawn from the test suite (a couple of rows trim the test's leading line of prose). Multi-line inputs are shown with `\n` escapes.

| What the model leaked into `content` | What `rescue()` returns |
|---|---|
| `<tool_call>{"name": "web_search", "arguments": {"query": "python"}}</tool_call>` | `[{"name": "web_search", "arguments": {"query": "python"}}]` |
| ```` Here:\n```json\n{"name": "search", "arguments": {"q": "cats"}}\n``` ```` | `[{"name": "search", "arguments": {"q": "cats"}}]` |
| `{'name': 'add', 'arguments': {'a': 1, 'b': 2,}}` — single quotes, trailing comma | `[{"name": "add", "arguments": {"a": 1, "b": 2}}]` |
| `{name: "roll", arguments: {sides: 20, count: 2}}` — unquoted keys | `[{"name": "roll", "arguments": {"sides": 20, "count": 2}}]` |
| `{\n  "name": "deploy",  // the tool\n  "arguments": {"env": "prod"} /* target */\n}` — comments | `[{"name": "deploy", "arguments": {"env": "prod"}}]` |
| `<invoke name="get_weather"><parameter name="city">Paris</parameter></invoke>` | `[{"name": "get_weather", "arguments": {"city": "Paris"}}]` |
| `＜｜｜DSML｜｜invoke name="delete_role"＞＜｜｜DSML｜｜parameter name="role_id"＞151084＜｜DSML｜parameter＞＜｜DSML｜invoke＞` — DeepSeek fullwidth delimiters (U+FF5C/FF1C/FF1E) | `[{"name": "delete_role", "arguments": {"role_id": "151084"}}]` |
| `{"tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "get_weather", "arguments": "{\"city\": \"NYC\"}"}}]}` — OpenAI shape with double-encoded arguments | `[{"name": "get_weather", "arguments": {"city": "NYC"}}]` |
| `the config is {"name": "Bob", "age": 3}` — data, **not** a call | `[]` |

The last row is the point as much as the others: the bare-JSON scan requires a call-ish shape (a `name` plus an arguments key, or a `function`/`tool_calls` wrapper), so ordinary data is never mistaken for a call.

## How it works

```mermaid
%%{init: {"theme": "neutral"}}%%
flowchart TD
    A["message.content"] --> N["normalize fullwidth unicode to ASCII<br/>(1:1 mapping — character indices preserved)"]
    N --> P["try dialect parsers in ranked order<br/>fenced block → XML/DSML invoke → Hermes tool_call → bare JSON scan"]
    P -->|"first non-empty result wins"| C["canonicalize every recognized shape<br/>into a name + arguments dict"]
    P -->|"nothing call-shaped"| E["return an empty list<br/>(never a guessed call)"]
    C --> R["rescue() — list of calls"]
    C --> S["strip() — the prose, with the exact<br/>markup spans removed"]
```

1. **Normalize** fullwidth `｜＜＞` to ASCII `|<>`. The mapping is 1:1, so string indices are preserved — which is what lets `strip` later remove the exact markup span.
2. **Try each dialect parser in ranked order** and return the first non-empty result. Delimiter-scoped dialects run before the bare-JSON scan so `strip` removes the whole wrapper, not just the JSON inside it. The JSON scan walks the text for balanced `{...}`/`[...]` regions and parses each with a small built-in tolerant reader (`_json5.py`) that accepts single quotes, trailing commas, `//` and `/* */` comments, unquoted keys, and Python-style `True`/`False`/`None`.
3. **Canonicalize** every recognized shape — OpenAI `tool_calls`, a bare `function` object, or a plain `{name, arguments}` — into `{"name": str, "arguments": dict}`. OpenAI's double-encoded `arguments` (a JSON string inside the JSON) is decoded back to a dict, and `parameters`/`args`/`input` are accepted as argument-key aliases.

The package is four source files: `core.py` (the parsers and dispatch), `_json5.py` (the tolerant JSON reader), `cli.py`, and `__init__.py`.

## Install

```bash
git clone https://github.com/insomniac-asif/toolcall-rescue
cd toolcall-rescue
pip install .            # or: pip install -e ".[dev]" to run the tests
```

Python 3.8+. No third-party runtime dependencies; the optional `[dev]` extra pulls in `pytest`.

## Quickstart

The public surface is four functions, imported from the package root:

```python
from toolcall_rescue import rescue, rescue_first, strip, normalize_fullwidth

content = "let me check that\n" \
          '<tool_call>{"name": "web_search", "arguments": {"query": "python"}}</tool_call>'

rescue(content)   # -> [{'name': 'web_search', 'arguments': {'query': 'python'}}]
strip(content)    # -> 'let me check that'
```

- `rescue(content)` → list of `{name, arguments}` calls (`[]` when there is none — it drops in cleanly as a fallback).
- `rescue_first(content)` → the first call, or `None`.
- `strip(content)` → the same text with the recovered tool-call markup removed.
- `normalize_fullwidth(text)` → the fullwidth→ASCII pass, exposed for reuse.

There is also a CLI entry point (`toolcall-rescue`) that reads from a file or stdin:

```bash
echo '<tool_call>{"name":"ping","arguments":{}}</tool_call>' | toolcall-rescue
# prints the recovered calls as indented JSON

toolcall-rescue --strip message.txt   # print the content with the markup removed
```

The CLI takes an optional file argument (defaults to stdin), a `--strip` flag, and `--indent` (default 2) for JSON output. A runnable walkthrough of every dialect lives in [`examples/demo.py`](examples/demo.py):

```bash
python examples/demo.py
```

## Status / limitations

Early (v0.1.0) but focused and tested: a fully offline pytest suite (`tests/test_rescue.py` — 30 test functions, 32 cases once parametrization expands) covers each dialect plus multi-call, no-call, and malformed-but-recoverable inputs, and runs with no network, model, or GPU (`python -m pytest -q`). Honest boundaries:

- **Inference servers increasingly parse these upstream.** vLLM, llama.cpp, Ollama and others ship tool-call parsers that will often populate `tool_calls` for you. This library is for the cases they miss — older/edge builds, unusual fine-tunes, or providers that leak markup into `content`.
- **XML/DSML parameter values are returned as strings** (the markup carries no type info), except a value that is itself a JSON object/array, which is parsed. `<parameter name="n">3</parameter>` yields `"3"`, not `3` — you can see this in the DSML row of the table above, and I'd rather hand you a string than guess a type.
- **Heuristic, not a grammar.** It targets the common real-world shapes above; deeply nested or exotic markup, or a call split across non-adjacent fragments, may not be recovered.
- **First dialect wins.** If one message genuinely mixes dialects, only the highest-ranked matching dialect's calls are returned.
- **No streaming.** `rescue` operates on a complete string, not partial chunks, and it does not reconstruct truncated or structurally broken JSON beyond the documented leniencies.

New mangled shapes are the main extension point — see [CONTRIBUTING.md](CONTRIBUTING.md); a raw model output that fails to parse makes the best issue report.

MIT licensed.

---

Part of [Absent Born Labs](https://absentbornlabs.org) · more at [github.com/insomniac-asif](https://github.com/insomniac-asif)
