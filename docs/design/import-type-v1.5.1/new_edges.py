"""The edges v1.5.1's three fixes add and remove on the bank's HEADs, by relation and by
reason (docs/design/import-type-v1.5.1.md §6). Not part of slurp.

    ~/Desktop/Slurp/slurp/.venv/bin/python -I new_edges.py [PROJECT...]   (default: the 14)

Each HEAD (~/slurp-bench/repos/PROJECT, clean) is indexed in a subprocess, one at a time,
with four snapshots of the package under ~/slurp-bench/v151/src/ (`git archive`), each
fix on top of the one before:

- v1.5.0;
- a06976b: an `import type` no longer hides the value import (#107);
- 1b61ca1: a name declared twice in one scope is silent on both TS branches;
- 695df3b: a default import resolves only through a default import's node.

An edge's reason is the step where it entered (added) or left (removed) for good. Within
the duplicates step, a removed edge is "ambiguous caller" or "ambiguous target" (ids
declared twice, as 695df3b's _ts_ambiguous_ids returns them), and an added one is "moved
to the enclosing definition" when a removed edge from an ambiguous id inside it had the
same target (in that step), else "regex: overloads and get/set kept". Before each
project the kernel's memory pressure must be normal (it waits otherwise).
Writes ~/slurp-bench/v151/new-edges-PROJECT.json and new-edges-summary.json.
"""

import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

BENCH = Path.home() / "slurp-bench"
SRC = BENCH / "v151" / "src"
OUT = BENCH / "v151"
STEPS = ["v1.5.0", "a06976b", "1b61ca1", "695df3b"]
REASON = {"a06976b": "#107: value import no longer hidden",
          "1b61ca1": "name declared twice",
          "695df3b": "default only through a default import"}
PROJECTS = ["sqlalchemy", "prometheus", "commons-lang", "tokio", "jsoup", "excalidraw",
            "caddy", "hono", "ripgrep", "gin", "click", "slurp", "prismastats", "ky"]

_INDEX = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
import slurp; assert slurp.__file__.startswith(sys.argv[1]), slurp.__file__
from pathlib import Path
from slurp import indexer as ix
ambiguous = set()
if hasattr(ix, "_ts_ambiguous_ids"):
    _orig = ix._ts_ambiguous_ids
    def _spy(declarations, ids):
        found = _orig(declarations, ids)
        ambiguous.update(found)
        return found
    ix._ts_ambiguous_ids = _spy
g = ix.index_project(Path(sys.argv[2]))
print(json.dumps({"nodes": {n["id"]: [n.get("source_file"), n.get("source_location")]
                            for n in g["nodes"]},
                  "links": [[e["source"], e["target"], e["relation"]] for e in g["links"]],
                  "ambiguous": sorted(ambiguous)}))
"""


def _pressure_normal() -> None:
    while True:
        level = subprocess.run(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
                               capture_output=True, text=True).stdout.strip()
        if level == "1":
            return
        free = subprocess.run(["memory_pressure"], capture_output=True, text=True).stdout
        print(f"  waiting: pressure level {level}, "
              f"{next((x for x in free.splitlines() if 'free percentage' in x), '?')}", flush=True)
        time.sleep(60)


def _index(src: Path, repo: Path) -> dict:
    out = subprocess.run([sys.executable, "-I", "-c", _INDEX, str(src), str(repo)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def measure(project: str) -> dict:
    repo = BENCH / "repos" / project
    dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"],
                           capture_output=True, text=True).stdout.strip()
    assert not dirty, f"{repo} has local changes"
    graphs = [_index(SRC / s, repo) for s in STEPS]
    sets = [{tuple(e) for e in g["links"]} for g in graphs]
    nodes = {**graphs[0]["nodes"], **graphs[-1]["nodes"]}
    ambiguous = set(graphs[-1]["ambiguous"])

    def where(nid: str) -> str:
        f, loc = nodes.get(nid) or ["?", "L?"]
        return f"{f}:{str(loc).lstrip('L')}"

    def step_of(edge: tuple, added: bool) -> str:
        # the last step whose membership change matches the net change
        for k in range(len(STEPS) - 1, 0, -1):
            if (edge in sets[k]) == added and (edge in sets[k - 1]) != added:
                return STEPS[k]
        raise AssertionError(edge)

    added = sorted(sets[-1] - sets[0])
    removed = sorted(sets[0] - sets[-1])
    # what the duplicates step itself took from ambiguous ids: an edge #107 had just
    # added (Child -> useEffect) never was in v1.5.0, so the net removals miss it
    dup_step = STEPS.index("1b61ca1")
    removed_from_ambiguous = {(u, v) for u, v, _r in sets[dup_step - 1] - sets[dup_step]
                              if u in ambiguous}

    def reason(edge: tuple, is_added: bool) -> str:
        step = step_of(edge, is_added)
        u, v, _r = edge
        if step != "1b61ca1":
            return REASON[step]
        if not is_added:
            return ("name declared twice: ambiguous caller" if u in ambiguous
                    else "name declared twice: ambiguous target" if v in ambiguous
                    else "name declared twice: other")
        moved = any(x.startswith(f"{u}.") and t == v for x, t in removed_from_ambiguous)
        return ("name declared twice: moved to the enclosing definition" if moved
                else "name declared twice: regex overloads and get/set kept")

    rows_added = [[u, v, r, reason((u, v, r), True), where(u), where(v)] for u, v, r in added]
    rows_removed = [[u, v, r, reason((u, v, r), False), where(u), where(v)]
                    for u, v, r in removed]
    per_step = {}
    for k in range(1, len(STEPS)):
        per_step[STEPS[k]] = {
            "added": dict(Counter(r for *_, r in sets[k] - sets[k - 1])),
            "removed": dict(Counter(r for *_, r in sets[k - 1] - sets[k]))}
    res = {
        "project": project,
        "same_node_ids": set(graphs[0]["nodes"]) == set(graphs[-1]["nodes"]),
        "edges": [len(s) for s in sets],
        "ambiguous_ids": len(ambiguous),
        "per_step": per_step,
        "added": rows_added,
        "removed": rows_removed,
    }
    res["net_added"] = {f"{r} | {why}": n for (r, why), n in Counter(
        (x[2], x[3]) for x in rows_added).most_common()}
    res["net_removed"] = {f"{r} | {why}": n for (r, why), n in Counter(
        (x[2], x[3]) for x in rows_removed).most_common()}
    print(f"## {project}: edges {' -> '.join(map(str, res['edges']))}; "
          f"+{len(added)} -{len(removed)}; ambiguous ids {len(ambiguous)}", flush=True)
    for k, v in res["net_added"].items():
        print(f"   + {v:5d}  {k}")
    for k, v in res["net_removed"].items():
        print(f"   - {v:5d}  {k}")
    return res


def main(projects: list[str]) -> None:
    summary = {}
    for p in projects or PROJECTS:
        _pressure_normal()
        res = measure(p)
        (OUT / f"new-edges-{p}.json").write_text(json.dumps(res, indent=1) + "\n")
        summary[p] = {k: res[k] for k in ("edges", "same_node_ids", "ambiguous_ids", "per_step",
                                           "net_added", "net_removed")}
    if not projects:
        (OUT / "new-edges-summary.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
