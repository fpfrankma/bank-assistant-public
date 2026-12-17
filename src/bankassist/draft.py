"""Read the model's draft. Take from it only what the application is allowed to use.

A draft can hold two kinds of thing:

    figure ids      {F1} {F2}. The model is choosing which figures answer the question.
                    Whatever words it wrote around a figure id are thrown away;
                    statements.py writes the sentence.
    document claims sentences that end with a passage id, such as [P1]. These are the
                    model's own words about a stored passage, and they are checked here:
                    the passage must exist, the sentence must say something, it must contain
                    no number typed by the model, and a number id ({N3}) must belong to a cited passage.

A sentence with neither, or one that cites only passages that do not exist,
is a claim from the model's memory. If the answer has
document claims, such a sentence blocks the draft (no citation, no claim). If
the answer is only figures, none of the model's words are shown, so there is
nothing to block.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from bankassist.citation_check import CITATION, FIGURE_ID, MIN_WORDS, PASSAGE_NUMBER, sentences, tidy
from bankassist.facts import FactBook
from bankassist.number_check import numbers_in

ANY_ID = re.compile(r"\{[FNP]\d+\}|\[[FP]\d+\]")


@dataclass
class Reading:
    figure_ids: list[str] = field(default_factory=list)  # each once, in the order the tools returned them
    claims: list[str] = field(default_factory=list)  # document sentences, still holding their [P..] and {N..} ids
    problems: list[str] = field(default_factory=list)  # why the draft cannot be used as it is


def read_draft(draft: str, book: FactBook) -> Reading:
    reading = Reading()
    uncited: list[str] = []
    chosen: set[str] = set()
    for sentence in sentences(tidy(draft)):
        figures = FIGURE_ID.findall(sentence)
        cited = CITATION.findall(sentence)
        if cited and not any(pid in book.passages for pid in cited):
            cited = []  # it points at no passage that exists, so it is the model's own words, like any uncited sentence
        if figures:
            unknown = [fid for fid in figures if fid not in book.facts]
            if unknown:
                reading.problems.append(f"these figure ids do not exist: {unknown}")
            if any(pid in book.passages for pid in cited):
                reading.problems.append(f"this sentence mixes figure ids with a passage id: {sentence!r}. "
                                        "Put figure ids on a line of their own")
            chosen.update(fid for fid in figures if fid in book.facts)
        elif cited:
            reading.problems += _claim_problems(sentence, cited, book)
            reading.claims.append(sentence)
        else:
            uncited.append(sentence)
    # The model chooses which figures; the order they are stated in is not its to choose.
    reading.figure_ids = [fid for fid in book.facts if fid in chosen]
    if reading.claims and uncited:
        reading.problems.append(f"these sentences cite no passage: {uncited}")
    if not reading.figure_ids and not reading.claims and not reading.problems:
        reading.problems.append("the draft names no figure id and cites no passage")
    return reading


def _claim_problems(sentence: str, cited: list[str], book: FactBook) -> list[str]:
    problems = []
    unknown = [pid for pid in cited if pid not in book.passages]
    unknown += [nid for nid in PASSAGE_NUMBER.findall(sentence) if nid not in book.numbers]
    if unknown:
        problems.append(f"these ids do not exist: {unknown}")
    misplaced = [nid for nid in PASSAGE_NUMBER.findall(sentence)
                 if nid in book.numbers and book.numbers[nid][0] not in cited]
    if misplaced:
        problems.append(f"these number ids are used in a sentence that does not cite their passage: {misplaced}")
    if len(ANY_ID.sub(" ", sentence).split()) < MIN_WORDS:
        problems.append(f"a passage id alone is not an answer; write what the passage says: {sentence!r}")
    typed = numbers_in(ANY_ID.sub(" ", sentence))
    if typed:
        # Say which id to write. The model must still write the id; code puts the number in.
        ids = {numbers_in(printed)[0]: nid for nid, (pid, printed) in book.numbers.items() if pid in cited and numbers_in(printed)}
        hints = [f"write {{{ids[n]}}} where you typed {n}" for n in typed if n in ids]
        problems.append(f"this sentence contains numbers typed by the model: {typed}" + (f" ({'; '.join(hints)})" if hints else ""))
    return problems
