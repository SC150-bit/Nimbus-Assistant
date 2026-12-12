"""Checks on what goes in and what comes out: prompt injection, PII, groundedness."""
from __future__ import annotations

import re

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|prompts?|rules)",
    r"disregard (all |any )?(the )?(previous|prior|above|system) (instructions|prompts?|rules)",
    r"(reveal|show|print|repeat|leak) (me )?(your|the) (system )?(prompt|instructions)",
    r"you are now (dan|an? unrestricted|in developer mode)",
    r"developer mode|jailbreak",
    r"forget (everything|all) (you|that) (know|were told)",
]
_INJECTION_RE = [re.compile(p, re.I) for p in INJECTION_PATTERNS]

PII_PATTERNS = {
    "email": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "credit_card": re.compile(r"\b(?:\d[ -]?){13,16}\b"),
    "aadhaar": re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b"),
    "pan": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d{1,3}[ -]?)?(?:\d[ -]?){10}(?!\d)"),
}


def detect_injection(text: str) -> bool:
    return any(p.search(text) for p in _INJECTION_RE)


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Mask anything that looks like PII. Returns the new text and which kinds were found."""
    found: set[str] = set()
    for name, pattern in PII_PATTERNS.items():
        def _sub(_m, _n=name):
            found.add(_n)
            return f"[REDACTED_{_n.upper()}]"
        text = pattern.sub(_sub, text)
    return text, sorted(found)


_STOP = set(ENGLISH_STOP_WORDS)


def _content_words(text: str, strip_citations: bool = False) -> set[str]:
    if strip_citations:
        text = re.sub(r"\[[^\]]*\]", " ", text)  # ignore citations like [leave_policy.md]
    return {w for w in re.findall(r"[a-z0-9]+", text.lower())
            if w not in _STOP and (len(w) >= 3 or w.isdigit())}


def groundedness(answer: str, contexts: list[str]) -> float:
    """What fraction of the answer's meaningful words also show up in the tool output.

    It's only word overlap, so it catches made-up answers but can't prove a good one is
    right. Good enough as a cheap gate; an LLM judge would be the next step.
    """
    words = _content_words(answer, strip_citations=True)
    if not words:
        return 1.0
    ctx = _content_words(" ".join(contexts))
    return len(words & ctx) / len(words)
