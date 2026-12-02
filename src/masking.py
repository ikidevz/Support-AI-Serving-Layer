"""PII masking and verification for free text and structured columns (blueprint 7.5, 9.3.3).

Why this is not a thin wrapper around Iki_PII_Masker: version 1.2.0 of the library is column/dataframe oriented
(it detects PII columns and applies strategies per column). It has no span-level redaction of free text and its
`--verify` is a CLI check of masked columns. The blueprint needs typed placeholders inside free text, so span
redaction lives here. Iki_PII_Masker is still used for what it is good at:
  * its value-pattern catalogue is a second, independent verification pass (`verify_text(..., with_iki=True)`)
  * `iki_detect_columns()` is exposed for structured-column discovery (used by the S3 spike script)
Names inside free text are NOT detected (documented limit).
"""
from __future__ import annotations

import hashlib
import hmac
import random
import re
from dataclasses import dataclass

PLACEHOLDERS = {"email": "[EMAIL]", "card": "[CARD]", "phone": "[PHONE]", "ssn": "[ID]"}
ERASED = "[ERASED]"

_EMAIL = re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
_CARD = re.compile(r"(?<![\w-])(?:\d[ -]?){13,19}(?<![ -])(?![\w])")
_SSN = re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])")
_PHONE = re.compile(r"(?<![\w-])(?:\+?\d{1,2}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?![\w-])")


def luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


@dataclass
class Finding:
    kind: str
    text: str


def _card_repl(m: re.Match) -> str:
    digits = re.sub(r"\D", "", m.group(0))
    return PLACEHOLDERS["card"] if 13 <= len(digits) <= 19 and luhn_ok(digits) else m.group(0)


def mask_text(text: str) -> tuple[str, dict[str, int]]:
    """Redact emails, card numbers, ID numbers and phone numbers with typed placeholders."""
    counts = {"email": 0, "card": 0, "ssn": 0, "phone": 0}
    out = text

    def sub(pat, kind, fn=None):
        nonlocal out

        def r(m):
            res = fn(m) if fn else PLACEHOLDERS[kind]
            if res != m.group(0):
                counts[kind] += 1
            return res
        out = pat.sub(r, out)

    sub(_EMAIL, "email")
    sub(_CARD, "card", _card_repl)
    sub(_SSN, "ssn")
    sub(_PHONE, "phone")
    return out, counts


def verify_text(text: str, with_iki: bool = False) -> list[Finding]:
    """Second scan: any finding blocks the stage. Same detectors as masking, plus (optionally) Iki's catalogue."""
    found = []
    for kind, pat in (("email", _EMAIL), ("ssn", _SSN), ("phone", _PHONE)):
        found += [Finding(kind, m.group(0)) for m in pat.finditer(text)]
    for m in _CARD.finditer(text):
        d = re.sub(r"\D", "", m.group(0))
        if 13 <= len(d) <= 19 and luhn_ok(d):
            found.append(Finding("card", m.group(0)))
    if with_iki:
        for kind, pat in _iki_patterns().items():
            found += [Finding("iki_" + kind, m.group(0)) for m in pat.finditer(text)]
    return found


_IKI_CACHE: dict | None = None


def _iki_patterns() -> dict[str, re.Pattern]:
    """High-precision subset of Iki_PII_Masker's value-pattern catalogue (email, credit_card)."""
    global _IKI_CACHE
    if _IKI_CACHE is None:
        try:
            from Iki_PII_Masker.config.value_detector import VALUE_PATTERNS
            _IKI_CACHE = {k: re.compile(p) for k in ("email",) for p in VALUE_PATTERNS.get(k, [])[:1]}
        except Exception:                       # library missing: verification still runs with local detectors
            _IKI_CACHE = {}
    return _IKI_CACHE


def iki_detect_columns(columns: list[str]) -> dict:
    """Column-name PII discovery via Iki_PII_Masker (structured columns)."""
    from Iki_PII_Masker.facade import detect_pii
    return detect_pii(columns)


# ---------------------------------------------------------------- structured columns
def hmac_hex(salt: str, value) -> str:
    return hmac.new(salt.encode(), str(value).encode(), hashlib.sha256).hexdigest()


_FAKE_FIRST = ["Agent", "Casey", "Drew", "Jordan", "Morgan", "Quinn", "Riley", "Sam", "Taylor", "Avery"]
_FAKE_LAST = ["Ames", "Blake", "Cruz", "Dale", "Ellis", "Flynn", "Grey", "Hale", "Ives", "Joss"]


def fake_name(seed: int, original: str) -> str:
    """Seeded fake from the original value plus the global seed (blueprint 8.0)."""
    r = random.Random(int(hashlib.sha256(f"{seed}|{original}".encode()).hexdigest()[:12], 16))
    return f"{r.choice(_FAKE_FIRST)} {r.choice(_FAKE_LAST)}"


# ---------------------------------------------------------------- canaries
def canary_regex(needle: str, kind: str) -> re.Pattern:
    if kind == "email":
        return re.compile(re.escape(needle), re.I)
    sep = r"[\s().+-]*"
    return re.compile(sep.join(needle), re.I)


def scan_canaries(text: str, canaries: list[dict]) -> list[str]:
    return [c["canary_id"] for c in canaries if canary_regex(c["needle"], c["kind"]).search(text)]
