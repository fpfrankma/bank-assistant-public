"""Hard rule 5: no citation, no claim.

Every sentence of a draft must point at something a tool returned: a figure
({F1}) or a stored passage ([P1]). A sentence that points at nothing is a
claim from the model's own memory, and the draft is not shown.
"""

from __future__ import annotations

import re

CITATION = re.compile(r"\[(P\d+)\]")
REFERENCE = re.compile(r"\{F\d+\}|\[P\d+\]")
PASSAGE_NUMBER = re.compile(r"\{(N\d+)\}")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"(\[{])|\n+")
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
        if len(piece.split()) < MIN_WORDS:
            carry = piece
            continue
        joined.append(piece)
        carry = ""
    if carry:
        joined.append(carry)
    return joined


def uncited_sentences(draft: str) -> list[str]:
    return [sentence for sentence in sentences(draft) if not REFERENCE.search(sentence)]


def citations_in(draft: str) -> list[str]:
    """Passage ids the draft cites, in order of first use."""
    return list(dict.fromkeys(CITATION.findall(draft)))


def passage_numbers_in(draft: str) -> list[str]:
    return list(dict.fromkeys(PASSAGE_NUMBER.findall(draft)))


def misplaced_numbers(draft: str, owner: dict[str, str]) -> list[str]:
    """Number ids used in a sentence that does not cite the passage the number came from."""
    wrong = []
    for sentence in sentences(draft):
        cited = set(CITATION.findall(sentence))
        wrong += [nid for nid in PASSAGE_NUMBER.findall(sentence) if owner.get(nid) not in cited]
    return wrong
