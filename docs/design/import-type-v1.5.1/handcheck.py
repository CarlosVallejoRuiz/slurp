"""Draws the hand-check samples of v1.5.1's three fixes. Not part of slurp.

    ~/Desktop/Slurp/slurp/.venv/bin/python -I handcheck.py

From every edge new_edges.py found added or removed on the bank's HEADs
(~/slurp-bench/v151/new-edges-*.json), 20 added and 20 removed edges are drawn with
random.Random(151). For each, the evidence, with file:line (and byte offsets: a
minified bundle is one line):

- the reason new_edges.py gave, the caller's and the target's declarations;
- every declaration of the caller's and of the target's id in the file, as the checkout's
  own _TSVisitor emits them (its byte span recorded from the visitor), the first one
  marked: the graph's node is the first copy;
- each use of the target's name in the file (call, `new`, JSX), with the functions around
  it straight from tree-sitter, and the import statements naming the target's module;
- a mechanical hint, checked by hand:
  - caller's own body uses the target: whether the first copy of the caller (its own body,
    not a nested declaration that is a node) holds a use;
  - binding: for each such use, the copy of the target it binds to under JavaScript's
    scoping (innermost enclosing declaration; a parameter or another binding of the name
    in between shadows it).

The verdicts are written by hand in resultados/revision-manual.md.
Writes ~/slurp-bench/v151/handcheck/sample.txt.
"""

import json
import random
import re
import sys
from functools import cache
from pathlib import Path

import tree_sitter_typescript as tsts
from tree_sitter import Language, Parser

from slurp import indexer as ix

BENCH = Path.home() / "slurp-bench"
OUT = BENCH / "v151" / "handcheck"
N = 20
_FUNCS = {"function_declaration", "arrow_function", "function_expression", "function",
          "method_definition", "generator_function_declaration", "generator_function"}
_IMPORT = re.compile(r"^\s*import\s+(type\s+)?([^;]*?)\s*\bfrom\s*['\"]([^'\"]+)['\"]",
                     re.MULTILINE)


@cache
def _source(path: Path) -> bytes:
    return path.read_bytes()


@cache
def _tree(path: Path):
    tsx = path.suffix in (".tsx", ".jsx")       # the grammar slurp uses for the file
    return Parser(Language(tsts.language_tsx() if tsx else tsts.language_typescript())).parse(
        _source(path))


@cache
def _declarations(path: Path, rel: str) -> dict[str, list[tuple[int, int]]]:
    """id -> byte spans of each declaration _TSVisitor emits for it, in emit order."""
    found: dict[str, list[tuple[int, int]]] = {}
    orig = ix._BaseVisitor._emit

    def spy(self, name, ntype, lineno, **extra):
        nid = orig(self, name, ntype, lineno, **extra)
        frame = sys._getframe(1).f_locals
        node = frame.get("child") if frame.get("child") is not None else frame.get("node")
        if node is not None and ntype in ("function", "class"):
            found.setdefault(nid, []).append((node.start_byte, node.end_byte))
        return nid

    visitor = ix._TSVisitor(Path(rel), ix._file_id(Path(rel)))
    ix._BaseVisitor._emit = spy
    try:
        visitor.visit(_tree(path).root_node)
    finally:
        ix._BaseVisitor._emit = orig
    return found


def _line(path: Path, byte: int) -> int:
    return _source(path).count(b"\n", 0, byte) + 1


