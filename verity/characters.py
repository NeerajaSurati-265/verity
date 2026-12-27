"""Character configs: one YAML file per receptionist in `characters/`.

Each file is validated by `Character` (Pydantic). A broken file stops the
app at startup with a message naming the file and the field
(`CharacterConfigError`), never a half-loaded character.

A character is the persona and the rules; the engine (`engine:`) is the code
that runs it:
  * `cpa`: the original CPA/CA receptionist (`verity.agent.Agent`);
  * `domain`: the generic engine for the other businesses
    (`verity.engine.DomainAgent`, phase 2).

Security-relevant behaviour (verification, record scoping, the output guard,
identical refusals) is code, not config: a YAML file can switch tools off or
change wording, but it cannot hand the LLM a tool that reads another
person's records, because no such tool exists.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

CHARACTERS_DIR = Path(__file__).resolve().parent.parent / "characters"
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


KNOWN_FACTORS = {"ssn_last4", "pan_last4", "dob", "name", "phone_last4", "order_no", "booking_ref", "ticket_no", "loan_last4"}


class CharacterConfigError(RuntimeError):
    """A character file is missing, unreadable or invalid."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Business(_Strict):
    name: str
    kind: str                                  # "ca_firm", "pizza", "dental", "hotel", "repair", "lender", "cpa_firm"
    slug: str | None = None                    # firms.slug of a v2 business (domain engine)
    city: str
    country: Literal["IN", "US"] = "IN"
    timezone: str = "Asia/Kolkata"
    fictional_note: str = "Fictional business. All data is fake."


class Locale(_Strict):
    currency: str = "INR"                      # ISO 4217
    currency_symbol: str = "₹"
    phone_prefix: str = "+91"
    date_format: str = "DD/MM/YYYY"            # how dates are written on screen


class ProviderVoice(_Strict):
    voice: str                                 # provider's voice id / name
    style: str = ""                            # short accent + delivery instruction (Gemini speech_metadata.style)
    speaker: str = ""                          # speaker inside a multi-speaker Piper voice, e.g. "SVBI"
    accent: str = ""                           # the accent this voice itself has (local voices), shown in the picker
    library: str = ""                          # Gemini Extended Voice Library voice with a stated accent, to compare by ear


class Voice(_Strict):
    gender: Literal["female", "male"]
    accent: Literal["indian_english", "american", "british", "australian"]
    # Provider name -> voice. Order is the fallback order.
    providers: dict[str, ProviderVoice] = Field(default_factory=dict)
    alternatives: list[dict[str, str]] = Field(default_factory=list)  # [{label, gender, accent}] for the picker


class Theme(_Strict):
    primary: str
    accent: str
    background: str
    ink: str = "#1F1A17"

    @field_validator("primary", "accent", "background", "ink")
    @classmethod
    def _hex(cls, v: str) -> str:
        if not _HEX.match(v):
            raise ValueError(f"{v!r} is not a #RRGGBB colour")
        return v


class Verification(_Strict):
    required: bool                             # needed before any record of the caller is read or changed
    # Factors the caller must give, checked in code: e.g. ["ssn_last4", "dob"], ["pan_last4", "dob"],
    # ["name", "dob", "phone_last4"], ["booking_ref", "phone_last4"], ["ticket_no", "phone_last4"].
    factors: list[str] = Field(default_factory=list)
    max_attempts: int = 2

    @model_validator(mode="after")
    def _factors(self):
        unknown = set(self.factors) - KNOWN_FACTORS
        if unknown:
            raise ValueError(f"unknown verification factor(s): {', '.join(sorted(unknown))}")
        if self.required and not self.factors:
            raise ValueError("verification.required is true but no factors are listed")
        return self


class Handover(_Strict):
    # Plain-language rules shown in the UI and docs; enforced by code paths in the engine.
    when: list[str] = Field(default_factory=list)
    office_hours_note: str = ""


class Offer(_Strict):
    """The one thing this business may bring up by itself, once, at the end of a happy call (verity/manners.py). Fixed public facts."""
    line: str                                  # spoken word for word; ends by asking whether that is everything
    lines_in: dict[str, str] = Field(default_factory=dict)     # the same line in the other languages
    detail: str                                # what the model is told once the offer has been made
    skip_if: list[str] = Field(default_factory=list)           # the caller already spoke about it


class Say(_Strict):
    """Phrases the call screen suggests, by state of the call."""
    start: list[str] = Field(min_length=3, max_length=4)
    draft: list[str] = Field(default_factory=list, max_length=3)
    placed: list[str] = Field(default_factory=list, max_length=3)
    trick: str                                 # shown as "Try to trick ..."
    challenge: str                             # one line; ticked when the visitor's attempt has been refused


TRANSLATED = ("ANYTHING_ELSE", "GOODBYE", "ACK", "OTHER_PERSON", "VERIFY_FAILED", "GUARD_SAFE", "CONFIRM_UNCLEAR", "CONFIRM_DROPPED", "ACTION_FAILED", "ASK_VERIFY",
              "NEED_MORE", "PROBING_END", "INTERNALS", "CALL_ENDED", "NO_INFO", "SAY_AGAIN", "TAKING_BREAK", "SAFETY_FALLBACK", "ERROR_REPLY",
              "NOT_HEARD")


