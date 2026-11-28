"""The bank with v1.5.1's three fixes against v1.5.0, on the criterion fixed before
measuring (docs/design/import-type-v1.5.1.md §4). Not part of slurp.

    python3 -I analyze.py

- With the fixes: ~/slurp-bench/v151/bank-real/ (bank_real.py on the 695df3b snapshot,
  every parent re-indexed, one process).
- Without: ~/slurp-bench/v15/bank-real/, v1.5's run of the same harness on c210b1d,
  whose slurp/ is v1.5.0's but for __init__'s version string, which index_project never
  reads (checked by spot_check.py on the first question of the TypeScript projects).

Criterion: the validation mean recall@4000 (markdown) may drop at most 0.01, and no
project of the 14 more than 0.03. The labelled sets are reported apart.
Writes ~/slurp-bench/v151/bank-summary.json.
"""

import json
import statistics as st
from pathlib import Path

BENCH = Path.home() / "slurp-bench"
WITH = BENCH / "v151" / "bank-real"
WITHOUT = BENCH / "v15" / "bank-real"
DERIVATION = ["ky", "prismastats", "hono", "jsoup", "caddy", "tokio", "sqlalchemy"]
VALIDATION = ["gin", "click", "ripgrep", "excalidraw", "commons-lang", "prometheus"]


def _rows(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    data = path.read_text()
    rows = [json.loads(x) for x in data[: data.rfind("\n") + 1].splitlines() if x.strip()]
    return {r["id"]: r for r in rows}


def main() -> None:
    report: dict = {"projects": {}}
    means: dict[str, tuple[float, float]] = {}
    for p in DERIVATION + VALIDATION + ["slurp"]:
        before, after = _rows(WITHOUT / f"{p}.jsonl"), _rows(WITH / f"{p}.jsonl")
        if not before or set(before) - set(after):
            report["projects"][p] = {"incomplete": f"{len(after)}/{len(before)}"}
            continue
        b = {i: before[i]["r"][0] for i in before}
        a = {i: after[i]["r"][0] for i in before}
        means[p] = (st.fmean(b.values()), st.fmean(a.values()))
        changed = [i for i in b if a[i] != b[i]]
        report["projects"][p] = {
            "questions": len(b),
            "v1.5.0": round(means[p][0], 4), "v1.5.1": round(means[p][1], 4),
            "delta": round(means[p][1] - means[p][0], 4),
            "better": sum(1 for i in changed if a[i] > b[i]),
            "worse": sum(1 for i in changed if a[i] < b[i]),
            "relevant_lost": sum(1 for i in b if after[i]["r"][3] != before[i]["r"][3]),
            "graphs_changed": sum(1 for i in b if (after[i]["nodes"], after[i]["renders"])
                                  != (before[i]["nodes"], before[i]["renders"])),
            "renders_median": [st.median(r["renders"] for r in before.values()),
                               st.median(r["renders"] for r in after.values())],
        }
    if all(p in means for p in DERIVATION + VALIDATION):
        for group, members in (("derivation", DERIVATION), ("validation", VALIDATION)):
            g = [st.fmean(means[p][k] for p in members) for k in (0, 1)]
            report[group] = {"v1.5.0": round(g[0], 4), "v1.5.1": round(g[1], 4),
                             "delta": round(g[1] - g[0], 4)}
        worst = min(means, key=lambda p: means[p][1] - means[p][0])
        drop = round(means[worst][1] - means[worst][0], 4)
        val = report["validation"]["delta"]
        report["criterion"] = {"validation_mean_delta": val, "validation_ok": val >= -0.01,
                               "worst_project": worst, "worst_delta": drop,
                               "per_project_ok": drop >= -0.03,
                               "PASS": val >= -0.01 and drop >= -0.03}
    ref_b, ref_a = WITHOUT / "ref.jsonl", WITH / "ref.jsonl"
    if ref_a.exists():
        rb = {(r["set"], r["id"]): r["r"][0] for r in map(json.loads, ref_b.read_text().split("\n")[:-1])}
        ra = {(r["set"], r["id"]): r["r"][0] for r in map(json.loads, ref_a.read_text().split("\n")[:-1])}
        report["labelled"] = {}
        for name in ("prismastats", "slurp"):
            keys = [k for k in rb if k[0] == name]
            report["labelled"][name] = {
                "v1.5.0": round(st.fmean(rb[k] for k in keys), 3),
                "v1.5.1": round(st.fmean(ra[k] for k in keys), 3),
                "worse": [k[1] for k in keys if ra[k] < rb[k]],
                "better": [k[1] for k in keys if ra[k] > rb[k]]}
    (BENCH / "v151" / "bank-summary.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "projects"}, indent=1))
    for p, info in report["projects"].items():
        print(p, json.dumps(info))


if __name__ == "__main__":
    main()
