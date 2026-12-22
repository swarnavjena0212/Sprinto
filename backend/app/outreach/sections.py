"""Deterministic email structure: which part of the email each sentence plays.

Six sections, as listed in the Part 8 brief: opening, problem statement, value proposition, supporting
context, call to action, closing. Each sentence is labelled by fixed, documented keyword rules (below), and
the same rules are applied to the AI original and to the human version, so a change in structure is measured
the same way on both sides. These are heuristics: a sentence can be labelled imperfectly, which is why the
labels are shown with the score rather than hidden inside it.
"""

from __future__ import annotations

import re

from app.outreach.diff import Sentence, split_sentences

SECTIONS = ("opening", "problem", "value_proposition", "context", "cta", "closing")
SECTION_LABELS = {
    "opening": "Opening",
    "problem": "Problem statement",
    "value_proposition": "Value proposition",
    "context": "Supporting context",
    "cta": "Call to action",
    "closing": "Closing",
}

RULES_VERSION = "sections-v1"

_GREETING = re.compile(r"^(hi|hello|hey|dear|good (morning|afternoon|evening))\b", re.I)
_SIGNOFF = re.compile(
    r"^(best|thanks|thank you|many thanks|regards|kind regards|warm regards|best regards|cheers|sincerely|"
    r"all the best|talk soon|speak soon)\b[\s,.!]*", re.I)
_CTA = re.compile(
    r"\b(open to|worth a|would (you|it) be|are you (free|open|around)|do you have|could we|can we|shall we|"
    r"\d+[- ]?(min|minute)s?|quick (call|chat)|a call|a chat|grab (some )?time|calendar|book a|"
    r"let me know|happy to (share|send|show|walk)|reply|interested in (a|seeing)|next week|this week)\b", re.I)
_VALUE = re.compile(
    r"\b(sprinto|we help|we've helped|we have helped|helps? (teams|companies|startups)|our (platform|customers|"
    r"team|product)|we automate|automates?|automating|automated|in (a few )?weeks|cut(s|ting)? (the )?time|"
    r"continuous (monitoring|compliance))\b", re.I)
_PROBLEM = re.compile(
    r"\b(audit|auditor|questionnaire|security review|vendor (review|assessment)|procurement|enterprise "
    r"(customer|customers|buyer|buyers|deal|deals|prospect|prospects)|stall|stalls|blocker|blocks?|bottleneck|"
    r"manual|spreadsheet|evidence|certif\w*|soc ?2|iso ?27001|gdpr|hipaa|compliance|trust (center|page))\b", re.I)


def classify(text: str) -> list[tuple[Sentence, str]]:
    sents = split_sentences(text)
    labels: dict[int, str] = {}
    # Closing: from the first sign-off line among the last five units to the end (sign-off + signature).
    tail_start = max(0, len(sents) - 5)
    for s in sents[tail_start:]:
        if _SIGNOFF.match(s.text) and len(s.text.split()) <= 6:
            for t in sents[s.index:]:
                labels[t.index] = "closing"
            break
    body = [s for s in sents if s.index not in labels]
    first_body = None
    for s in body:
        if _GREETING.match(s.text) and len(s.text.split()) <= 8 and s.index == body[0].index:
            labels[s.index] = "opening"  # greeting belongs to the opening
            continue
        if first_body is None:
            first_body = s.index
        if _CTA.search(s.text) and (s.text.rstrip().endswith("?") or s.index > first_body):
            labels[s.index] = "cta"
        elif _VALUE.search(s.text):
            labels[s.index] = "value_proposition"
        elif s.index == first_body:
            labels[s.index] = "opening"
        elif _PROBLEM.search(s.text):
            labels[s.index] = "problem"
        else:
            labels[s.index] = "context"
    return [(s, labels[s.index]) for s in sents]


def section_texts(text: str) -> dict[str, str]:
    out = {k: [] for k in SECTIONS}
    for s, label in classify(text):
        out[label].append(s.text)
    return {k: " ".join(v) for k, v in out.items()}


def section_order(text: str) -> list[str]:
    seen: list[str] = []
    for _s, label in classify(text):
        if label not in seen:
            seen.append(label)
    return seen
