"""Split a draft into sentences and find the passage ids in it.

draft.py uses these to apply hard rule 5: no citation, no claim.
"""

from __future__ import annotations

import re

CITATION = re.compile(r"\[(P\d+)\]")
PASSAGE_NUMBER = re.compile(r"\{(N\d+)\}")
FIGURE_ID = re.compile(r"[{\[](F\d+)[}\]]")  # {F1}, and [F1] because the model sometimes copies the answer's style
# A full stop after a single capital letter is an abbreviation ("U.S. GAAP"), not the end of a sentence.
SENTENCE_END = re.compile(r"(?<=[.!?])(?<!\b[A-Z]\.)\s+(?=[A-Z\"(\[{])|\n+")
MIN_WORDS = 4  # a shorter fragment ("Yes.") is read together with the sentence after it


def tidy(draft: str) -> str:
    """Put the model's citation habits into one form: [P1] before the full stop."""
    draft = re.sub(r"\{(P\d+)\}", r"[\1]", draft)
    draft = re.sub(r"\[(P\d+(?:\s*,\s*P\d+)+)\]", lambda m: " ".join(f"[{p.strip()}]" for p in m.group(1).split(",")), draft)
    return re.sub(r"([.!?])\s*((?:\[P\d+\]\s*)+)", lambda m: " " + m.group(2).strip() + m.group(1) + " ", draft).strip()


def sentences(draft: str) -> list[str]:
    joined: list[str] = []
    carry = ""
    for piece in SENTENCE_END.split(draft):
        piece = (carry + " " + piece).strip()
        if len(piece.split()) < MIN_WORDS and not FIGURE_ID.search(piece):  # figure ids stand by themselves
            carry = piece
            continue
        joined.append(piece)
        carry = ""
    if carry:
        joined.append(carry)
    return joined
