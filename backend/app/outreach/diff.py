"""Actual text differences between two versions of an email.

Everything here is computed from the two texts with `difflib`. Nothing is guessed by a model. The same
two inputs always give the same output.

* `word_diff` gives opcodes for rendering (side by side, or inline). Whitespace is kept so the text can be rebuilt.
* `sentence_alignment` pairs each edited sentence with the original sentence it came from (or none), so
  rewritten, added, removed and moved sentences can be shown and counted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

_TOKEN = re.compile(r"\s+|\w+(?:['’]\w+)*|[^\w\s]")
_WORD = re.compile(r"\w+(?:['’]\w+)*|[^\w\s]")


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(text or "")


def words(text: str) -> list[str]:
    """Words and punctuation, no whitespace: the unit every measurement counts in."""
    return _WORD.findall(text or "")


def _ws_key(tok: str) -> str:
    """Whitespace compares by shape (space / line break / paragraph break), not by exact characters."""
    if tok.isspace():
        return "\n\n" if tok.count("\n") >= 2 else ("\n" if "\n" in tok else " ")
    return tok


def similarity(a: str, b: str) -> float:
    """0..1 word-level similarity (difflib ratio = 2·matches / total words)."""
    wa, wb = words(a), words(b)
    if not wa and not wb:
        return 1.0
    return SequenceMatcher(None, wa, wb, autojunk=False).ratio()


# ----------------------------------------------------------------------------- rendering diff


def word_diff(a: str, b: str) -> list[dict]:
    """Opcodes over tokens: [{op: equal|insert|delete|replace, a: str, b: str}], whitespace-only gaps between
    two changes folded into the change so the result reads as phrases, not single words."""
    ta, tb = tokens(a), tokens(b)
    sm = SequenceMatcher(None, [_ws_key(t) for t in ta], [_ws_key(t) for t in tb], autojunk=False)
    ops: list[dict] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        ops.append({"op": tag, "a": "".join(ta[i1:i2]), "b": "".join(tb[j1:j2])})
    merged: list[dict] = []
    i = 0
    while i < len(ops):
        cur = ops[i]
        # change, whitespace-only equal, change  ->  one replace
        if (cur["op"] != "equal" and i + 2 < len(ops) and ops[i + 1]["op"] == "equal"
                and ops[i + 1]["a"].isspace() and "\n" not in ops[i + 1]["a"] and ops[i + 2]["op"] != "equal"):
            nxt = ops[i + 2]
            gap = ops[i + 1]["a"]
            cur = {"op": "replace", "a": cur["a"] + gap + nxt["a"], "b": cur["b"] + gap + nxt["b"]}
            ops[i + 2] = cur
            i += 2
            continue
        merged.append(cur)
        i += 1
    for op in merged:
        if op["op"] == "replace" and not op["a"]:
            op["op"] = "insert"
        elif op["op"] == "replace" and not op["b"]:
            op["op"] = "delete"
    return merged


@dataclass(frozen=True)
class ChangeCounts:
    insertions: int
    deletions: int
    replacements: int
    words_added: int
    words_removed: int
    words_original: int
    words_edited: int
    ratio: float  # word-level similarity, 0..1

    @property
    def total(self) -> int:
        return self.insertions + self.deletions + self.replacements


def count_changes(a: str, b: str) -> ChangeCounts:
    """Counted over words and punctuation only: re-spacing or re-wrapping a line is not a change."""
    wa, wb = words(a), words(b)
    sm = SequenceMatcher(None, wa, wb, autojunk=False)
    ins = dels = reps = added = removed = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "insert":
            ins += 1
            added += j2 - j1
        elif tag == "delete":
            dels += 1
            removed += i2 - i1
        elif tag == "replace":
            reps += 1
            added += j2 - j1
            removed += i2 - i1
    ratio = 1.0 if not wa and not wb else sm.ratio()
    return ChangeCounts(ins, dels, reps, added, removed, len(wa), len(wb), round(ratio, 4))


def replaced_phrases(a: str, b: str, limit: int = 25) -> list[dict]:
    return [{"from": op["a"].strip(), "to": op["b"].strip()} for op in word_diff(a, b)
            if op["op"] == "replace" and op["a"].strip() and op["b"].strip()][:limit]


# ----------------------------------------------------------------------------- sentences

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"“(\[]?[A-Z0-9])")


@dataclass(frozen=True)
class Sentence:
    index: int
    paragraph: int
    text: str


def split_sentences(text: str) -> list[Sentence]:
    """Paragraphs split on blank lines; inside a paragraph each line (greeting, sign-off, signature) and each
    sentence is its own unit."""
    out: list[Sentence] = []
    paragraphs = [p for p in re.split(r"\n\s*\n", (text or "").strip()) if p.strip()]
    for p_idx, para in enumerate(paragraphs):
        for line in para.splitlines():
            for s in _SENTENCE_END.split(line.strip()):
                if s.strip():
                    out.append(Sentence(len(out), p_idx, s.strip()))
    return out


MATCH_THRESHOLD = 0.5  # sentences less similar than this are treated as different sentences
LIGHT_EDIT = 0.75  # at or above: wording changed, sentence kept


def _lis_indices(seq: list[int]) -> set[int]:
    """Positions (in seq) of one longest increasing subsequence."""
    if not seq:
        return set()
    tails: list[int] = []
    tails_pos: list[int] = []
    prev = [-1] * len(seq)
    import bisect
    for i, v in enumerate(seq):
        k = bisect.bisect_left(tails, v)
        if k == len(tails):
            tails.append(v)
            tails_pos.append(i)
        else:
            tails[k] = v
            tails_pos[k] = i
        prev[i] = tails_pos[k - 1] if k > 0 else -1
    keep, i = set(), tails_pos[-1]
    while i != -1:
        keep.add(i)
        i = prev[i]
    return keep


def sentence_alignment(a: str, b: str) -> dict:
    """Pairs original and edited sentences one-to-one by similarity (best pairs first).

    kinds: unchanged, modified (similarity ≥ 0.75), rewritten (0.5–0.75), added, removed. A matched sentence
    is `moved` when it is outside the longest run that kept its original order."""
    sa, sb = split_sentences(a), split_sentences(b)
    pairs = []
    for x in sa:
        for y in sb:
            r = similarity(x.text, y.text)
            if r >= MATCH_THRESHOLD:
                pairs.append((r, x.index, y.index))
    pairs.sort(key=lambda p: (-p[0], abs(p[1] - p[2]), p[1], p[2]))
    used_a, used_b, match = set(), set(), {}
    for r, i, j in pairs:
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            match[j] = (i, r)
    matched_new = sorted(match)
    order = [match[j][0] for j in matched_new]
    in_order = {matched_new[k] for k in _lis_indices(order)}
    rows: list[dict] = []
    for y in sb:
        if y.index in match:
            i, r = match[y.index]
            kind = "unchanged" if sa[i].text == y.text else ("modified" if r >= LIGHT_EDIT else "rewritten")
            rows.append({"kind": kind, "original": sa[i].text, "edited": y.text, "original_index": i,
                         "edited_index": y.index, "similarity": round(r, 3), "moved": y.index not in in_order,
                         "diff": word_diff(sa[i].text, y.text) if kind != "unchanged" else []})
        else:
            rows.append({"kind": "added", "original": None, "edited": y.text, "original_index": None,
                         "edited_index": y.index, "similarity": 0.0, "moved": False, "diff": []})
    # Removed sentences are placed after the edited sentence that precedes them in the original.
    for x in sa:
        if x.index not in used_a:
            rows.append({"kind": "removed", "original": x.text, "edited": None, "original_index": x.index,
                         "edited_index": None, "similarity": 0.0, "moved": False, "diff": []})
    anchor = {match[j][0]: j for j in match}  # original index -> edited index

    def position(r: dict) -> float:
        if r["edited_index"] is not None:
            return float(r["edited_index"])
        before = [i for i in anchor if i < r["original_index"]]
        return anchor[max(before)] + 0.5 if before else -0.5

    rows.sort(key=lambda r: (position(r), r["original_index"] or 0))
    counts = {k: sum(1 for r in rows if r["kind"] == k) for k in
              ("unchanged", "modified", "rewritten", "added", "removed")}
    counts["moved"] = sum(1 for r in rows if r["moved"])
    return {"sentences": rows, "counts": counts, "original_sentences": len(sa), "edited_sentences": len(sb)}
