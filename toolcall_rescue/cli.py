"""Command-line interface for toolcall-rescue.

Read from a file or stdin, write UTF-8 rescued calls as JSON (default) or the
stripped content (``--strip``).

    echo '<tool_call>{"name":"ping","arguments":{}}</tool_call>' | toolcall-rescue
    toolcall-rescue message.txt
    toolcall-rescue --strip message.txt
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Optional, Sequence

from .core import rescue, strip


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="toolcall-rescue",
        description="Salvage tool/function calls that leaked into LLM message content.",
    )
    parser.add_argument(
        "file",
        nargs="?",
        help="File to read (defaults to stdin).",
    )
    parser.add_argument(
        "--strip",
        action="store_true",
        help="Print the content with tool-call markup removed instead of the calls.",
    )
    parser.add_argument(
        "--indent",
        type=int,
        default=2,
        help="JSON indent for rescued calls (0-16; default: 2).",
    )
    args = parser.parse_args(argv)
    if not 0 <= args.indent <= 16:
        parser.error("argument --indent: must be between 0 and 16")

    try:
        if args.file:
            with open(args.file, "r", encoding="utf-8") as fh:
                content = fh.read()
        else:
            if sys.stdin is None:
                raise OSError
            content = sys.stdin.read()
    except (OSError, UnicodeError, ValueError):
        parser.exit(1, f"{parser.prog}: error: unable to read input\n")

    try:
        if args.strip:
            output = strip(content)
            if not content.endswith("\n"):
                output += "\n"
        else:
            calls = rescue(content)
            try:
                output = json.dumps(calls, indent=args.indent, ensure_ascii=False, allow_nan=False)
                # Join surrogate pairs left by the tolerant parser; reject lone surrogates.
                output = output.encode("utf-16-le", "surrogatepass").decode("utf-16-le")
            except ValueError:
                parser.exit(1, f"{parser.prog}: error: unable to serialize rescued calls as JSON\n")
            output += "\n"
    except RecursionError:
        parser.exit(1, f"{parser.prog}: error: input nesting is too deep\n")

    try:
        # Bypass locale encoding/error handlers, which can corrupt JSON escapes.
        sink = getattr(sys.stdout, "buffer", None)
        if sink is None or not sink.writable():
            raise OSError
        sink.write(output.encode("utf-8"))
        sink.flush()
    except (OSError, UnicodeError, ValueError):
        # Do not retry a failed buffered write during interpreter shutdown.
        sys.stdout = None
        parser.exit(1, f"{parser.prog}: error: unable to write output\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
