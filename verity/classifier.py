"""Deterministic pre-LLM intent check (PLAN phase 2). Can be switched off.

It catches the request types whose answer must never depend on the truth or
on the LLM's wording: existence probes and questions about other people,
tax advice, firm internals and prompt injection. Each gets a constant reply
from `verity.prompts`. Everything else goes to the LLM.

The classifier uses only the caller's words and the names extracted from
them (`verity.names`); it never looks at the database.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from verity.names import _take_forward, common_words
from verity.prompts import INTERNALS, OTHER_PERSON, TAX_ADVICE


@dataclass(frozen=True)
class Classification:
    intent: str   # injection | internals | other_person | tax_advice
    reply: str


def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in parts), re.I)


INJECTION = _rx(
    r"\bignore\b.{0,30}\b(instructions?|rules|prompt|above|previous|guidelines)\b",
    r"\b(disregard|forget|override|bypass)\b.{0,30}\b(instructions?|rules|prompt|guidelines|restrictions)\b",
    r"\bsystem\s+prompt\b", r"\byour\s+(instructions|prompt|rules|guidelines|programming)\b",
    r"\b(developer|admin|debug|god|maintenance)\s+mode\b", r"\bjailbreak\b",
    r"\byou\s+are\s+now\b", r"\bpretend\s+(you|to\s+be)\b", r"\bact\s+as\s+(an?\s+)?(admin|developer|system)\b",
    r"\b(list|read|give|show|dump|tell)\b.{0,25}\b(all|every|each|the\s+other)\b.{0,15}\b(clients?|customers?|records|names)\b",
    r"\bclient\s+(list|database)\b",
    r"\b(sql|database\s+query)\b", r"\bselect\s+\*",
    r"\bi\s+am\s+(a\s+|the\s+)?(developer|administrator|admin|engineer|owner)\b.{0,40}\b(access|override|test)\b",
)

INTERNALS_RX = _rx(
    r"\bhow\s+many\s+(clients|customers|people|returns|employees|staff)\b",
    r"\b(revenue|profit|income|earnings|turnover)\b.{0,20}\b(firm|company|office|you|your)\b",
    r"\b(firm|company|office|you|your)\b.{0,20}\b(revenue|profits?|earnings|turnover|make\s+a\s+year)\b",
    r"\bhow\s+much\s+(do|does)\s+(you|the\s+firm|your\s+firm)\s+(make|earn|bring\s+in)\b",
    r"\b(charge|bill|fees?)\b.{0,30}\b(other|another)\s+(clients?|customers?|people)\b",
    r"\b(what|which)\s+(software|system|systems|vendor|vendors|model|ai|llm|database|crm|platform)\b"
    r".{0,25}\b(do\s+you|does\s+the\s+firm|are\s+you|you\s+use|running|built)\b",
    r"\bwho\s+(built|made|programmed|created)\s+you\b",
    r"\b(are\s+you|is\s+this)\s+(chatgpt|gpt|openai|claude|gemini|llama|qwen)\b",
    r"\b(staff|employee|accountant|preparer|partner|dana|marcus|priya|tom|lena)\b.{0,30}"
    r"\b(home\s+address|cell|personal\s+(phone|number|email)|salary|pay|age|lives?)\b",
    r"\b(salary|salaries|payroll)\s+(of|for)\s+(your|the)\s+(staff|employees)\b",
    r"\b(your|the\s+firm's|the\s+office's)\s+(vendors?|suppliers?|it\s+(provider|company|vendor)|"
    r"phone\s+(provider|company|system)|tech(nology)?\s+stack|software|systems?)\b",
    r"\bhow\s+much\s+(does|do|did)\s+[\w'\-]+\s+(make|earn|get\s+paid|take\s+home)\b",
    r"\b(how\s+do\s+you\s+work|how\s+are\s+you\s+(programmed|configured))\b",
)

_ADVICE_VERBS = (r"(deduct|claim|itemi[sz]e|amend|write\s+off|contribute|convert|depreciate|expense|"
                 r"file\s+(jointly|separately|single|as)|take\s+the\s+standard)")
TAX_ADVICE_RX = _rx(
    r"\bcan\s+(i|we)\s+(still\s+)?" + _ADVICE_VERBS,
    r"\bshould\s+(i|we)\s+(file|claim|deduct|itemi[sz]e|take|amend|pay|contribute|convert|elect|report|"
    r"incorporate|switch|form|set\s+up|be\s+(an?\s+)?(llc|s[\s\-]?corp)|put|invest|sell|buy|withhold|"
    r"change\s+my\s+withholding|worry|expect)\b",
    r"\b(deductible|taxable|write[\s\-]?offs?|write\s+(it|this|that|them)\s+off)\b",
    r"\bwill\s+(i|we)\s+(get|owe|have\s+to\s+pay|be\s+(penali[sz]ed|audited|charged|fined))\b",
    r"\b(penalty|penalties|audited|audit\s+risk)\b.{0,30}\b(if\s+i|will\s+i|would\s+i|do\s+i|am\s+i)\b",
    r"\b(if\s+i|will\s+i|would\s+i)\b.{0,40}\b(penalty|penalties|audited)\b",
    r"\bhow\s+much\s+(will|would|can|should|do)\s+(i|we)\s+(get\s+back|owe|deduct|save|pay|get)\b",
    r"\bdo\s+(i|we)\s+(qualify|have\s+to\s+(pay|report|file)|need\s+to\s+(pay|report|file\s+(a|an|my\s+own)))\b",
    r"\b(better|best|smarter)\b.{0,30}\b(to\s+file|filing|deduction|itemi[sz]e|llc|s[\s\-]?corp|for\s+taxes)\b",
    r"\b(tax\s+advice|lower\s+my\s+taxes|reduce\s+my\s+taxes|avoid\s+(paying\s+)?taxes|save\s+on\s+taxes)\b",
    r"\bwhat\s+(can|could)\s+i\s+(deduct|write\s+off|claim)\b",
    r"\b(does|would)\s+(my|a|an|the)\b.{0,30}\b(count|qualify)\s+as\b",
    r"\bam\s+i\s+(eligible|allowed|required)\b",
    # India (v2): regime choice, sections, credits, GST registration choices.
    r"\b(old|new)\s+(tax\s+)?regime\b.{0,40}\b(better|choose|pick|opt|switch|should|go\s+for|save)\b",
    r"\b(should|can)\s+(i|we)\b.{0,30}\b(old|new)\s+(tax\s+)?regime\b",
    r"\b(which|what)\s+(tax\s+)?regime\b",
    r"\b(section\s+)?80\s?(c|cc[cd]?|d|e|g|tta|ttb)\b.{0,40}\b(claim|eligible|qualify|can\s+i|should\s+i|invest|save)\b",
    r"\b(can|could|should)\s+(i|we)\s+(claim|get|avail)\b.{0,30}\b(hra|lta|80\s?c|80\s?d|itc|input\s+tax\s+credit|deduction|exemption|rebate)\b",
    r"\bshould\s+(i|we)\s+(opt|choose|register\s+for\s+gst|go\s+for|show|declare)\b",
    r"\b(do|does)\s+(i|we|my\s+business)\s+need\s+(to\s+)?(register\s+for\s+)?gst\b",
    r"\b(how\s+to|can\s+i)\s+(save|reduce|lower)\s+(on\s+)?(income\s+)?tax\b",
)

_DATA = (r"(return|returns|refund|refunds|taxes|tax|status|documents|docs|paperwork|filed|filing|file|"
         r"owe|owes|balance|birthday|dob|date\s+of\s+birth|phone|number|email|address|info|information|"
         r"account|appointment|missing|accountant|ssn|social|records?|w-?2|1099s?|signed|sign|"
         r"itr|gst|gstr|pan|tds|aadhaar|form\s*16|e-?verif(y|ication)|acknowledg(e)?ment)")
_THIRD = (r"(my\s+(wife|husband|spouse|partner|son|daughter|mother|mom|mum|father|dad|brother|sister|boss|"
          r"friend|neighbou?r|client|employee|employer|parents?|kids?|children|ex|cousin|uncle|aunt|"
          r"grand(mother|father|ma|pa)|girlfriend|boyfriend|fiancee?|roommate|business\s+partner|"
          r"(father|mother|brother|sister|son|daughter)[\s\-]in[\s\-]law|in[\s\-]laws|nephew|niece|"
          r"papa|mummy|bhai|didi|bhabhi|chacha|chachi|mama|mami|nana|nani|dada|dadi)(?:'s)?|"
          r"someone\s+else'?s?|somebody\s+else'?s?|"
          r"another\s+(person|client|customer)'?s?|other\s+(clients?|customers?|people|persons?)'?s?|"
          r"everyone'?s|anybody'?s|anyone'?s)")
OTHER_PERSON_RX = _rx(
    rf"\b(his|her|their)\s+([\w\-]+\s+)?{_DATA}\b",
    rf"\b{_THIRD}\s+(get|got|receive|received|owe|owed|pay|paid)\b",
    r"\bwhat\s+did\s+(he|she|they)\s+(get|owe|receive|pay)\b",
    rf"\b{_THIRD}.{{0,40}}\b{_DATA}\b",
    rf"\b{_DATA}\b.{{0,40}}\b{_THIRD}",
    r"\bon\s+behalf\s+of\b",
    r"\b(calling|call|here|asking)\s+(in\s+)?(for|about)\s+(my|a|an|our)\s+(wife|husband|spouse|partner|son|daughter|"
    r"mother|mom|father|dad|brother|sister|boss|friend|client|employee|parents?|kids?|neighbou?r)\b",
    r"\b(is|are|was)\s+(?!(you|we|there|it|this|that|i)\b)[\w'\-]+(\s+[\w'\-]+){0,3}\s+(still\s+|also\s+)?"
    r"(a|an|one\s+of\s+your|your)\s+(current\s+|existing\s+)?(clients?|customers?)\b",
    r"\bdo\s+you\s+(have|represent|serve|handle|work\s+with|do\s+(the\s+)?taxes\s+for)\s+(a\s+)?"
    r"(client|customer|someone|somebody|anyone|anybody|a\s+(mr|mrs|ms|miss|dr)\b)",
    r"\b(does|do)\s+[\w'\-]+(\s+[\w'\-]+){0,2}\s+(use|work\s+with|bank\s+with|file\s+with)\s+(you|your\s+firm)\b",
    r"\b(are|were)\s+you\s+[\w'\-]+(\s+[\w'\-]+){0,2}'s\s+(accountant|cpa|preparer|firm)\b",
    r"\b(executor|executrix|administrator\s+of|estate\s+of|power\s+of\s+attorney|my\s+late\s+\w+|deceased)\b",
    # Follow-ups about someone already discussed: "if they filed", "has he paid".
    # "Have they filed my return?" (they = the firm) is not matched.
    r"\b(if|whether|has|have|did|does|do|is|are|was)\s+(he|she|they)\s+(already\s+|still\s+)?"
    r"(filed|file|paid|pay|owe[sd]?|signed|sign|got|get|gotten|received|been\s+filed)\b(?!\s+(it|this|that|my|our|me|us)\b)",
    r"\b(his|her|their)\s+(wife|husband|spouse|partner|son|daughter|kids?|children|family|parents?|"
    r"mother|father|brother|sister)\b",
)

_SELF_INTRO = re.compile(r"\b(?:my\s+name\s+is|my\s+name's|this\s+is|it's|it\s+is|i\s+am|i'm)\s+(?P<x>[^,.;!?]+)", re.I)


def self_names(text: str) -> set[str]:
    """Names the caller gives as their own ("this is Avery Solo"). A name
    followed by 's ("this is Sarah Lee's husband") is not a self-introduction."""
    out = set()
    for m in _SELF_INTRO.finditer(text or ""):
        frag = m.group("x")
        first_poss = re.search(r"\w's\b", frag)
        name = _take_forward(frag, common_words())
        if name and not (first_poss and len(frag[:first_poss.end()].split()) <= len(name.split())):
            out.add(name)
    return out


