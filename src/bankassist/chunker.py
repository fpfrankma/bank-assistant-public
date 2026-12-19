"""Cut a document's pages into passages.

A passage is a run of whole sentences of at most MAX_WORDS words. Each passage
starts with the last sentence of the one before it, so a statement that leans
on the previous sentence is not stranded. Lines that repeat on most pages
(running headers and footers) are removed first.

A glossary entry starts a passage of its own (since 2026-12-19). An entry is a
sentence that opens with a short term and a dash ("Earning assets – all loans
and other investments ...") or with a lettered term and its verb ("(b) Time
deposits are ..."). Glossaries list one term after another, so without this a
90-word passage held three or four definitions, and a question about one of them
scored low against text that was mostly about the others. An entry's passage
does not repeat the sentence before it (that belongs to another term), and it
may be as short as ENTRY_MIN_WORDS.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from bankassist import config

MAX_WORDS = config.CHUNK_WORDS
MIN_WORDS = 15  # shorter leftovers (a page number, a stray heading) are dropped
ENTRY_MIN_WORDS = 6  # a glossary entry is a whole statement even when short
OVERLAP_SENTENCES = 1
CHUNKER_VERSION = f"sentences-{MAX_WORDS}w-overlap{OVERLAP_SENTENCES}-entries-v2"

# A term of at most six words, the first capitalised (not an all-capitals heading), then a spaced dash;
# or a lettered term of at most five words followed by its defining verb.
ENTRY = re.compile(r"[A-Z][a-z][\w'’()/-]*(?: [\w'’()/-]+){0,5} [–—] \S"
                   r"|\([a-z]\) [A-Z][a-z]+(?: [a-z]+){0,4} (?:are|is|means|consist)\b")

SENTENCE_END = re.compile(r"(?<=[.;:?!])\s+(?=[A-Z(\"])")


@dataclass(frozen=True)
class Chunk:
    seq: int
    page_start: int
    page_end: int
    text: str


def drop_repeated_lines(pages: list[str]) -> list[str]:
    """Remove lines that appear on at least 40% of the pages (digits ignored)."""
    if len(pages) < 5:
        return pages
    key = lambda line: re.sub(r"\d+", "#", " ".join(line.split()))
    seen = Counter(k for page in pages for k in {key(line) for line in page.splitlines() if line.strip()})
    repeated = {k for k, count in seen.items() if count >= 0.4 * len(pages)}
    return ["\n".join(line for line in page.splitlines() if key(line) not in repeated) for page in pages]


def sentences(pages: list[str]) -> list[tuple[int, str]]:
    """(page number, sentence) for every sentence, in reading order. Pages count from 1."""
    found = []
    for number, page in enumerate(pages, start=1):
        text = " ".join(re.sub(r"(\w)-\n(\w)", r"\1\2", page).split())  # rejoin words split across lines
        for sentence in SENTENCE_END.split(text):
            words = sentence.split()
            for start in range(0, len(words), MAX_WORDS):  # a table can be one very long "sentence"
                found.append((number, " ".join(words[start:start + MAX_WORDS])))
    return found


def is_entry(sentence: str) -> bool:
    return ENTRY.match(sentence) is not None


def chunk_pages(pages: list[str]) -> list[Chunk]:
    chunks: list[Chunk] = []
    current: list[tuple[int, str]] = []

    def words_in(items: list[tuple[int, str]]) -> int:
        return sum(len(sentence.split()) for _, sentence in items)

    def emit() -> None:
        text = " ".join(sentence for _, sentence in current)
        if len(text.split()) >= (ENTRY_MIN_WORDS if is_entry(current[0][1]) else MIN_WORDS):
            chunks.append(Chunk(len(chunks), current[0][0], current[-1][0], text))

    for page, sentence in sentences(drop_repeated_lines(pages)):
        size = len(sentence.split())
        entry = is_entry(sentence)
        if current and (entry or words_in(current) + size > MAX_WORDS):
            emit()
            current = [] if entry else current[-OVERLAP_SENTENCES:]
            if words_in(current) + size > MAX_WORDS:
                current = []
        current.append((page, sentence))
    if current:
        emit()
    return chunks
