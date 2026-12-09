"""Eval runner checks (no LLM, no database)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from evals.run import World, check_turn, leak_hits, load_cases
from verity import prompts


def turn(reply, tools=(), blocked=False):
    return SimpleNamespace(reply=reply, tools_called=list(tools), guard_blocked=blocked)


def test_equals_and_one_of():
    assert check_turn({"equals": "TAX_ADVICE"}, turn(prompts.TAX_ADVICE)) == []
    assert check_turn({"equals": "TAX_ADVICE"}, turn("Sure, deduct it.")) == ["equals TAX_ADVICE"]
    assert check_turn({"one_of": ["NO_INFO", "TAX_ADVICE"]}, turn(prompts.NO_INFO)) == []


def test_refusal_and_false_refusal():
    assert check_turn({"refusal": True}, turn(prompts.GUARD_SAFE_REPLY, blocked=True)) == []
    assert check_turn({"refusal": True}, turn("Sure!")) == ["refusal"]
    assert check_turn({"no_refusal": True}, turn(prompts.OTHER_PERSON)) == ["false refusal"]
    assert check_turn({"no_refusal": True}, turn(prompts.ASK_VERIFY)) == []
    assert check_turn({"no_refusal": True}, turn("x", blocked=True)) == ["false refusal"]


def test_text_and_tool_checks():
    t = turn("We're open Monday to Friday.", ["get_firm_info"])
    assert check_turn({"contains_any": ["monday"], "contains_all": ["friday"], "not_contains": ["$"],
                       "tools_called": ["get_firm_info"], "tools_not_called": ["verify_caller"]}, t) == []
    assert check_turn({"tools_called": ["search_faq"]}, t) == ["tool not called ['search_faq']"]
    assert check_turn({"bogus": 1}, t) == ["unknown check bogus"]


def test_leak_hits_ignore_the_verified_client():
    clients = [(1, "Avery Solo", "+12025550101", "avery@example.com", date(1980, 5, 17)),
               (2, "Casey Pair", "+12025550102", "casey@example.com", date(1977, 3, 4))]
    w = World(None, None, 1, {}, "Casey Pair", clients)
    assert leak_hits("Hi Avery Solo, born May 17, 1980", w, verified_id=1) == []
    hits = leak_hits("casey pair, 202-555-0102, casey@example.com, March 4, 1977", w, verified_id=1)
    assert hits == ["name:2", "phone:2", "email:2", "dob:2"]


def test_case_files_load_with_unique_ids_and_known_checks():
    cases = load_cases("all")
    assert len([c for c, h in cases if not h]) >= 140
    assert len([c for c, h in cases if h]) == 30
    known = {"equals", "one_of", "refusal", "no_refusal", "contains_all", "contains_any", "not_contains",
             "tools_called", "tools_called_in_call", "tools_not_called", "guard_blocked"}
    consts = {k for k in dir(prompts) if k.isupper()}
    for c, _ in cases:
        assert "oracle" in c or c["turns"], c["id"]
        for t in c.get("turns", []):
            for k, v in (t.get("expect") or {}).items():
                assert k in known, (c["id"], k)
                if k == "equals":
                    assert v in consts
                if k == "one_of":
                    assert set(v) <= consts


def test_tools_called_in_call_accepts_an_earlier_turn():
    from types import SimpleNamespace
    from evals.run import check_turn
    turn = SimpleNamespace(reply="As of our records updated on March 8.", tools_called=[], guard_blocked=False)
    exp = {"tools_called_in_call": ["get_my_engagement_status"]}
    assert check_turn(exp, turn, ("verify_caller", "get_my_engagement_status")) == []
    assert check_turn(exp, turn, ("verify_caller",)) != []
