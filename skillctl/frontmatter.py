"""Zero-dependency YAML frontmatter parser and serializer for Markdown files."""

from __future__ import annotations

import re
import textwrap
from typing import Any


class FrontmatterError(ValueError):
    """Raised when YAML frontmatter is missing or invalid."""


_KEY_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*:(?:\s+(.*)|(\s*))$")
_INT_RE = re.compile(r"^-?[0-9]+$")
_FLOAT_RE = re.compile(r"^-?(?:[0-9]+\.[0-9]*|\.[0-9]+)$")
_BLOCK_SCALAR_RE = re.compile(r"^([>|])([+-]?)$")

# Characters or prefixes that require quoting in plain YAML scalars
_NEEDS_QUOTE_START = (
    "-",
    "?",
    ":",
    ",",
    "[",
    "]",
    "{",
    "}",
    "#",
    "&",
    "*",
    "!",
    "|",
    ">",
    "'",
    '"',
    "%",
    "@",
    "`",
)
# YAML 1.1 + 1.2 boolean/null keywords that should be quoted when emitted as strings
_YAML_KEYWORDS = frozenset({"true", "false", "null", "~", "yes", "no", "on", "off", "y", "n"})

_DOUBLE_QUOTE_ESCAPES = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "0": "\0",
}


def _strip_inline_comment(value: str) -> str:
    """Strip an unquoted `# ...` comment from a YAML scalar value."""
    in_single = False
    in_double = False
    escaped = False
    idx = 0
    while idx < len(value):
        ch = value[idx]
        if escaped:
            escaped = False
            idx += 1
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            idx += 1
            continue
        if in_single:
            if ch == "'":
                if idx + 1 < len(value) and value[idx + 1] == "'":
                    idx += 2
                    continue
                in_single = False
            idx += 1
            continue
        if ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch == "#" and (idx == 0 or value[idx - 1].isspace()):
            return value[:idx].rstrip()
        idx += 1
    return value.rstrip()


def _parse_double_quoted(val: str, line_no: int) -> str:
    """Single-pass parser for double-quoted YAML strings with trailing-garbage validation."""
    out: list[str] = []
    idx = 1
    n = len(val)
    while idx < n:
        ch = val[idx]
        if ch == "\\":
            idx += 1
            if idx >= n:
                raise FrontmatterError(f"Line {line_no}: unterminated escape in double-quoted string")
            esc = val[idx]
            out.append(_DOUBLE_QUOTE_ESCAPES.get(esc, "\\" + esc))
            idx += 1
            continue
        if ch == '"':
            rest = val[idx + 1 :].strip()
            if rest and not rest.startswith("#"):
                raise FrontmatterError(
                    f"Line {line_no}: unexpected trailing content after double-quoted string: {rest!r}"
                )
            return "".join(out)
        out.append(ch)
        idx += 1
    raise FrontmatterError(f"Line {line_no}: unterminated double-quoted string")


def _parse_single_quoted(val: str, line_no: int) -> str:
    """Single-pass parser for single-quoted YAML strings (`''` escapes `'`)."""
    out: list[str] = []
    idx = 1
    n = len(val)
    while idx < n:
        ch = val[idx]
        if ch == "'":
            if idx + 1 < n and val[idx + 1] == "'":
                out.append("'")
                idx += 2
                continue
            rest = val[idx + 1 :].strip()
            if rest and not rest.startswith("#"):
                raise FrontmatterError(
                    f"Line {line_no}: unexpected trailing content after single-quoted string: {rest!r}"
                )
            return "".join(out)
        out.append(ch)
        idx += 1
    raise FrontmatterError(f"Line {line_no}: unterminated single-quoted string")


