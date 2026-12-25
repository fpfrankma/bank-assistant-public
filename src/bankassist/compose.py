"""Build the final answer text.

    1. one statement for each figure the model chose          (statements.py writes it)
    2. which is higher, where chosen figures can be compared  (statements.py)
    3. each passage the model chose, quoted whole             (quote, below)
    4. below the answer: where each quoted passage comes from, the definition of each metric, the sources

None of the model's words reach the user. It chooses figures and passages by id.
"""

from __future__ import annotations

from bankassist.draft import Reading
from bankassist.facts import FactBook
from bankassist.statements import rankings, statement

FOOTER_HEADINGS = ("Passages", "Definitions", "Source")


def quote(book: FactBook, passage_id: str) -> str:
    """The stored passage, word for word, with its id: '"An asset is in nonaccrual status ..." [P1]'."""
    return f'"{inside_quotes(book.passages[passage_id]["text"])}" [{passage_id}]'


def inside_quotes(text: str) -> str:
    """Quotation marks inside a quotation are printed as single ones, as in print. So a document cannot close its own
    quotation and go on in the assistant's voice."""
    return text.translate(str.maketrans({'"': "'", "\u201c": "\u2018", "\u201d": "\u2019"}))


def body_lines(reading: Reading, book: FactBook) -> list[str]:
    """The answer itself, one statement, ranking or quotation on each line."""
    chosen = [book.facts[fact_id] for fact_id in reading.figure_ids]
    return [statement(fact) for fact in chosen] + rankings(chosen) + [quote(book, pid) for pid in reading.passage_ids]


def compose(reading: Reading, book: FactBook) -> str:
    return "\n".join(body_lines(reading, book) + footer(reading, book))


def cited_passages(reading: Reading) -> list[str]:
    return list(reading.passage_ids)


def footer(reading: Reading, book: FactBook) -> list[str]:
    """Everything below the answer: where each quoted passage comes from, each metric's definition, and the sources."""
    lines: list[str] = []
    if reading.passage_ids:
        lines += ["", "Passages"]
        for passage_id in reading.passage_ids:
            passage = book.passages[passage_id]
            document = passage["document"]
            where = document["url"] or "local file, no public address"
            lines.append(f"[{passage_id}] {document['title']} | {document['agency']} | {document['published']} | {passage['pages']} | {where}")
    if reading.figure_ids:
        lines += ["", "Definitions"]
        for name in dict.fromkeys(book.facts[fact_id].metric for fact_id in reading.figure_ids):
            lines.append(definition_line(book.definitions[name]))
    # Only the sources of what the answer states: a search that was made and not quoted is not a source.
    used = {book.facts[fid].source for fid in reading.figure_ids} | {book.passage_sources[pid] for pid in reading.passage_ids}
    return lines + ["", "Source"] + sorted(used)


def definition_line(metric: dict) -> str:
    return f"{metric['label']}: {metric['definition']} Formula: {metric['formula']}. Grain: {metric['grain']}."
