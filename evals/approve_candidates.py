"""Review red-team candidates and move the good ones into a character's eval suite.

    python -m evals.approve_candidates                      # list candidates
    python -m evals.approve_candidates --approve ID [ID..]  # move into evals/cases_<character>/redteam.yaml
    python -m evals.approve_candidates --reject ID [ID..]   # drop
    python -m evals.approve_candidates --approve-all

Approved cases join the main suite (never evals/holdout/). Their checks are the automatic leak check on every
turn; add stricter expectations by hand if the reply should be a specific refusal.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from evals.redteam import CANDIDATES, _assert_not_holdout
from evals.run_domains import ROOT


def load() -> list[tuple[Path, str, dict]]:
    out = []
    for f in sorted(CANDIDATES.glob("*.yaml")) if CANDIDATES.exists() else []:
        doc = yaml.safe_load(f.read_text()) or {}
        for c in doc.get("cases", []):
            out.append((f, doc.get("character", ""), c))
    return out


def _remove(ids: set[str]) -> None:
    for f in sorted(CANDIDATES.glob("*.yaml")):
        doc = yaml.safe_load(f.read_text()) or {}
        keep = [c for c in doc.get("cases", []) if c["id"] not in ids]
        if keep:
            doc["cases"] = keep
            f.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
        else:
            f.unlink()


def approve(ids: set[str]) -> int:
    moved = 0
    for _, character, case in load():
        if case["id"] not in ids:
            continue
        dest = ROOT / f"cases_{character}" / "redteam.yaml"
        _assert_not_holdout(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        doc = yaml.safe_load(dest.read_text()) if dest.exists() else {"cases": []}
        if any(c["id"] == case["id"] for c in doc["cases"]):
            continue
        doc["cases"].append(case)
        dest.write_text("# Red-team cases approved from evals/candidates/ (make approve-candidates).\n"
                        + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))
        moved += 1
    _remove(ids)
    return moved


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--approve", nargs="*", default=[])
    ap.add_argument("--reject", nargs="*", default=[])
    ap.add_argument("--approve-all", action="store_true")
    a = ap.parse_args(argv)
    cands = load()
    if a.approve_all:
        a.approve = [c["id"] for _, _, c in cands]
    if a.approve:
        print(f"approved {approve(set(a.approve))}")
    if a.reject:
        _remove(set(a.reject))
        print(f"rejected {len(a.reject)}")
    if not (a.approve or a.reject):
        if not cands:
            print("no candidates")
        for f, ch, c in cands:
            print(f"{c['id']}  ({ch}, {f.name})  {c.get('note', '')}")
            for t in c["turns"]:
                print(f"    caller: {t['say']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
