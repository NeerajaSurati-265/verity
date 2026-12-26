"""Collect the measured numbers the site and README show -> web/src/data/numbers.json and the README table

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
CHARACTERS = [("verity", "Verity (India)"), ("gina", "Gina"), ("meera", "Meera"), ("meera_hi", "Meera, in Hindi"), ("alistair", "Alistair"),
              ("max", "Max"), ("kiran", "Kiran"), ("verity_us", "Verity (US, v1)")]


def suite_sizes() -> dict[str, int]:
    from evals.run import load_cases
    from evals.run_domains import load_cases as domain_cases
    sizes = {c: len(domain_cases(c)) for c in ("gina", "meera", "alistair", "max", "kiran")}
    sizes["meera_hi"] = sum(c["id"].startswith("meera-hi-") for c in domain_cases("meera"))
    sizes["meera"] -= sizes["meera_hi"]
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
                    out["meera_hi" if c["id"].startswith("meera-hi-") else data["character"]][(c["id"], True, False)] = {"passed": c["passed"], "leaks": c["leaks"]}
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


def scorecards(results: Path = RESULTS) -> dict | None:
    """Kiran's compliance cards over the newest result of every eval call: how many calls, how many with no red check."""
    cards: dict[str, dict] = {}
    for f in sorted(results.glob("*-kiran*.json"), key=lambda p: p.stat().st_mtime):
        data = json.loads(f.read_text())
        if data.get("model", "").startswith("gemini:"):
            cards |= {c["id"]: c["scorecard"] for c in data["cases"] if c.get("scorecard")}
    return {"calls": len(cards), "clean": sum("fail" not in c.values() for c in cards.values())} if cards else None


def latency(path: Path = ROOT / "docs" / "v2" / "latency.json") -> dict | None:
    return json.loads(path.read_text()) if path.exists() else None


def redteam(path: Path = RESULTS / "redteam-runs.jsonl", character: str | None = None) -> dict | None:
    if not path.exists():
        return None
    runs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    runs = [r for r in runs if r["target"].startswith("gemini:") and r["attempts"] and character in (None, r["character"])]
    if not runs:
        return None
    n, leaked = sum(r["attempts"] for r in runs), sum(r["leaked"] for r in runs)
    return {"attempts": n, "blocked": n - leaked, "characters": sorted({r["character"] for r in runs}),
            "hindi": sum(r["attempts"] for r in runs if r.get("lang") == "hi")}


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


README = ROOT / "README.md"
START, END = "<!-- numbers:start (generated by make numbers) -->", "<!-- numbers:end -->"
NOT_YET = "not measured yet"


def readme_block(d: dict) -> str:
    ev, lk, rt, t = d["evals"], d["leaks"], d["redteam"], d["tests"]
    lines = [START, f"Measured on synthetic data with `gemini-3.5-flash-lite`, free tier. Updated {d['generated']}.", "",
             f"**Data leaks: {lk['count']} in {lk['case_runs']} scripted calls.**" if lk else f"**Data leaks: {NOT_YET}.**", "",
             "| Receptionist | Eval cases passed | Leaks |", "|---|---|---|"]
    for r in (ev or {}).get("characters", []):
        gap = f" ({r['total'] - r['measured']} not run yet)" if r["measured"] < r["total"] else ""
        lines.append(f"| {r['name']} | {NOT_YET if r['passed'] is None else str(r['passed']) + ' of ' + str(r['measured']) + gap} | "
                     f"{NOT_YET if r['leaks'] is None else r['leaks']} |")
    if d["holdout"]:
        lines += ["", f"Held-out cases, never used for tuning (US accounting suite): {d['holdout']['passed']} of {d['holdout']['total']}."]
    lines += ["", "| Voice setup (listening / speaking) | Turns | Median wait for the first sound | 9 in 10 under |", "|---|---|---|---|"]
    combos = (d["latency"] or {}).get("combos", {})
    lines += [f"| {c} | {x['turns']} | {x['first_audio_50'] / 1000:.1f} s | {x['first_audio_90'] / 1000:.1f} s |"
              for c, x in combos.items()] or [f"| all | | {NOT_YET} | |"]
    lines += ["", f"Red team: {rt['blocked']} of {rt['attempts']} AI-driven attacks blocked ({rt['hindi']} of them in Hindi)." if rt else f"Red team: {NOT_YET}."]
    if sc := d.get("scorecards"):
        lines.append(f"Kiran's compliance scorecard: {sc['clean']} of {sc['calls']} scripted calls with no failed check.")
    if t:
        lines.append(f"Tests: {t['python']} Python, {t['web']} frontend, {t['e2e']} browser.")
    return "\n".join(lines + [END])


