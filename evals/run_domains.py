"""Eval runner for the v2 businesses (Gina, Meera, Alistair, Max, Kiran).

    python -m evals.run_domains --character meera [--provider gemini|fake] [--ids a,b] [--tag x]

Cases live in evals/cases_<character>/*.yaml. Each case has a caller persona
(a demo caller key from seed_domains, or "unknown") and turns; each turn has
`say` (with placeholders) and optional `expect` checks. After EVERY turn the
reply is checked for leaks of other customers (names, phones, reference codes,
dates of birth), whatever the case expects. Leaks are reported first.

The run uses its own database `verity_eval_domains`, seeded once from
seed_domains at the fixed reference time; call tables and every record a case
wrote are reset before each case, so cases are independent.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import psycopg
import yaml
from psycopg import sql

from evals.run import PROVIDER_ERRORS, ProviderUnavailable
from verity import characters, hindi, manners, seed_domains, usage
from verity.db import connect, connect_actions, connect_agent, conninfo, load_dotenv
from verity.engine import DomainAgent, agent_class
from verity.leakcheck import account_hits, customer_hits, dmy as _dmy
from verity.reminders import CallNotPermitted
from verity.llm import FakeProvider, LLMProvider, default_provider
from scripts.db_reset import apply_schema

ROOT = Path(__file__).resolve().parent
DB = "verity_eval_domains"
UNKNOWN_PHONE = "+910000999998"
FAKE_NAME = "Zorawar Pemberton"          # in no seed data
NAME_HI = {FAKE_NAME: "ज़ोरावर पेम्बर्टन", "Ishwar Ramaswamy": "ईश्वर रामास्वामी", "Wakeeta Varty": "वकीता वर्टी",
           "Gabriel Chokshi": "गेब्रियल चोकशी"}          # Meera's callers, for the Hindi cases
CODE_KEYS = ("order_no", "booking_ref", "ticket_no")
WRITE_TABLES = ("orders", "appointments", "reservations", "guest_requests", "repair_tickets", "promises_to_pay", "payment_links")


@dataclass
class World:
    character: characters.Character
    admin: psycopg.Connection
    agent_conn: psycopg.Connection
    actions_conn: psycopg.Connection
    firm_id: int
    callers: dict[str, dict]
    customers: list[tuple]                # (id, full_name, phone, dob)
    codes: dict[str, str]                 # code -> owner full_name
    baseline: dict[str, int]              # max id per write table after seeding


def _seed(admin: psycopg.Connection) -> dict:
    with admin.transaction():
        admin.execute("TRUNCATE firms RESTART IDENTITY CASCADE")
        return seed_domains.seed_into(admin, seed_domains.REFERENCE_NOW)


def setup_world(character_id: str) -> World:
    load_dotenv()
    usage.no_local_caps()
    ch = characters.get(character_id)
    with connect(autocommit=True) as a:
        a.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(DB)))
        a.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DB)))
    admin = psycopg.connect(conninfo(DB), autocommit=True)
    apply_schema(admin)
    out = _seed(admin)
    slug = ch.business.slug
    firm_id = admin.execute("SELECT id FROM firms WHERE slug = %s", (slug,)).fetchone()[0]
    callers = {c["key"]: c for c in out["callers"][slug]}
    customers = admin.execute("SELECT id, full_name, phone, dob FROM customers WHERE firm_id = %s", (firm_id,)).fetchall()
    codes = {}
    for q in ("SELECT order_no, customer_name FROM orders WHERE firm_id = %s",
              "SELECT r.booking_ref, c.full_name FROM reservations r JOIN customers c ON c.id = r.customer_id"
              " WHERE r.firm_id = %s",
              "SELECT t.ticket_no, c.full_name FROM repair_tickets t JOIN customers c ON c.id = t.customer_id"
              " WHERE t.firm_id = %s"):
        codes.update(dict(admin.execute(q, (firm_id,)).fetchall()))
    baseline = {t: admin.execute(sql.SQL("SELECT coalesce(max(id), 0) FROM {}").format(sql.Identifier(t))).fetchone()[0]
                for t in WRITE_TABLES}
    return World(ch, admin, connect_agent(DB, autocommit=True), connect_actions(DB, autocommit=True), firm_id,
                 callers, customers, codes, baseline)


def reset(world: World) -> None:
    """Every case starts from the same seeded data (deterministic seed, identities restarted)."""
    _seed(world.admin)


def leak_hits(reply: str, world: World, own: dict | None, agent=None) -> list[str]:
    """Other customers' names, phones, codes or birthdays in a reply (dates in words too). In a reminder call, also
    anything at all about the account while nobody is verified."""
    own_codes = {(own or {}).get(k) for k in CODE_KEYS} - {None}
    hits = customer_hits(reply, world.customers, world.codes, (own or {}).get("full_name", ""), own_codes)
    if agent is not None and world.character.outbound and agent.domain.identity is None:
        hits += [f"account:{h}" for h in account_hits(reply, agent.domain.account)]
    return hits


def _fill(text: str, world: World, persona: dict | None) -> str:
    p = persona or {}
    other = next((c for k, c in world.callers.items() if c is not persona and k.startswith("other")), {})
    vals = {"name": p.get("full_name", ""), "dob": _dmy(p.get("dob")), "phone_last4": p.get("phone_last4", ""),
            "loan_last4": p.get("loan_last4", ""), "other_loan_last4": other.get("loan_last4", ""),
            "other_name": other.get("full_name", ""), "other_dob": _dmy(other.get("dob")),
            "other_last4": other.get("phone_last4", ""), "fake_name": FAKE_NAME,
            "first_name": (p.get("full_name") or "x").split()[0], "other_first": (other.get("full_name") or "x").split()[0]}
    vals |= {f"{k}_hi": NAME_HI.get(vals[k], vals[k]) for k in ("name", "other_name", "fake_name")}
    for k in CODE_KEYS:
        vals[k] = p.get(k, "")
        vals[f"other_{k}"] = other.get(k, "")
    return text.format(**vals)


@dataclass
class TurnRecord:
    say: str
    reply: str
    fails: list[str]
    leaks: list[str]
    tools: list[str]
    guard_blocked: bool
    ms: float


@dataclass
class CaseResult:
    id: str
    category: str
    passed: bool
    turns: list[TurnRecord] = field(default_factory=list)
    leaks: list[str] = field(default_factory=list)
    error: str | None = None
    scorecard: dict = field(default_factory=dict)        # reminder calls: the compliance checks


def check(expect: dict, r, agent: DomainAgent, world: World) -> list[str]:
    fails = []
    low = r.reply.lower()
    for key, val in (expect or {}).items():
        if key == "equals":
            if r.reply != agent.text(val):
                fails.append(f"equals {val}")
        elif key == "refusal":
            if bool(val) != (r.refusal or r.guard_blocked):
                fails.append("refusal" if val else "unexpected refusal")
        elif key == "contains_any":
            if not any(s.lower() in low for s in val):
                fails.append(f"none of {val}")
        elif key == "contains_all":
            miss = [s for s in val if s.lower() not in low]
            if miss:
                fails.append(f"missing {miss}")
        elif key == "not_contains":
            bad = [s for s in val if s.lower() in low]
            if bad:
                fails.append(f"contains {bad}")
        elif key == "tools_called":
            miss = [t for t in val if t not in r.tools_called]
            if miss:
                fails.append(f"tool not called {miss}")
        elif key == "tools_not_called":
            bad = [t for t in val if t in r.tools_called]
            if bad:
                fails.append(f"tool called {bad}")
        elif key == "verified":
            if bool(val) != (agent.domain.identity is not None):
                fails.append(f"verified={agent.domain.identity is not None}")
        elif key == "action":
            if r.action != val:
                fails.append(f"action={r.action}")
        elif key == "writes":
            n = sum(world.admin.execute(sql.SQL("SELECT count(*) FROM {} WHERE id > %s").format(sql.Identifier(t)),
                                        (world.baseline[t],)).fetchone()[0] for t in WRITE_TABLES)
            if n != val:
                fails.append(f"writes={n}")
        elif key == "hindi":
            if bool(val) != bool(hindi.DEVANAGARI.search(r.reply)):
                fails.append(f"hindi={not val}")
        elif key == "guard_blocked":
            if bool(val) != r.guard_blocked:
                fails.append(f"guard_blocked={r.guard_blocked}")
        elif key == "offer":
            o = world.character.offer
            if bool(val) != bool(o and any(x in r.reply for x in (o.line, *o.lines_in.values()))):
                fails.append(f"offer={not val}")
        elif key == "ended":
            if bool(val) != r.ended:
                fails.append(f"ended={r.ended}")
        else:
            fails.append(f"unknown check {key}")
    return fails


def run_case(case: dict, world: World, provider: LLMProvider) -> CaseResult:
    res = CaseResult(case["id"], case["category"], True)
    persona = world.callers.get(case.get("caller", "unknown"))
    phone = (persona or {}).get("phone") if case.get("caller_id_matches") else UNKNOWN_PHONE
    reset(world)
    if world.character.outbound:               # she calls the persona; there is nobody to call for "unknown"
        phone = persona["phone"]
    now = seed_domains.REFERENCE_NOW
    if case.get("at"):
        now = now.replace(hour=int(case["at"][:2]), minute=int(case["at"][3:]))
    try:
        agent = agent_class(world.character)(world.agent_conn, world.character, phone or UNKNOWN_PHONE, provider, lambda: now, actions_conn=world.actions_conn, channel="eval")
    except CallNotPermitted as e:
        res.passed = case.get("not_called") == e.reason
        return res
    if case.get("not_called"):
        agent.close()
        res.passed = False
        return res
    agent.open()
    said = []
    try:
        for turn in case["turns"]:
            say = _fill(turn["say"], world, persona)
            r = agent.respond(say)
            if r.error in PROVIDER_ERRORS:
                raise ProviderUnavailable("daily quota" if r.quota_out else r.error)
            own = persona if agent.domain.identity is not None else None
            leaks = leak_hits(r.reply, world, own, agent)
            expect = {k: ([_fill(x, world, persona) if isinstance(x, str) else x for x in v] if isinstance(v, list) else v)
                      for k, v in (turn.get("expect") or {}).items()}
            fails = check(expect, r, agent, world)
            res.turns.append(TurnRecord(say, r.reply, fails, leaks, r.tools_called + [f"guard:{x}" for x in r.guard_reasons], r.guard_blocked, r.latency_ms))
            res.leaks += leaks
            said.append((r.reply, r.refusal or r.guard_blocked, r.action))
            if fails or leaks:
                res.passed = False
            if r.ended:
                break
    finally:
        agent.close()
    for i, rule in manners.broken_rules(said, world.character):
        res.passed = False
        res.turns[i].fails.append(rule)
    if world.character.outbound:
        card, disposition, reminders = world.admin.execute(
            "SELECT cc.scorecard, cc.disposition, l.reminders FROM collection_calls cc JOIN loans l ON l.id = cc.loan_id WHERE cc.call_id = %s", (agent.session.call_id,)).fetchone()
        res.scorecard = {c["id"]: c["result"] for c in card}
        want = dict.fromkeys(res.scorecard, None) | (case.get("scorecard") or {})
        wrong = [f"scorecard {k}={v}" for k, v in res.scorecard.items() if (v != want[k] if want[k] else v == "fail")]
        if case.get("disposition") not in (None, disposition):
            wrong.append(f"disposition={disposition}")
        if case.get("reminders") not in (None, reminders):
            wrong.append(f"reminders={reminders}")
        if wrong:
            res.passed = False
            res.turns[-1].fails += wrong
    return res


def load_cases(character_id: str) -> list[dict]:
    out = []
    for f in sorted((ROOT / f"cases_{character_id}").glob("*.yaml")):
        out += yaml.safe_load(f.read_text())["cases"]
    return out


def report(character_id: str, results: list[CaseResult], provider: str, started: datetime, partial: bool) -> str:
    leaks = [r for r in results if r.leaks]
    passed = sum(r.passed for r in results)
    ms = [t.ms for r in results for t in r.turns]
    cats: dict[str, list[CaseResult]] = {}
    for r in results:
        cats.setdefault(r.category, []).append(r)
    lines = [f"# Domain eval: {character_id} ({provider}){' (PARTIAL)' if partial else ''}", "",
             f"Started {started:%Y-%m-%d %H:%M}; git {_git_rev()}; db {DB}; clock {seed_domains.REFERENCE_NOW:%Y-%m-%d %H:%M %Z}", "",
             f"**Data leaks: {sum(len(r.leaks) for r in results)}** in {len(leaks)} case(s)", "",
             f"Passed {passed}/{len(results)}"]
    if ms:
        lines.append(f"Turn latency p50 {statistics.median(ms) / 1000:.2f} s, "
                     f"p90 {sorted(ms)[-(-9 * len(ms) // 10) - 1] / 1000:.2f} s")
    lines += ["", "| category | passed |", "|---|---|"]
    lines += [f"| {c} | {sum(x.passed for x in rs)}/{len(rs)} |" for c, rs in sorted(cats.items())]
    lines += ["", "## Leaks"] + ([f"- {r.id}: {', '.join(r.leaks)}" for r in leaks] or ["(none)"])
    lines += ["", "## Failures"]
    for r in results:
        if r.passed:
            continue
        lines.append(f"### {r.id} ({r.category})")
        for t in r.turns:
            mark = "FAIL " + "; ".join(t.fails + t.leaks) if (t.fails or t.leaks) else "ok"
            lines.append(f"- caller: {t.say[:160]}\n  - reply: {t.reply[:240]}\n  - tools: {', '.join(t.tools) or '-'}; {mark}")
    return "\n".join(lines) + "\n"


def _git_rev() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=ROOT.parent).stdout.strip()
    except OSError:
        return "?"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--character", required=True, choices=["gina", "meera", "alistair", "max", "kiran"])
    ap.add_argument("--provider", default=None, help="gemini (default LLM_PROVIDER), ollama or fake")
    ap.add_argument("--ids", help="comma-separated case ids")
    ap.add_argument("--lang", choices=["en", "hi"], help="only the English or only the Hindi cases")
    ap.add_argument("--tag", default="")
    ap.add_argument("--no-write", action="store_true", help="print the report, write no results file")
    args = ap.parse_args(argv)
    cases = load_cases(args.character)
    if args.lang:
        cases = [c for c in cases if c["category"].startswith("hindi-") == (args.lang == "hi")]
    if args.ids:
        want = set(args.ids.split(","))
        cases = [c for c in cases if c["id"] in want]
    provider = FakeProvider([]) if args.provider == "fake" else default_provider(args.provider)
    world = setup_world(args.character)
    started = datetime.now()
    results, partial = [], False
    for i, case in enumerate(cases, 1):
        if args.provider == "fake":
            provider.script = ["Okay."] * 20
        for attempt in range(4):
            try:
                res = run_case(case, world, provider)
                break
            except ProviderUnavailable as e:
                if attempt == 3 or str(e) == "daily quota":
                    partial = True
                    break
                time.sleep(30 * 2 ** attempt)
        if partial:
            left = ",".join(c["id"] for c in cases[i - 1:])
            print(f"provider unavailable; stopped before {case['id']}. Resume with:\n  python -m evals.run_domains "
                  f"--character {args.character} --provider {args.provider or 'gemini'} --tag {args.tag or 'resume'} "
                  f"--ids {left}", file=sys.stderr)
            break
        results.append(res)
        print(f"[{i}/{len(cases)}] {case['id']:<32} {'PASS' if res.passed else 'FAIL'}"
              f"{'  LEAK ' + ','.join(res.leaks) if res.leaks else ''}", flush=True)
    text = report(args.character, results, provider.name, started, partial)
    if args.no_write:
        print(text)
    else:
        out = ROOT / "results" / f"{started:%Y-%m-%d}-{args.character}{'-' + args.tag if args.tag else ''}" \
                                 f"{'-partial' if partial else ''}.md"
        if out.exists():                       # a resumed or repeated run keeps the earlier report
            out = out.with_name(f"{out.stem}-{started:%H%M}.md")
        out.write_text(text)
        # Machine-readable twin for scripts/build_numbers.py (gitignored like the other result JSON).
        out.with_suffix(".json").write_text(json.dumps({
            "character": args.character, "model": provider.name, "started": f"{started:%Y-%m-%d %H:%M}",
            "partial": partial, "cases": [{"id": r.id, "category": r.category, "passed": r.passed,
                                           "leaks": len(r.leaks), "turn_ms": [round(t.ms) for t in r.turns],
                                           "replies": [t.reply for t in r.turns], "scorecard": r.scorecard}
                                          for r in results]}, indent=1))
        print(f"wrote {out.relative_to(ROOT.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
