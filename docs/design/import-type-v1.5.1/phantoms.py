"""Edges that come from a declaration the tree-sitter call pass walks but _TSVisitor never
emits (a "phantom"), on the bank's HEADs. Not part of slurp.

    ~/Desktop/Slurp/slurp/.venv/bin/python -I phantoms.py [PROJECT...]   (default: the 14)

_TSVisitor does not walk a const's value unless it is a function (or React's memo /
forwardRef), so `const Pg = new X(function () { function J() {...} })` makes no node J;
_TSCallVisitor does walk it, and stacks the id `<file>.J`. When that id is another
declaration's node (an emitted `function J` elsewhere in the same scope), the phantom's
calls land on it: the misattribution v1.5.1's duplicate rule cannot see, since it counts
_TSVisitor's nodes. Found in the hand check (caddy's minified asciinema player). With the
checkout's indexer; each project in a subprocess, memory pressure checked first.
Writes ~/slurp-bench/v151/phantoms.json.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

BENCH = Path.home() / "slurp-bench"
PROJECTS = ["sqlalchemy", "prometheus", "commons-lang", "tokio", "jsoup", "excalidraw",
            "caddy", "hono", "ripgrep", "gin", "click", "slurp", "prismastats", "ky"]

_PROBE = r"""
import json, sys
from pathlib import Path
from slurp import indexer as ix
root = Path(sys.argv[1])
emitted = {}            # (file, id) -> start bytes of the declarations _TSVisitor emitted
orig_emit = ix._BaseVisitor._emit
def emit(self, name, ntype, lineno, **extra):
    nid = orig_emit(self, name, ntype, lineno, **extra)
    if isinstance(self, ix._TSVisitor) and ntype in ("function", "class"):
        loc = sys._getframe(1).f_locals
        node = loc.get("child") if loc.get("child") is not None else loc.get("node")
        if node is not None:
            emitted.setdefault((str(self.rel_path), nid), set()).add(node.start_byte)
    return nid
ix._BaseVisitor._emit = emit
phantom_scopes = []     # per call visitor: stack of booleans, True inside a phantom
orig_scope = ix._TSCallVisitor._visit_scope_decl
def scope(self, node):
    name = self._ts_name(node)
    nid = f"{self._parent}.{name}" if name else None
    key = (str(self.rel_path), nid)
    is_phantom = (nid is not None and key in emitted
                  and node.start_byte not in emitted[key] and nid in self.symbols)
    self._phantom = getattr(self, "_phantom", []) + [is_phantom]
    try:
        return orig_scope(self, node)
    finally:
        self._phantom = self._phantom[:-1]
# every visit_* alias was bound to the original at class creation
for attr, value in list(vars(ix._TSCallVisitor).items()):
    if value is orig_scope:
        setattr(ix._TSCallVisitor, attr, scope)
found = []
orig_add = ix._TSCallVisitor._add
def add(self, target, symbol=None):
    if getattr(self, "_phantom", []) and self._phantom[-1] and self._caller == self._parent:
        found.append([str(self.rel_path), self._caller, target, symbol])
    return orig_add(self, target, symbol)
ix._TSCallVisitor._add = add
g = ix.index_project(root)
final = {(e["source"], e["target"]) for e in g["links"]}
kept = [f for f in found if (f[1], f[2]) in final]     # a local target, still in the graph
pending = [f for f in found if f[3] is not None]          # through an import, resolved later
print(json.dumps({"phantom_calls": len(found), "local_edges_in_graph": len(kept),
                  "through_imports": len(pending),
                  "files": sorted({f[0] for f in found}), "sample": kept[:10]}))
"""


def main(projects: list[str]) -> None:
    out = {}
    for p in projects or PROJECTS:
        while subprocess.run(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
                             capture_output=True, text=True).stdout.strip() != "1":
            print("  waiting for normal memory pressure", flush=True)
            time.sleep(60)
        res = subprocess.run([sys.executable, "-I", "-c", _PROBE, str(BENCH / "repos" / p)],
                             capture_output=True, text=True, check=True).stdout
        out[p] = json.loads(res)
        print(p, {k: v for k, v in out[p].items() if k != "sample"}, flush=True)
    (BENCH / "v151" / "phantoms.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
