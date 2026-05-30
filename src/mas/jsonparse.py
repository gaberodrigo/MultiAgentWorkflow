"""Tolerant extraction of a JSON object from messy LLM text."""
from __future__ import annotations

import json
import re
from typing import Any


class JSONExtractError(ValueError):
    pass


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def _find_balanced_object(text: str) -> str | None:
    """Return the first {...} span with balanced braces, ignoring braces in strings."""
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def _light_repair(blob: str) -> str:
    # Remove trailing commas before } or ]
    blob = re.sub(r",\s*([}\]])", r"\1", blob)
    return blob


def _escape_ctrl_in_strings(blob: str) -> str:
    """Escape raw newlines/tabs that appear INSIDE JSON string values.

    Small models routinely return code in a string field with literal newlines, which is
    invalid JSON. This rewrites them to \\n / \\r / \\t so the value parses.
    """
    out: list[str] = []
    in_str = False
    escape = False
    for ch in blob:
        if in_str:
            if escape:
                out.append(ch)
                escape = False
                continue
            if ch == "\\":
                out.append(ch)
                escape = True
                continue
            if ch == '"':
                in_str = False
                out.append(ch)
                continue
            if ch == "\n":
                out.append("\\n")
                continue
            if ch == "\r":
                out.append("\\r")
                continue
            if ch == "\t":
                out.append("\\t")
                continue
            out.append(ch)
        else:
            if ch == '"':
                in_str = True
            out.append(ch)
    return "".join(out)


def _salvage_truncated(text: str) -> str | None:
    """Close a JSON object that was cut off mid-output (small-model token limit).

    Walk from the first '{', tracking string state and a stack of open {}/[]; at end of
    input, close any open string and unclosed containers in reverse order.
    """
    start = text.find("{")
    if start == -1:
        return None
    stack: list[str] = []
    in_str = False
    escape = False
    for ch in text[start:]:
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]" and stack:
            stack.pop()

    frag = text[start:].rstrip()
    if in_str:
        frag += '"'
    else:
        # Avoid trailing ',' or dangling 'key:' which would break parsing.
        if frag.endswith(","):
            frag = frag[:-1]
        elif frag.endswith(":"):
            frag += " null"
    for opener in reversed(stack):
        frag += "}" if opener == "{" else "]"
    return frag


_FILE_HINT = re.compile(
    r'(?im)^[ \t]*(?:#|//|<!--)?[ \t]*file(?:name)?[ \t]*[:=][ \t]*[`"\']?([\w./-]+\.[A-Za-z0-9]+)'
)


def parse_code_deliverable(raw: str) -> tuple[str, str]:
    """Parse a code worker's free-text output into (code, filename).

    Convention: an optional leading `# file: <name>` line and/or a fenced code block.
    Robust to small models that can't reliably emit code inside JSON.
    """
    text = raw.strip()
    fence = re.search(r"```[A-Za-z0-9_+-]*\s*\n(.*?)```", text, re.DOTALL)
    code = fence.group(1).strip() if fence else text

    filename = None
    for hay in (code[:200], text[:200]):
        m = _FILE_HINT.search(hay)
        if m:
            filename = m.group(1)
            break

    lines = code.splitlines()
    if lines and re.match(r"(?i)^[ \t]*(?:#|//|<!--)?[ \t]*file(?:name)?[ \t]*[:=]", lines[0]):
        code = "\n".join(lines[1:]).strip()

    if not filename:
        if re.search(r"\b(def |import |class )", code):
            filename = "deliverable.py"
        elif "<html" in code.lower():
            filename = "index.html"
        else:
            filename = "deliverable.txt"
    return code, filename


def extract_json(text: str) -> dict[str, Any]:
    """Best-effort: direct parse → fenced block → first balanced object → repaired."""
    if not text or not text.strip():
        raise JSONExtractError("empty model output")

    candidates: list[str] = [text.strip()]

    fenced = _FENCE.findall(text)
    candidates.extend(c.strip() for c in fenced)

    balanced = _find_balanced_object(text)
    if balanced:
        candidates.append(balanced)

    salvaged = _salvage_truncated(text)
    if salvaged:
        candidates.append(salvaged)

    for cand in candidates:
        variants = [
            cand,
            _light_repair(cand),
            _escape_ctrl_in_strings(cand),
            _light_repair(_escape_ctrl_in_strings(cand)),
        ]
        for attempt in variants:
            try:
                obj = json.loads(attempt)
                if isinstance(obj, dict):
                    return obj
            except (json.JSONDecodeError, TypeError):
                continue

    raise JSONExtractError(f"no parseable JSON object in output (first 200 chars): {text[:200]!r}")