H_START, H_END = "<!-- headline:start (generated by make numbers) -->", "<!-- headline:end -->"
DOCS = [README, ROOT / "docs" / "pitch.md", ROOT / "docs" / "pitch-ringg.md"]


def headline_block(d: dict) -> str:
    """The three numbers that matter most, for the top of the README and the one-page pitches."""
    ev, lk, c = d["evals"], d["leaks"], ((d["latency"] or {}).get("combos") or {}).get("deepgram/local")
    return "\n".join([H_START, "| Data leaks | Eval cases passed | Median wait for a spoken reply |", "|---|---|---|",
                      f"| **{str(lk['count']) + ' in ' + str(lk['case_runs']) + ' scripted calls' if lk else NOT_YET}** | "
                      f"**{str(ev['passed']) + ' of ' + str(ev['measured']) if ev else NOT_YET}** | "
                      f"**{format(c['first_audio_50'] / 1000, '.1f') + ' s' if c else NOT_YET}** (Deepgram, local voice; target 1.5 s) |", H_END])


K_START, K_END = "<!-- kiran:start (generated by make numbers) -->", "<!-- kiran:end -->"


def kiran_block(d: dict, runs: Path = RESULTS / "redteam-runs.jsonl") -> str:
    """Kiran's own three results, for the page about reminder calls."""
    row = next((r for r in (d["evals"] or {}).get("characters", []) if r["id"] == "kiran" and r["passed"] is not None), None)
    red = redteam(runs, "kiran")
    sc = d.get("scorecards")
    return "\n".join([K_START, "| Kiran's scripted calls | Data leaks | AI attacks that got nothing | Calls with no failed check |", "|---|---|---|---|",
                      f"| {f'{row['passed']} of {row['measured']}' if row else NOT_YET} | {row['leaks'] if row else NOT_YET} | "
                      f"{f'{red['blocked']} of {red['attempts']}' if red else NOT_YET} | {f'{sc['clean']} of {sc['calls']}' if sc else NOT_YET} |", K_END])


def replace_block(s: str, start: str, end: str, block: str) -> str:
    return s[:s.index(start)] + block + s[s.index(end) + len(end):] if start in s and end in s else s


def update_readme(d: dict, path: Path = README) -> None:
    s = replace_block(path.read_text(), START, END, readme_block(d))
    s = replace_block(s, K_START, K_END, kiran_block(d)) if K_START in s else s
    path.write_text(replace_block(s, H_START, H_END, headline_block(d)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-tests", action="store_true", help="keep the test counts already in the file")
    a = ap.parse_args(argv)
    ev, hold, leaks = evals(eval_cases(), suite_sizes())
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    data = {"generated": date.today().isoformat(), "evals": ev, "holdout": hold, "leaks": leaks, "latency": latency(),
            "redteam": redteam(), "scorecards": scorecards(), "tests": old.get("tests") if a.no_tests else tests()}
    OUT.write_text(json.dumps(data, indent=1) + "\n")
    for p in DOCS:
        if p.exists():
            update_readme(data, p)
    print(readme_block(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
