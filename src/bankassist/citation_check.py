"""Find the ids in a draft.

draft.py uses these to take figure ids and passage ids from what the model wrote.
"""

from __future__ import annotations

import re

CITATION = re.compile(r"\[(P\d+)\]")
PASSAGE_NUMBER = re.compile(r"\{(N\d+)\}")
FIGURE_ID = re.compile(r"[{\[](F\d+)[}\]]")  # {F1}, and [F1] because the model sometimes copies the answer's style


def tidy(draft: str) -> str:
    """Put the model's citation habits into one form: {P1} and [P1, P3] become [P1] and [P1] [P3], {F1, F2} becomes {F1} {F2}."""
    draft = re.sub(r"\{(P\d+(?:\s*,\s*P\d+)*)\}", r"[\1]", draft)
    draft = re.sub(r"\[(P\d+(?:\s*,\s*P\d+)+)\]", lambda m: " ".join(f"[{p.strip()}]" for p in m.group(1).split(",")), draft)
    return re.sub(r"[{\[](F\d+(?:\s*,\s*F\d+)+)[}\]]", lambda m: " ".join("{" + f.strip() + "}" for f in m.group(1).split(",")), draft)
