"""Unit tests for verity.security (no database needed)."""

import re

import pytest

from verity import security


@pytest.fixture(autouse=True)
def _pepper(monkeypatch):
    monkeypatch.setenv("SSN_PEPPER", "a" * 64)


def test_hash_is_64_hex_and_not_digits():
    h = security.hash_last4("1234")
    assert re.fullmatch(r"[0-9a-f]{64}", h)
    assert "1234" not in h


def test_hash_depends_on_pepper(monkeypatch):
    h1 = security.hash_last4("1234")
    monkeypatch.setenv("SSN_PEPPER", "b" * 64)
    assert security.hash_last4("1234") != h1


def test_verify_accepts_correct_and_tolerates_spacing():
    h = security.hash_last4("0042")
    assert security.verify_last4("0042", h)
    assert security.verify_last4("00 42", h)
    assert security.verify_last4("00-42", h)


@pytest.mark.parametrize("bad", ["0043", "42", "00420", "abcd", "", None])
def test_verify_rejects_wrong_or_malformed(bad):
    h = security.hash_last4("0042")
    assert security.verify_last4(bad, h) is False


def test_missing_pepper_raises(monkeypatch):
    monkeypatch.setenv("SSN_PEPPER", "")
    with pytest.raises(security.PepperMissingError):
        security.hash_last4("1234")
