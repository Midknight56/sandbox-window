"""Show an agent's answer the way it was meant: a pipe table as a table, **bold**, `code`, "- " lines as a list.

A small formatter of our own, no library. The words are never changed, added or dropped: only the marks (the pipes, the dashes of the
header line, the stars and the back ticks) are not shown. Everything is escaped first, so no answer can run as HTML or make a link.
A table that is not clean (no header line, uneven cells) stays plain text. The replay page has the same formatter in JavaScript
(`replay_export.py`); the two give the same result, which a test checks.
"""
from __future__ import annotations

import re
from html import escape as _escape
from typing import Any

from markupsafe import Markup

_RULE_CELL = re.compile(r"^:?-{3,}:?$")
_INLINE = re.compile(r"(`[^`\n]+`|\*\*[^*\n]+\*\*)")


def _esc(text: str) -> str:
    return _escape(text, quote=True)


def _pieces(text: str) -> str:
    """Text where a run of characters with a hyphen, slash or colon in it stays on one line (an id, a date, a path)."""
    out = []
    for part in re.split(r"(\s+)", text):
        if part.strip() and len(part) > 5 and re.search(r"[-/:]", part):
            out.append(f'<span class="nobreak">{_esc(part)}</span>')
        else:
            out.append(_esc(part))
    return "".join(out)


def inline(text: str) -> str:
    """One line of text with `code` and **bold**. The escaping happens here, before any tag is made."""
    out = []
    for chunk in _INLINE.split(text):
        if len(chunk) > 2 and chunk.startswith("`") and chunk.endswith("`"):
            out.append(f"<code>{_esc(chunk[1:-1])}</code>")
        elif len(chunk) > 4 and chunk.startswith("**") and chunk.endswith("**"):
            out.append(f"<strong>{_pieces(chunk[2:-2])}</strong>")
        else:
            out.append(_pieces(chunk))
    return "".join(out)


def _cells(line: str) -> list[str] | None:
    line = line.strip()
    if len(line) < 3 or not line.startswith("|") or not line.endswith("|"):
        return None
    return [c.strip() for c in line[1:-1].split("|")]


def _table(lines: list[str]) -> tuple[str, int] | None:
    """A table at the top of `lines`: header, rule line, rows. Returns (html, lines used) or None if it is not a clean table."""
    head = _cells(lines[0])
    if head is None or len(lines) < 2:
        return None
    rule = _cells(lines[1])
    if rule is None or len(rule) != len(head) or not all(_RULE_CELL.match(c) for c in rule):
        return None
    rows, used = [], 2
    while used < len(lines) and lines[used].strip().startswith("|"):
        cells = _cells(lines[used])
        if cells is None or len(cells) != len(head):
            return None                      # an uneven row: the whole thing stays plain text
        rows.append(cells)
        used += 1
    html = ["<table class=\"answer-table\"><thead><tr>"]
    html += [f"<th>{inline(c)}</th>" for c in head]
    html.append("</tr></thead><tbody>")
    for cells in rows:
        html.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells) + "</tr>")
    html.append("</tbody></table>")
    return "".join(html), used


def render(text: Any) -> Markup:
    """The answer as HTML. Line breaks stay as line breaks; blocks are a table, a list or lines of text."""
    lines = str(text if text is not None else "").replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("|"):
            made = _table(lines[i:])
            if made:
                out.append(made[0])
                i += made[1]
                continue
        if line.startswith("- ") and len(line) > 2:
            items = []
            while i < len(lines) and lines[i].startswith("- ") and len(lines[i]) > 2:
                items.append(f"<li>{inline(lines[i][2:])}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        out.append(f'<div class="line">{inline(line) or "&nbsp;"}</div>')
        i += 1
    return Markup('<div class="answer">' + "".join(out) + "</div>")