def _parse_inline_list(raw: str, line_no: int) -> list[Any]:
    inner = raw[1:-1].strip()
    if not inner:
        return []
    items: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    idx = 0
    while idx < len(inner):
        ch = inner[idx]
        if escaped:
            buf.append(ch)
            escaped = False
            idx += 1
            continue
        if in_double:
            buf.append(ch)
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            idx += 1
            continue
        if in_single:
            buf.append(ch)
            if ch == "'":
                if idx + 1 < len(inner) and inner[idx + 1] == "'":
                    buf.append("'")
                    idx += 2
                    continue
                in_single = False
            idx += 1
            continue
        if ch == '"':
            in_double = True
            buf.append(ch)
        elif ch == "'":
            in_single = True
            buf.append(ch)
        elif ch == ",":
            items.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        idx += 1
    if in_single or in_double:
        raise FrontmatterError(f"Line {line_no}: unterminated quote in inline list")
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return [_parse_scalar(item, line_no) for item in items]


def _parse_scalar(raw: str, line_no: int) -> Any:
    val = _strip_inline_comment(raw.strip())
    if not val:
        return ""
    if val == "{}":
        return {}
    if val.startswith("["):
        if not val.endswith("]"):
            raise FrontmatterError(f"Line {line_no}: unclosed inline list")
        return _parse_inline_list(val, line_no)
    if val.startswith('"'):
        return _parse_double_quoted(val, line_no)
    if val.startswith("'"):
        return _parse_single_quoted(val, line_no)
    lower = val.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    if lower in ("null", "~"):
        return None
    if _INT_RE.match(val):
        return int(val)
    if _FLOAT_RE.match(val):
        return float(val)
    return val


def _consume_block_scalar(
    lines: list[str],
    start_idx: int,
    parent_indent: int,
    style: str,
    chomp: str,
) -> tuple[str, int]:
    """Parse a YAML folded (`>`) or literal (`|`) block scalar."""
    raw_block: list[str] = []
    block_indent: int | None = None
    idx = start_idx

    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()
        if not stripped:
            raw_block.append("")
            idx += 1
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent <= parent_indent:
            break
        if block_indent is None:
            block_indent = indent
        if indent < block_indent:
            break
        raw_block.append(line[block_indent:])
        idx += 1

    trailing_blanks = 0
    while raw_block and raw_block[-1] == "":
        raw_block.pop()
        trailing_blanks += 1

    if style == "|":
        text = "\n".join(raw_block)
    else:
        parts: list[str] = []
        i = 0
        while i < len(raw_block):
            cur = raw_block[i]
            if cur == "":
                parts.append("\n")
                i += 1
                continue
            if parts:
                prev_was_newline = parts[-1].endswith("\n")
                prev_more_indented = i > 0 and raw_block[i - 1].startswith(" ")
                cur_more_indented = cur.startswith(" ")
                if prev_was_newline:
                    pass
                elif prev_more_indented or cur_more_indented:
                    parts.append("\n")
                else:
                    parts.append(" ")
            parts.append(cur)
            i += 1
        text = "".join(parts)

    if chomp == "-":
        pass
    elif chomp == "+":
        text += "\n" * (1 + trailing_blanks) if raw_block else "\n" * trailing_blanks
    else:
        if raw_block:
            text += "\n"

    return text, idx


def _parse_block(
    lines: list[str],
    start_idx: int,
    min_indent: int,
    line_offset: int,
) -> tuple[Any, int]:
    idx = start_idx
    while idx < len(lines):
        stripped = lines[idx].strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        break

    if idx >= len(lines):
        return {}, idx

    first_line = lines[idx]
    block_indent = len(first_line) - len(first_line.lstrip(" "))
    if block_indent < min_indent:
        return {}, idx

    if first_line[block_indent:].startswith("- ") or first_line[block_indent:] == "-":
        return _parse_sequence(lines, idx, block_indent, line_offset)
    return _parse_mapping(lines, idx, block_indent, line_offset)


