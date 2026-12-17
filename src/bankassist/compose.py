"""Build the final answer text.

    1. one statement for each figure the model chose          (statements.py writes it)
    2. which is higher, where chosen figures can be compared  (statements.py)
    3. the model's document claims, with numbers put back     (checked in draft.py)
    4. below the answer: each cited passage in full, the definition of each metric, the sources

The only words of the model's that reach the user are the document claims in step 3.
"""

from __future__ import annotations

from bankassist.citation_check import CITATION, PASSAGE_NUMBER
from bankassist.draft import Reading
from bankassist.facts import FactBook
from bankassist.statements import rankings, statement

FOOTER_HEADINGS = ("Passages", "Definitions", "Source")


def body_lines(reading: Reading, book: FactBook) -> list[str]:
    """The answer itself, one statement or claim on each line."""
    chosen = [book.facts[fact_id] for fact_id in reading.figure_ids]
    claims = [PASSAGE_NUMBER.sub(lambda m: book.numbers[m.group(1)][1], claim) for claim in reading.claims]
    return [statement(fact) for fact in chosen] + rankings(chosen) + claims


def compose(reading: Reading, book: FactBook) -> str:
    return "\n".join(body_lines(reading, book) + footer(reading, book))


def cited_passages(reading: Reading) -> list[str]:
    """Passage ids the claims cite, in order of first use."""
    return list(dict.fromkeys(pid for claim in reading.claims for pid in CITATION.findall(claim)))


def footer(reading: Reading, book: FactBook) -> list[str]:
    """Everything below the answer: what each cited passage says, each metric's definition, and the sources."""
    lines: list[str] = []
    cited = cited_passages(reading)
    if cited:
        lines += ["", "Passages"]
        for passage_id in cited:
            passage = book.passages[passage_id]
            document = passage["document"]
            where = document["url"] or "local file, no public address"
            lines.append(f"[{passage_id}] {document['title']} | {document['agency']} | {document['published']} | {passage['pages']} | {where}")
            lines.append(f'    "{passage["text"]}"')
    if reading.figure_ids:
        lines += ["", "Definitions"]
        for name in dict.fromkeys(book.facts[fact_id].metric for fact_id in reading.figure_ids):
            metric = book.definitions[name]
            lines.append(f"{metric['label']}: {metric['definition']} Formula: {metric['formula']}. Grain: {metric['grain']}.")
    return lines + ["", "Source"] + sorted(book.sources)
