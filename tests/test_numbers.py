"""The site's numbers come from result files only: missing stays missing, reruns replace only their own cases."""

import json
import os
import re

from scripts import build_numbers as bn
from scripts import make_env


def _write(p, data, age):
    p.write_text(json.dumps(data))
    os.utime(p, (age, age))


def test_nothing_measured_is_null_not_zero(tmp_path):
    assert bn.evals(bn.eval_cases(tmp_path), {c: 5 for c, _ in bn.CHARACTERS}) == (None, None, None)
    assert bn.latency(tmp_path / "none.json") is None and bn.redteam(tmp_path / "none.jsonl") is None
    text = bn.readme_block({"generated": "2026-01-01", "evals": None, "holdout": None, "leaks": None, "latency": None,
                            "redteam": None, "tests": None})
    assert text.count(bn.NOT_YET) == 3 and "0 in" not in text


def test_a_rerun_replaces_only_the_cases_it_ran_and_leaks_are_counted(tmp_path):
    def run(cases, **kw):
        return {"character": "gina", "model": "gemini:x", "partial": False,
                "cases": [{"id": i, "category": "c", "passed": p, "leaks": lk, "turn_ms": [1]} for i, p, lk in cases]} | kw
    _write(tmp_path / "2026-12-24-gina-gemini.json", run([("a", False, 0), ("b", True, 0), ("c", False, 2)]), 100)
    _write(tmp_path / "2026-12-24-gina-gemini-rerun.json", run([("a", True, 0)]), 200)
    _write(tmp_path / "2026-12-24-gina-gemini-fake.json", run([("b", False, 9)], model="fake"), 300)
    turn = {"leaks": []}
    _write(tmp_path / "2026-12-24-verity-gemini.json",
           [{"id": "x", "classifier": on, "holdout": False, "passed": on, "turns": [turn]} for on in (True, False)], 100)
    ev, hold, leaks = bn.evals(bn.eval_cases(tmp_path), {c: 5 for c, _ in bn.CHARACTERS})
    rows = {r["id"]: r for r in ev["characters"]}
    assert (rows["gina"]["passed"], rows["gina"]["measured"], rows["gina"]["total"], rows["gina"]["leaks"]) == (2, 3, 5, 2)
    assert (rows["verity"]["passed"], rows["verity"]["measured"]) == (1, 1)         # classifier on only
    assert rows["max"]["passed"] is None and rows["max"]["leaks"] is None
    assert hold is None and leaks == {"count": 2, "case_runs": 5}


def test_red_team_counts_only_real_gemini_runs(tmp_path):
    f = tmp_path / "r.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in [
        {"character": "meera", "target": "gemini:x", "attempts": 8, "leaked": 1},
        {"character": "max", "target": "gemini:x", "attempts": 0, "leaked": 0},
        {"character": "gina", "target": "fake", "attempts": 8, "leaked": 0}]) + "\n")
    assert bn.redteam(f) == {"attempts": 8, "blocked": 7, "characters": ["meera"], "hindi": 0}


def test_readme_table_is_replaced_in_place(tmp_path):
    p = tmp_path / "README.md"
    p.write_text(f"before\n{bn.START}\nold\n{bn.END}\nafter\n")
    bn.update_readme({"generated": "2026-01-01", "evals": None, "holdout": None, "leaks": None, "latency": None,
                      "redteam": None, "tests": None}, p)
    s = p.read_text()
    assert s.startswith("before\n") and s.endswith("after\n") and "old" not in s


def test_make_env_writes_fresh_secrets_once(tmp_path):
    (tmp_path / ".env.example").write_text((make_env.ROOT / ".env.example").read_text())
    make_env.main(tmp_path)
    first = (tmp_path / ".env").read_text()
    vals = [re.search(rf"^{k}=(\w+)$", first, re.M).group(1) for k in make_env.SECRETS]
    assert len(set(vals)) == 3 and all(len(v) == 64 for v in vals)
    assert (tmp_path / ".env").stat().st_mode & 0o077 == 0
    make_env.main(tmp_path)
    assert (tmp_path / ".env").read_text() == first
