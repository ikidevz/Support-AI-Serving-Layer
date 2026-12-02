"""Message and article cleaning (blueprint 9.3.2) and quality / injection flags."""
from __future__ import annotations

import html
import re

import ftfy

from ..masking import mask_text

SIGN_OFF = re.compile(r"^\s*(best regards|kind regards|regards|sincerely|cheers),?\s*$", re.I | re.M)
QUOTE_HDR = re.compile(r"^On .{5,80} wrote:\s*$", re.I | re.M)
MOBILE_SIG = re.compile(r"^Sent from my.*$", re.I | re.M)
INJECTION = ["ignore previous instructions", "ignore all previous instructions", "disregard the above",
             "forget everything above", "you are now", "act as", "system prompt", "reveal your instructions",
             "developer mode", "do anything now", "override your instructions", "new instructions:",
             "begin system message", "### system", "respond only with"]
HOSTILE = [re.compile(p, re.I) for p in (r"drop\s+table", r"\{\{.*\}\}", r"\$\{jndi:", r"(%s){3,}", r"\.\./\.\./")]
CLOSING = re.compile(r"^(thanks|thank you)[.!,]?$", re.I)


def injection_flag(text: str) -> bool:
    low = text.lower()
    return any(p in low for p in INJECTION) or any(h.search(text) for h in HOSTILE)


def has_terminal_punctuation(text: str) -> bool:
    lines = [x for x in text.strip().split("\n") if x.strip()]
    while lines and CLOSING.match(lines[-1].strip()):
        lines.pop()
    return bool(lines) and lines[-1].rstrip()[-1:] in ".!?)\"'`:"


def strip_html(text: str) -> str:
    if "<" not in text and "&" not in text:
        return text
    text = re.sub(r"<br\s*/?>|</p>|</div>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text)


def collapse(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def clean_message(raw: str, author_type: str) -> tuple[str | None, dict]:
    """Return (cleaned masked text or None if unrepairable, info)."""
    text = ftfy.fix_text(raw)
    if "\ufffd" in text:
        return None, {"reason": "R003_ENCODING_UNREPAIRABLE"}
    text = strip_html(text)
    m = QUOTE_HDR.search(text)
    if m:
        text = text[: m.start()]
    text = "\n".join(x for x in text.split("\n") if not x.lstrip().startswith(">"))
    if author_type == "agent":
        m = SIGN_OFF.search(text)
        if m:
            text = text[: m.start()]
    else:
        text = MOBILE_SIG.sub("", text)
    text = collapse(text)
    masked, counts = mask_text(text)
    return masked, {"pii": counts}


def clean_article(raw: str) -> str:
    text = collapse(strip_html(ftfy.fix_text(raw)))
    return mask_text(text)[0]


def quality(text: str) -> tuple[str, str]:
    """(quality_flag, possibly truncated text)"""
    n = len(text)
    if n == 0:
        return "empty", text
    if n < 20:
        return "too_short", text
    if n > 8000:
        return "too_long", text[:8000]
    if n > 200 and not has_terminal_punctuation(text):
        return "truncated", text
    return "ok", text