def _snippet(path: Path, byte: int, width: int = 110) -> str:
    src = _source(path)
    start = src.rfind(b"\n", 0, byte) + 1
    end = src.find(b"\n", byte)
    end = len(src) if end == -1 else end
    if end - start > width:          # a long (minified) line: a window around the byte
        start, end = max(start, byte - width // 2), min(end, byte + width // 2)
    return src[start:end].decode("utf-8", "replace").strip()


def _chain(path: Path, byte: int) -> str:
    node = _tree(path).root_node.descendant_for_byte_range(byte, byte)
    chain = []
    while node is not None:
        if node.type in _FUNCS:
            name = node.child_by_field_name("name")
            if name is None and node.parent is not None and node.parent.type == "variable_declarator":
                name = node.parent.child_by_field_name("name")
            label = name.text.decode() if name is not None else "<anonymous>"
            chain.append(f"{label}@{_line(path, node.start_byte)}")
        node = node.parent
    return " > ".join(reversed(chain)) or "(module level)"


def _uses(path: Path, names: set[str]) -> list[int]:
    """Byte offsets of calls (`x(`, `new x`), member calls (`ns.x(`) and JSX (`<x`) of names."""
    out = []

    def walk(node):
        target = None
        if node.type in ("call_expression", "new_expression"):
            fn = node.child_by_field_name("function") or node.child_by_field_name("constructor")
            if fn is not None:
                target = fn
        elif node.type in ("jsx_opening_element", "jsx_self_closing_element"):
            target = node.child_by_field_name("name")
        if target is not None and target.text.decode("utf-8", "replace") in names:
            out.append(target.start_byte)
        for child in node.children:
            walk(child)

    walk(_tree(path).root_node)
    return out


def _binds_to(path: Path, byte: int, name: str, copies: list[tuple[int, int]]) -> str:
    """Which copy of *name* a use at *byte* refers to, under JavaScript scoping."""
    def container(span):
        node = _tree(path).root_node.descendant_for_byte_range(span[0], span[1])
        while node is not None and (node.start_byte, node.end_byte) != span:
            node = node.parent
        while node is not None and node.type not in ("statement_block", "program", "class_body"):
            node = node.parent
        return node

    visible = []
    for k, span in enumerate(copies):
        box = container(span)
        if box is not None and box.start_byte <= byte < box.end_byte:
            visible.append((box.end_byte - box.start_byte, k, box))
    if not visible:
        return "no copy in scope (another binding, or none)"
    _w, k, box = min(visible)
    # a parameter or another binding of the name between the use and that copy shadows it
    node = _tree(path).root_node.descendant_for_byte_range(byte, byte)
    while node is not None and node != box:
        if node.type in _FUNCS:
            params = node.child_by_field_name("parameters") or node.child_by_field_name("parameter")
            if params is not None and re.search(rf"(?<![\w$.]){re.escape(name)}(?![\w$])",
                                                params.text.decode("utf-8", "replace")):
                return f"shadowed by a parameter at L{_line(path, node.start_byte)}"
        node = node.parent
    return f"copy #{k + 1} of {len(copies)}" + (" (the node's)" if k == 0 else "")


def _evidence(p: str, row: list, tag: str) -> list[str]:
    u, v, rel, why, wu, wv = row
    root = BENCH / "repos" / p
    fu = wu.rpartition(":")[0]
    fv = wv.rpartition(":")[0]
    path_u = root / fu
    out = [f"{tag}  [{p}]  {u}  --{rel}-->  {v}", f"    reason: {why}"]
    if not fu.endswith((".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")):
        return out + ["    (not a TS/JS file)", ""]
    broken = ix._tree_is_broken(_tree(path_u))
    out.append(f"    caller file {fu}: tree-sitter tree {'BROKEN -> regex branch' if broken else 'ok'}")
    decls = _declarations(path_u, fu)
    symbol = v.rsplit(".", 1)[-1]
    names = {symbol}
    whole = _source(path_u).decode("utf-8", "replace")
    stem = Path(fv).with_suffix("").name
    for m in _IMPORT.finditer(whole):
        module = re.sub(r"\.(ts|tsx|js|jsx|mjs|cjs)$", "", m.group(3))
        if fv and Path(module).name == stem:
            line = whole.count("\n", 0, m.start(0) + len(m.group(0)) - len(m.group(0).lstrip())) + 1
            out.append(f"    {fu}:{line}: {' '.join(m.group(0).split())[:130]}   "
                       f"[{'type-only' if m.group(1) else 'value'} import]")
            for piece in re.findall(r"\b([\w$]+)\s+as\s+([\w$]+)", m.group(2)):
                if piece[0] == symbol:
                    names.add(piece[1])
    for nid, label in ((u, "caller"), (v, "target")):
        copies = decls.get(nid, [])
        if copies:
            out.append(f"    {label} {nid}: {len(copies)} declaration(s) in {fu}")
            for k, (s, _e) in enumerate(copies[:6]):
                out.append(f"      #{k + 1}{' (node)' if k == 0 else ''} L{_line(path_u, s)} "
                           f"b{s}: {_snippet(path_u, s, 90)}")
            if len(copies) > 6:
                out.append(f"      … {len(copies) - 6} more")
        elif nid != ix._file_id(Path(fu)):
            out.append(f"    {label} {nid}: declared in another file ({wv if label == 'target' else wu})")
    uses = _uses(path_u, names)
    caller_copies = decls.get(u, [])
    own = caller_copies[0] if caller_copies else None
    nested = [s for nid, spans in decls.items() for s in spans
              if own and own[0] < s[0] and s[1] <= own[1]]
    in_own = [b for b in uses if own and own[0] <= b < own[1]
              and not any(s[0] <= b < s[1] for s in nested)]
    if own:
        out.append(f"    hint: the caller's first copy uses {sorted(names)} in its own body: "
                   f"{'YES (' + str(len(in_own)) + ')' if in_own else 'NO'}")
    # the caller's own uses first: they decide the verdict
    for b in sorted(uses, key=lambda b: (b not in in_own, b))[:8]:
        mark = "  <- in the caller's own body" if b in in_own else ""
        out.append(f"    use L{_line(path_u, b)} b{b}: {_snippet(path_u, b, 100)}{mark}")
        out.append(f"        inside: {_chain(path_u, b)}")
        if v in decls and fv == fu:
            out.append(f"        binds to: {_binds_to(path_u, b, symbol, decls[v])}")
    if len(uses) > 8:
        out.append(f"    … {len(uses) - 8} more uses")
    out.append("")
    return out


def main() -> None:
    added, removed = [], []
    for f in sorted((BENCH / "v151").glob("new-edges-*.json")):
        if f.name == "new-edges-summary.json":
            continue
        data = json.loads(f.read_text())
        added += [(data["project"], r) for r in data["added"]]
        removed += [(data["project"], r) for r in data["removed"]]
    added.sort()
    removed.sort()
    rng = random.Random(151)
    report = [f"{len(added)} edges added and {len(removed)} removed on the 14 HEADs; "
              f"{N} of each drawn with random.Random(151)\n", "== ADDED ==\n"]
    for k, (p, row) in enumerate(rng.sample(added, min(N, len(added))), 1):
        report += _evidence(p, row, f"A{k:02d}")
    report.append("== REMOVED ==\n")
    for k, (p, row) in enumerate(rng.sample(removed, min(N, len(removed))), 1):
        report += _evidence(p, row, f"R{k:02d}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "sample.txt").write_text("\n".join(report) + "\n")
    print("\n".join(report))


if __name__ == "__main__":
    main()