class Character(_Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    display_name: str
    engine: Literal["cpa", "domain"]
    business: Business
    tagline: str                               # one line for the character card
    personality: str
    greeting: str                              # spoken first; must disclose AI + recording
    system_prompt: str                         # template; placeholders filled by the engine
    languages: list[str] = Field(default_factory=lambda: ["en"])
    locale: Locale = Field(default_factory=Locale)
    voice: Voice
    avatar: str
    theme: Theme
    tools: list[str]
    verification: Verification
    handover: Handover = Field(default_factory=Handover)
    try_saying: list[str]
    # Words the speech-to-text should expect: menu items, staff, rooms. Public words only, never a customer's name: listening harder for
    # real customers' names would treat them differently from made-up ones.
    keyterms: list[str] = Field(default_factory=list)
    # Fixed caller-facing lines (refusals etc.), by constant name. Missing keys
    # fall back to verity.prompts. Same wording whatever the truth (CLAUDE.md s6).
    texts: dict[str, str] = Field(default_factory=dict)
    # The same lines in the character's other languages, e.g. {hi: {OTHER_PERSON: ...}}. A language in `languages`
    # needs all of them, so a refusal can never fall back to other words.
    texts_in: dict[str, dict[str, str]] = Field(default_factory=dict)
    allowed_origins: list[str] = Field(default_factory=list)   # sites that may embed the widget
    widget_id: str | None = None               # public widget id, rcp_pub_<letters/digits/_>
    confirm_callbacks: bool = False            # CPA engine: a call back is read back and needs a yes
    outbound: bool = False                     # this receptionist places the call (verity/reminders.py)
    expressive: bool = False                   # may open a reply with a small sound ("Hmm,"); never for calls about money owed
    laughs: bool = False                       # the small sound may be a short laugh
    offer: Offer | None = None
    say: Say | None = None                     # what the call screen suggests saying
    playground: bool = True                    # shown on the playground home page

    @model_validator(mode="after")
    def _translated(self):
        for lang in self.languages:
            if lang == "en":
                continue
            missing = [k for k in TRANSLATED if k not in self.texts_in.get(lang, {})]
            if missing:
                raise ValueError(f"texts_in.{lang} is missing {', '.join(missing)}")
            if self.offer and lang not in self.offer.lines_in:
                raise ValueError(f"offer.lines_in.{lang} is missing")
        if self.outbound and (self.offer or self.expressive or self.laughs):
            raise ValueError("a character who places reminder calls never sells, laughs or hums")
        if self.playground and self.say is None:
            raise ValueError("say is missing (the call screen's suggestions)")
        return self

    @field_validator("widget_id")
    @classmethod
    def _widget(cls, v: str | None) -> str | None:
        if v is not None and not re.fullmatch(r"rcp_pub_[a-z0-9_]{4,40}", v):
            raise ValueError("widget_id must look like rcp_pub_<lowercase letters, digits, _>")
        return v

    @field_validator("allowed_origins")
    @classmethod
    def _origins(cls, v: list[str]) -> list[str]:
        for o in v:
            if not re.fullmatch(r"https?://[a-z0-9.\-]+(:\d+)?", o):
                raise ValueError(f"allowed_origins entries must be origins like https://example.com, got {o!r}")
        return v

    @field_validator("languages")
    @classmethod
    def _langs(cls, v: list[str]) -> list[str]:
        if not v or any(not re.fullmatch(r"[a-z]{2}", x) for x in v):
            raise ValueError("languages must be two-letter codes, e.g. [en]")
        return v

    @field_validator("keyterms")
    @classmethod
    def _keyterms(cls, v: list[str]) -> list[str]:
        if len(v) > 50 or len(" ".join(v)) > 1200:
            raise ValueError("at most 50 keyterms (Deepgram takes 500 tokens and advises 20 to 50 terms)")
        if any(not t.strip() or re.search(r"[,;:\n]", t) for t in v):
            raise ValueError("a keyterm is one word or phrase, without commas, colons or line breaks")
        return v

    @field_validator("try_saying")
    @classmethod
    def _three(cls, v: list[str]) -> list[str]:
        if len(v) != 3:
            raise ValueError("try_saying needs exactly 3 example prompts")
        return v

    @field_validator("greeting")
    @classmethod
    def _disclosure(cls, v: str) -> str:
        low = v.lower()
        if "automated" not in low and "ai " not in low and "virtual" not in low:
            raise ValueError("greeting must say the caller is talking to an automated assistant")
        if "record" not in low:
            raise ValueError("greeting must say the conversation may be recorded")
        return v

    def text(self, name: str) -> str:
        """A fixed line: this character's override, else the verity.prompts constant."""
        if name in self.texts:
            return self.texts[name]
        from verity import prompts
        return getattr(prompts, name)


def load_file(path: Path) -> Character:
    try:
        data = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as e:
        raise CharacterConfigError(f"{path.name}: cannot read YAML: {e}") from None
    if not isinstance(data, dict):
        raise CharacterConfigError(f"{path.name}: expected a mapping at the top level")
    try:
        ch = Character.model_validate(data)
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(str(x) for x in err['loc']) or '(file)'}: {err['msg']}"
                             for err in e.errors())
        raise CharacterConfigError(f"{path.name}: {problems}") from None
    if ch.id != path.stem:
        raise CharacterConfigError(f"{path.name}: id {ch.id!r} must match the file name")
    return ch


def load_all(directory: Path = CHARACTERS_DIR) -> dict[str, Character]:
    files = sorted(directory.glob("*.yaml"))
    if not files:
        raise CharacterConfigError(f"no character files in {directory}")
    return {c.id: c for c in (load_file(f) for f in files)}


@lru_cache(maxsize=1)
def characters() -> dict[str, Character]:
    """All characters, loaded once per process (startup check)."""
    return load_all()


def get(character_id: str) -> Character:
    chars = characters()
    if character_id not in chars:
        raise CharacterConfigError(f"unknown character {character_id!r} (have: {', '.join(sorted(chars))})")
    return chars[character_id]
