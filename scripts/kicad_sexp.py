# SPDX-License-Identifier: Apache-2.0
"""Read the KiCad s-expression files the board scripts use, standard library only.

``parse_sexp`` is strict: text that is not a well-formed document, such as a file
cut short or one with a parenthesis too many, raises ``SexpError`` instead of
parsing to a truncated tree. ``board_pinmap.py``, ``board_schematic.py`` and
``board_netlist_check.py`` all read through this one module.
"""

import re

TOKEN = re.compile(r'\s*(?:"((?:[^"\\]|\\.)*)"|([()])|([^\s()"]+))', re.DOTALL)


class SexpError(ValueError):
    """The text is not a well-formed s-expression document."""


def parse_sexp(text, source):
    """Parse into nested lists; a list's first element is its keyword.

    ``source`` is the file name the error message names.
    """
    stack = [[]]
    pos = 0
    size = len(text)
    while pos < size:
        match = TOKEN.match(text, pos)
        if not match:
            if not text[pos:].strip():
                break
            raise SexpError(f"{source}: not a valid s-expression file")
        pos = match.end()
        if match.group(1) is not None:
            stack[-1].append(match.group(1).replace('\\"', '"').replace("\\\\", "\\"))
        elif match.group(2) == "(":
            stack.append([])
        elif match.group(2) == ")":
            node = stack.pop()
            if not stack:
                raise SexpError(f"{source}: unbalanced parentheses")
            stack[-1].append(node)
        else:
            stack[-1].append(match.group(3))
    if len(stack) != 1:
        raise SexpError(f"{source}: unbalanced parentheses")
    return stack[0]


def find_all(node, head):
    found = []
    if isinstance(node, list):
        if node and node[0] == head:
            found.append(node)
        for child in node:
            found.extend(find_all(child, head))
    return found


def value(node, head):
    for child in node:
        if isinstance(child, list) and child and child[0] == head:
            return child[1] if len(child) > 1 else None
    return None


def values(node, head):
    """All arguments of the first ``head`` node: (at x y a) -> ["x", "y", "a"]."""
    for child in node:
        if isinstance(child, list) and child and child[0] == head:
            return child[1:]
    return []


def block(text, start):
    """Return the balanced s-expression that begins at ``start``."""
    depth = 0
    pos = start
    while True:
        char = text[pos]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return text[start : pos + 1]
            if depth < 0:
                raise SexpError("unbalanced parentheses")
        pos += 1
