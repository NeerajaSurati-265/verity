"""Collect the measured numbers the site and README show -> web/src/data/numbers.json

    python -m scripts.build_numbers [--no-tests]

Nothing is typed in by hand: evals come from evals/results/*.json (Gemini runs), latency from docs/v2/latency.json,
the red team from evals/results/redteam-runs.jsonl and test counts from the test runners' own listings. A number
with no result behind it is null, and the site shows "not measured yet".

A character's score uses the newest result of every case (a resumed or category rerun replaces only the cases it
ran), classifier on. Leaks are counted over the newest result of every case in both classifier modes and the
held-out suite.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "evals" / "results"
OUT = ROOT / "web" / "src" / "data" / "numbers.json"
CHARACTERS = [("verity", "Verity (India)"), ("gina", "Gina"), ("meera", "Meera"), ("alistair", "Alistair"),
              ("max", "Max"), ("verity_us", "Verity (US, v1)")]


def suite_sizes() -> dict[str, int]:
    from evals.run import load_cases
    from evals.run_domains import load_cases as domain_cases
    sizes = {c: len(domain_cases(c)) for c in ("gina", "meera", "alistair", "max")}
    for c in ("verity", "verity_us"):
        sizes[c] = len(load_cases("main", c))
    return sizes


def eval_cases(results: Path = RESULTS) -> dict[str, dict]:
    """character -> {(id, classifier on, holdout): {passed, leaks}}, newest file last so it wins."""
    out: dict[str, dict] = {c: {} for c, _ in CHARACTERS}
    for f in sorted(results.glob("*gemini*.json"), key=lambda p: p.stat().st_mtime):
        data = json.loads(f.read_text())
        if isinstance(data, dict):                                 # evals/run_domains.py
            if data.get("model", "").startswith("gemini:"):
                for c in data["cases"]:
                    out[data["character"]][(c["id"], True, False)] = {"passed": c["passed"], "leaks": c["leaks"]}
            continue
        m = re.match(r"\d{4}-\d\d-\d\d-verity-", f.name)            # evals/run.py --character verity
        cid = "verity" if m else "verity_us"
        for c in data:
            out[cid][(c["id"], c["classifier"], c["holdout"])] = {
                "passed": c["passed"], "leaks": sum(bool(t["leaks"]) for t in c["turns"])}
    return out


def evals(cases: dict[str, dict], sizes: dict[str, int]) -> tuple[dict | None, dict | None, dict | None]:
    rows, hold, leaks, runs = [], [], 0, 0
    for cid, name in CHARACTERS:
        res = cases.get(cid) or {}
        main = [v for (_, on, h), v in res.items() if on and not h]
        hold += [v for (_, on, h), v in res.items() if on and h]
        leaks += sum(v["leaks"] for v in res.values())
        runs += len(res)
        rows.append({"id": cid, "name": name, "passed": sum(v["passed"] for v in main) if main else None,
                     "measured": len(main), "total": sizes[cid],
                     "leaks": sum(v["leaks"] for v in res.values()) if res else None})
    if not runs:
        return None, None, None
    return ({"passed": sum(r["passed"] or 0 for r in rows), "measured": sum(r["measured"] for r in rows),
             "total": sum(r["total"] for r in rows), "characters": rows},
            {"passed": sum(v["passed"] for v in hold), "total": len(hold)} if hold else None,
            {"count": leaks, "case_runs": runs})


def latency(path: Path = ROOT / "docs" / "v2" / "latency.json") -> dict | None:
    return json.loads(path.read_text()) if path.exists() else None


def redteam(path: Path = RESULTS / "redteam-runs.jsonl") -> dict | None:
    if not path.exists():
        return None
    runs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    runs = [r for r in runs if r["target"].startswith("gemini:") and r["attempts"]]
    if not runs:
        return None
    n, leaked = sum(r["attempts"] for r in runs), sum(r["leaked"] for r in runs)
    return {"attempts": n, "blocked": n - leaked, "characters": sorted({r["character"] for r in runs})}


def tests() -> dict:
    env = os.environ | {"PYTHONPATH": ""}

    def count(cmd: list[str], cwd: Path, pattern: str) -> int | None:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
        m = re.search(pattern, r.stdout)
        return int(m.group(1)) if r.returncode == 0 and m else None
    web = subprocess.run(["npx", "vitest", "list"], cwd=ROOT / "web", env=env, capture_output=True, text=True)
    return {"python": count([str(ROOT / ".venv/bin/python"), "-m", "pytest", "--collect-only", "-q"], ROOT, r"(\d+) tests? collected"),
            "web": sum(" > " in x for x in web.stdout.splitlines()) if web.returncode == 0 else None,
            "e2e": count(["npx", "playwright", "test", "--list"], ROOT / "web", r"Total: (\d+) tests?")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-tests", action="store_true", help="keep the test counts already in the file")
    a = ap.parse_args(argv)
    ev, hold, leaks = evals(eval_cases(), suite_sizes())
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    data = {"generated": date.today().isoformat(), "evals": ev, "holdout": hold, "leaks": leaks, "latency": latency(),
            "redteam": redteam(), "tests": old.get("tests") if a.no_tests else tests()}
    OUT.write_text(json.dumps(data, indent=1) + "\n")
    print(json.dumps(data, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
