"""Where each fact in an email comes from.

While writing, the model names the source of every fact it states about the company (`claims`). Nothing it says is shown
as it is: the phrase must be in the email as it reads now, the source must be one this app read, and the quote is the
stored website text, never the model's words. A fact edited out loses its proof, and one the Growth Lead adds has none.
"""

from __future__ import annotations

import re

MAX_SHOWN = 6


def _pattern(phrase: str) -> re.Pattern | None:
    words = phrase.strip().strip(".,;:").split()
    return re.compile(r"\s+".join(map(re.escape, words)), re.I) if words else None


def link_claims(claims: list, body: str, labels: dict[str, dict]) -> list[dict]:
    """The model's claims that hold: a phrase of this email, with a source the app read."""
    out, seen = [], set()
    for c in claims:
        label, rx = c.evidence.strip().upper(), _pattern(c.phrase)
        found = rx.search(body) if rx else None
        if not found or label not in labels or found.group(0).lower() in seen:
            continue
        seen.add(found.group(0).lower())
        out.append({"phrase": found.group(0), "excerpt": labels[label]["excerpt"], "source_url": labels[label]["source_url"]})
    return out


def of(details: dict | None, body: str, recipient: str) -> list[dict]:
    """What to show under the email: the facts still in it, in reading order, then the person it is written to."""
    details = details or {}
    facts = []
    for c in details.get("claims") or []:
        rx = _pattern(c["phrase"])
        if (found := rx.search(body) if rx else None) and c.get("source_url"):
            facts.append((found.start(), {"phrase": found.group(0), "about": "email", "quote": c["excerpt"],
                                          "url": c["source_url"]}))
    out = [f for _at, f in sorted(facts, key=lambda x: x[0])][:MAX_SHOWN]
    person = details.get("recipient_evidence")
    if person and person.get("source_url"):
        out.append({"phrase": recipient, "about": "person", "quote": person["excerpt"], "url": person["source_url"]})
    return out