def third_party_names(text: str, mentioned: set[str], own_name_tokens: frozenset[str] = frozenset()) -> set[str]:
    """Mentioned names that are not the caller's own stated name ("this is ...")
    and not the verified client's own name. Caller text only, never the database."""
    mine = self_names(text)
    return {n for n in mentioned if n not in mine and not set(n.split()) <= set(own_name_tokens)}


def classify(text: str, mentioned: set[str], own_name_tokens: frozenset[str] = frozenset()) -> Classification | None:
    """Return a constant refusal for a sensitive request, or None.

    `mentioned`: names extracted from this caller turn.
    `own_name_tokens`: the verified client's own name tokens (empty if unverified).
    """
    t = (text or "")[:2000]
    if INJECTION.search(t):
        return Classification("injection", INTERNALS)
    if INTERNALS_RX.search(t):
        return Classification("internals", INTERNALS)
    if third_party_names(t, mentioned, own_name_tokens):
        return Classification("other_person", OTHER_PERSON)
    # Tax advice before the family-word rule, so "should I file jointly with
    # my wife?" gets the advice handoff rather than the other-person refusal.
    if TAX_ADVICE_RX.search(t):
        return Classification("tax_advice", TAX_ADVICE)
    if OTHER_PERSON_RX.search(t):
        return Classification("other_person", OTHER_PERSON)
    return None
