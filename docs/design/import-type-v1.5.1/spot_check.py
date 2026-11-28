"""v1.5's bank run (c210b1d) stands for v1.5.0: a spot check. Not part of slurp.

    ~/Desktop/Slurp/slurp/.venv/bin/python -I spot_check.py

analyze.py compares v1.5.1 with ~/slurp-bench/v15/bank-real/, which bank_real.py wrote on
c210b1d. Between c210b1d and the v1.5.0 tag slurp/ changes only __init__'s version
string, which index_project never reads. As a check, the parent of the first question of
each project with TypeScript is indexed with the v1.5.0 snapshot (~/slurp-bench/v151/src/
v1.5.0), in the v1.5.1 bank's worktree, and its node and `renders` counts compared with
the row v1.5's run wrote. The worktree is left at the bank repository's HEAD.
"""

import json
import runpy
import subprocess
import sys
from pathlib import Path

BENCH = Path.home() / "slurp-bench"
HERE = Path(__file__).resolve().parent
TS_PROJECTS = ["prismastats", "hono", "excalidraw", "prometheus", "ky"]
_COUNT = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
import slurp; assert slurp.__file__.startswith(sys.argv[1])
from pathlib import Path
from slurp.indexer import index_project
g = index_project(Path(sys.argv[2]))
print(json.dumps([len(g["nodes"]), sum(1 for e in g["links"] if e["relation"] == "renders")]))
"""


def main() -> None:
    bank = runpy.run_path(str(HERE.parent / "jsx-v1.5" / "bank_real.py"), run_name="bank_real")
    bank["WORK"] = BENCH / "v151" / "work"
    ok = True
    for p in TS_PROJECTS:
        rec = next(r for r in map(json.loads, (BENCH / "results" / f"{p}.jsonl")
                                  .read_text().splitlines()) if r.get("present"))
        row = next(r for r in map(json.loads, (BENCH / "v15" / "bank-real" / f"{p}.jsonl")
                                  .read_text().splitlines()) if r["id"] == rec["id"])
        work = BENCH / "v151" / "work" / p
        bank["_checkout"](work, rec["parent"])
        try:
            got = json.loads(subprocess.run(
                [sys.executable, "-I", "-c", _COUNT, str(BENCH / "v151" / "src" / "v1.5.0"),
                 str(work)], capture_output=True, text=True, check=True).stdout)
        finally:
            bank["_back_to_head"](p, work)
        same = got == [row["nodes"], row["renders"]]
        ok &= same
        print(f"{p} {rec['id']}: v1.5.0 {got} vs v1.5 run {[row['nodes'], row['renders']]}"
              f" -> {'same' if same else 'DIFFERENT'}")
    print("all same" if ok else "SOME DIFFER")


if __name__ == "__main__":
    main()