def _parse_sequence(
    lines: list[str],
    start_idx: int,
    seq_indent: int,
    line_offset: int,
) -> tuple[list[Any], int]:
    items: list[Any] = []
    idx = start_idx
    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent < seq_indent:
            break
        if indent > seq_indent:
            raise FrontmatterError(f"Line {line_offset + idx}: unexpected indentation in list")
        rest = line[indent:]
        if not (rest.startswith("- ") or rest == "-"):
            break
        item_raw = rest[1:].strip()
        line_no = line_offset + idx
        if not item_raw:
            nested, idx = _parse_block(lines, idx + 1, seq_indent + 1, line_offset)
            items.append(nested)
            continue

        # Support inline mapping items inside sequences: `- key: val\n  key2: val2`
        if not item_raw.startswith(('"', "'", "[", "{")) and _KEY_RE.match(item_raw):
            synthetic_indent = seq_indent + 2
            synthetic_lines = list(lines)
            synthetic_lines[idx] = (" " * synthetic_indent) + item_raw
            nested_map, next_idx = _parse_mapping(synthetic_lines, idx, synthetic_indent, line_offset)
            items.append(nested_map)
            idx = next_idx
            continue

        items.append(_parse_scalar(item_raw, line_no))
        idx += 1
    return items, idx


