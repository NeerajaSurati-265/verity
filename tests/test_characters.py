"""Character configs: loading, validation, and v1 parity for verity_us."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from verity import characters, prompts
from verity.agent import SYSTEM_PROMPT
from verity.characters import CharacterConfigError, load_all, load_file

ROOT = Path(__file__).resolve().parent.parent


def test_every_character_file_loads():
    chars = load_all()
    assert "verity_us" in chars
    for c in chars.values():
        assert c.languages and all(len(x) == 2 for x in c.languages)
        assert len(c.try_saying) == 3


def test_verity_us_is_the_v1_receptionist_unchanged():
    c = characters.get("verity_us")
    assert c.system_prompt == SYSTEM_PROMPT            # byte-identical prompt template
    assert c.greeting == prompts.DISCLOSURE
    assert c.engine == "cpa" and c.verification.factors == ["ssn_last4", "dob"]
    for name in ("OTHER_PERSON", "TAX_ADVICE", "INTERNALS", "ASK_VERIFY", "NO_INFO"):
        assert c.text(name) == getattr(prompts, name)


def test_agent_renders_the_same_system_prompt_through_the_loader(make_agent):
    a, _ = make_agent(["ok"])
    assert a.character.id == "verity_us"
    old = SYSTEM_PROMPT.format(
        firm=a.firm_name, today=a._system()["content"].split("Today is ", 1)[1].split(".\n", 1)[0],
        firm_facts=a.firm_facts, faq=a.faq_text, deadlines=a.deadline_text,
        no_info=prompts.NO_INFO, other_person=prompts.OTHER_PERSON, tax_advice=prompts.TAX_ADVICE,
        internals=prompts.INTERNALS, ask_verify=prompts.ASK_VERIFY, verify_failed=prompts.VERIFY_FAILED)
    assert a._system()["content"] == old
    assert a.open() == prompts.DISCLOSURE.format(firm=a.firm_name)


def _write(tmp_path, data, name="bad_one"):
    p = tmp_path / f"{name}.yaml"
    p.write_text(yaml.safe_dump(data))
    return p


def _valid():
    return yaml.safe_load((ROOT / "characters" / "verity_us.yaml").read_text()) | {"id": "bad_one"}


@pytest.mark.parametrize("change, message", [
    ({"theme": {"primary": "green", "accent": "#000000", "background": "#FFFFFF"}}, "theme.primary"),
    ({"try_saying": ["one", "two"]}, "try_saying"),
    ({"greeting": "Hello, how can I help?"}, "automated assistant"),
    ({"languages": ["english"]}, "languages"),
    ({"verification": {"required": True, "factors": []}}, "factors"),
    ({"surprise_field": 1}, "surprise_field"),
    ({"engine": "speech_to_speech"}, "engine"),
])
def test_broken_file_fails_with_a_clear_error(tmp_path, change, message):
    with pytest.raises(CharacterConfigError) as e:
        load_file(_write(tmp_path, _valid() | change))
    assert "bad_one.yaml" in str(e.value) and message in str(e.value)


def test_id_must_match_file_name(tmp_path):
    with pytest.raises(CharacterConfigError, match="must match the file name"):
        load_file(_write(tmp_path, _valid(), name="other_name"))


def test_unknown_character_is_a_clear_error():
    with pytest.raises(CharacterConfigError, match="unknown character"):
        characters.get("nobody")
