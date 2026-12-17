"""Read the model's draft. Take from it only what the model is allowed to choose.

The model chooses; code writes. A draft is read for two kinds of id and
nothing else:

    figure ids      {F1} {F2}. Each becomes a statement that statements.py writes.
    passage ids     [P1]. Each becomes a quotation of the whole stored passage,
                    which compose.py prints with its document, date and page.

Every other word of the draft is discarded. That includes the model's own
sentences about a passage: since 2026-12-17 a document answer is a quotation,
not a paraphrase, because a paraphrase can drop a condition ("more than one
foreign office") or contradict a figure, and nothing can check its meaning.

A passage id that the search did not return is ignored, like any other word.
A figure id that does not exist is a problem: the model meant a figure and
named one that is not there.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from bankassist.citation_check import CITATION, FIGURE_ID, tidy
from bankassist.facts import FactBook


@dataclass
class Reading:
    figure_ids: list[str] = field(default_factory=list)  # each once, in the order the tools returned them
    passage_ids: list[str] = field(default_factory=list)  # each once, in the order the search returned them
    problems: list[str] = field(default_factory=list)  # why the draft cannot be used as it is


def read_draft(draft: str, book: FactBook) -> Reading:
    text = tidy(draft)
    figures, passages = set(FIGURE_ID.findall(text)), set(CITATION.findall(text))
    # The model chooses which; the order they are stated in is not its to choose.
    reading = Reading(figure_ids=[fid for fid in book.facts if fid in figures],
                      passage_ids=[pid for pid in book.passages if pid in passages])
    unknown = sorted(figures - set(book.facts), key=lambda fid: int(fid[1:]))
    if unknown:
        reading.problems.append(f"these figure ids do not exist: {unknown}")
    if not reading.figure_ids and not reading.passage_ids and not reading.problems:
        reading.problems.append("the draft names no figure id and cites no passage")
    return reading