def _parse_mapping(
    lines: list[str],
    start_idx: int,
    map_indent: int,
    line_offset: int,
) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    idx = start_idx
    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent < map_indent:
            break
        if indent > map_indent:
            raise FrontmatterError(
                f"Line {line_offset + idx}: unexpected indentation ({indent} > {map_indent})"
            )
        content = line[indent:]
        match = _KEY_RE.match(content)
        if not match:
            raise FrontmatterError(f"Line {line_offset + idx}: expected 'key: value', got {content!r}")
        key = match.group(1)
        raw_val = (match.group(2) if match.group(2) is not None else "").strip()
        line_no = line_offset + idx

        if key in result:
            raise FrontmatterError(f"Line {line_no}: duplicate key {key!r}")

        block_match = _BLOCK_SCALAR_RE.match(_strip_inline_comment(raw_val))
        if block_match:
            style, chomp = block_match.group(1), block_match.group(2)
            value, idx = _consume_block_scalar(lines, idx + 1, map_indent, style, chomp)
            result[key] = value
            continue

        if raw_val == "" or raw_val.startswith("#"):
            lookahead = idx + 1
            while lookahead < len(lines):
                la_stripped = lines[lookahead].strip()
                if not la_stripped or la_stripped.startswith("#"):
                    lookahead += 1
                    continue
                break
            if lookahead < len(lines):
                child_indent = len(lines[lookahead]) - len(lines[lookahead].lstrip(" "))
                if child_indent > map_indent:
                    nested, idx = _parse_block(lines, lookahead, map_indent + 1, line_offset)
                    result[key] = nested
                    continue
            result[key] = None
            idx += 1
            continue

        result[key] = _parse_scalar(raw_val, line_no)
        idx += 1

    return result, idx


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Split and parse YAML frontmatter and Markdown body from a document."""
    cleaned = text.lstrip("\ufeff")
    normalized = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")

    if not lines or lines[0].rstrip() != "---":
        raise FrontmatterError("Document must start with a YAML frontmatter block delimited by '---'")

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        # Closing delimiter must start at column 0 so indented `---` in block scalars never terminate it
        if lines[idx].rstrip() in ("---", "..."):
            end_idx = idx
            break

    if end_idx is None:
        raise FrontmatterError("Unterminated YAML frontmatter block (missing closing '---')")

    fm_lines = lines[1:end_idx]
    body_lines = lines[end_idx + 1 :]
    while body_lines and body_lines[0] == "":
        body_lines.pop(0)
    body = "\n".join(body_lines)

    parsed, _ = _parse_mapping(fm_lines, 0, 0, line_offset=2)
    return parsed, body


def parse_optional_frontmatter(text: str) -> tuple[dict[str, Any] | None, str]:
    """Parse YAML frontmatter if the document starts with `---`, else return `(None, text)`."""
    cleaned = text.lstrip("\ufeff")
    normalized = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    first_line = normalized.split("\n", 1)[0].rstrip()
    if first_line != "---":
        return None, normalized
    fm, body = parse_frontmatter(normalized)
    return fm, body


def _needs_quoting(value: str) -> bool:
    if not value:
        return True
    if value != value.strip():
        return True
    if value.lower() in _YAML_KEYWORDS:
        return True
    if _INT_RE.match(value) or _FLOAT_RE.match(value):
        return True
    if value.startswith(_NEEDS_QUOTE_START):
        return True
    if ": " in value or " #" in value or value.endswith(":"):
        return True
    return False


def _format_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if _needs_quoting(text):
        escaped = (
            text.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\r", "\\r")
            .replace("\t", "\\t")
            .replace("\n", "\\n")
        )
        return f'"{escaped}"'
    return text


def _dump_sequence(items: list[Any], indent: int) -> list[str]:
    prefix = " " * indent
    out: list[str] = []
    for item in items:
        if isinstance(item, dict):
            if not item:
                out.append(f"{prefix}- {{}}")
            else:
                nested = _dump_mapping(item, indent + 2)
                first_trimmed = nested[0][indent + 2 :]
                out.append(f"{prefix}- {first_trimmed}")
                out.extend(nested[1:])
        elif isinstance(item, list):
            if not item:
                out.append(f"{prefix}- []")
            else:
                out.append(f"{prefix}-")
                out.extend(_dump_sequence(item, indent + 2))
        else:
            out.append(f"{prefix}- {_format_scalar(item)}")
    return out


def _dump_mapping(data: dict[str, Any], indent: int = 0) -> list[str]:
    prefix = " " * indent
    out: list[str] = []
    wrap_width = max(20, 78 - indent)

    for key, value in data.items():
        if isinstance(value, dict):
            if not value:
                out.append(f"{prefix}{key}: {{}}")
            else:
                out.append(f"{prefix}{key}:")
                out.extend(_dump_mapping(value, indent + 2))
        elif isinstance(value, list):
            if not value:
                out.append(f"{prefix}{key}: []")
            else:
                out.append(f"{prefix}{key}:")
                out.extend(_dump_sequence(value, indent + 2))
        elif isinstance(value, str) and "\n" in value:
            # Preserve exact newlines using literal block scalar (`|`, `|-`, or `|+`)
            if value.endswith("\n\n"):
                chomp = "+"
                trimmed = value[:-1]
            elif value.endswith("\n"):
                chomp = ""
                trimmed = value[:-1]
            else:
                chomp = "-"
                trimmed = value
            out.append(f"{prefix}{key}: |{chomp}")
            for line in trimmed.split("\n"):
                out.append(f"{prefix}  {line}" if line else "")
        elif isinstance(value, str) and len(value) > 78 and value == value.strip():
            # Long single-line string: fold cleanly with `>-`
            out.append(f"{prefix}{key}: >-")
            for wline in textwrap.wrap(value, width=wrap_width) or [value]:
                out.append(f"{prefix}  {wline}")
        else:
            out.append(f"{prefix}{key}: {_format_scalar(value)}")
    return out


def dump_frontmatter(data: dict[str, Any]) -> str:
    """Serialize a mapping to a YAML frontmatter block."""
    lines = ["---", *_dump_mapping(data), "---"]
    return "\n".join(lines) + "\n"


def render_skill_markdown(frontmatter: dict[str, Any], body: str) -> str:
    """Render a full Markdown document with YAML frontmatter."""
    fm_block = dump_frontmatter(frontmatter)
    trimmed_body = body.strip("\n")
    if not trimmed_body:
        return fm_block
    return f"{fm_block}\n{trimmed_body}\n"
