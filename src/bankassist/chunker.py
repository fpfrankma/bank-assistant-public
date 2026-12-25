"""Cut a document's pages into passages.

A passage is a run of whole sentences of at most MAX_WORDS words. Each passage
starts with the last sentence of the one before it, so a statement that leans
on the previous sentence is not stranded. Lines that repeat on at least 40% of
the pages (running headers and footers, and headings printed on every page) are
removed first. A short sentence that fits with neither neighbour is added to the
passage before it, so a passage can run a few words over the limit.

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
MIN_WORDS = 15  # a shorter leftover is no passage of its own: a sentence joins the one before, a stray heading is dropped
EDGE_LINES = 4  # how many lines at the top and at the bottom of a page can be a header or footer with a number in it
ENTRY_MIN_WORDS = 6  # a glossary entry is a whole statement even when short
OVERLAP_SENTENCES = 1
CHUNKER_VERSION = f"sentences-{MAX_WORDS}w-overlap{OVERLAP_SENTENCES}-entries-v3"

# A term of at most six words, the first capitalised (not an all-capitals heading), then a spaced dash;
# or a lettered term of at most five words followed by its defining verb.
ENTRY = re.compile(r"[A-Z][a-z][\w'’()/-]*(?: [\w'’()/-]+){0,5} [–—] \S"
                   r"|\([a-z]\) [A-Z][a-z]+(?: [a-z]+){0,4} (?:are|is|means|consist)\b")

SENTENCE = re.compile(r"[.;:?!][)\"\u201d]?$")  # a whole sentence, not a heading or a page number
SENTENCE_END = re.compile(r"(?<=[.;:?!])\s+(?=[A-Z(\"])")


@dataclass(frozen=True)
class Chunk:
    seq: int
    page_start: int
    page_end: int
    text: str


def drop_repeated_lines(pages: list[str]) -> list[str]:
    """Remove lines that appear on at least 40% of the pages: word for word anywhere on the page, or, at its top or
    bottom, differing only in a number (a page number). In the body, lines that differ in a number are rules or items."""
    if len(pages) < 5:
        return pages

    def keys(page: str) -> list[tuple[str, ...]]:
        """For each line, what it may repeat as."""
        lines = [" ".join(line.split()) for line in page.splitlines()]
        filled = [i for i, line in enumerate(lines) if line]
        edge = set(filled[:EDGE_LINES] + filled[-EDGE_LINES:])
        return [(line, "#" + re.sub(r"\d+", "#", line)) if i in edge else (line,) for i, line in enumerate(lines)]

    seen = Counter(k for page in pages for k in {k for line in keys(page) for k in line if k})
    repeated = {k for k, count in seen.items() if count >= 0.4 * len(pages)}
    return ["\n".join(line for line, own in zip(page.splitlines(), keys(page)) if not repeated.intersection(own)) for page in pages]


SPLIT = re.compile(r"(\w+)-\n(\w+)")


def rejoin(pages: list[str]) -> list[str]:
    """Close up words cut at the end of a line. The hyphen is dropped only where the document writes the word
    unbroken and never with a hyphen: nearly every line-end hyphen in the regulators' files is a real one
    ("closed-end", "ASC 310-10"), and a quotation must not change it."""
    whole = " ".join(SPLIT.sub(" ", page) for page in pages).lower()
    words, hyphenated = set(re.findall(r"\w+", whole)), set(re.findall(r"(?=\b(\w+-\w+))", whole))

    def close(cut: re.Match) -> str:
        joined, kept = cut[1] + cut[2], f"{cut[1]}-{cut[2]}"
        split_word = joined.lower() in words and kept.lower() not in hyphenated and not re.search(r"\d", joined)
        return joined if split_word else kept
    return [SPLIT.sub(close, page) for page in pages]


def sentences(pages: list[str]) -> list[tuple[int, str]]:
    """(page number, sentence) for every sentence, in reading order. Pages count from 1."""
    found = []
    for number, page in enumerate(rejoin(pages), start=1):
        text = " ".join(page.split())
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
    stored = 0  # how many sentences at the start of `current` are already the end of the latest passage
    unbroken = False  # whether what follows those continues the latest passage without a gap

    def words_in(items: list[tuple[int, str]]) -> int:
        return sum(len(sentence.split()) for _, sentence in items)

    def emit() -> None:
        nonlocal unbroken
        text = " ".join(sentence for _, sentence in current)
        new = current[stored:]
        if len(text.split()) >= (ENTRY_MIN_WORDS if is_entry(current[0][1]) else MIN_WORDS):
            chunks.append(Chunk(len(chunks), current[0][0], current[-1][0], text))
            unbroken = True
        elif unbroken and new and SENTENCE.search(new[-1][1]):
            last = chunks[-1]
            chunks[-1] = Chunk(last.seq, last.page_start, new[-1][0], " ".join([last.text, *(s for _, s in new)]))
        elif new:
            unbroken = False

    for page, sentence in sentences(drop_repeated_lines(pages)):
        size = len(sentence.split())
        entry = is_entry(sentence)
        if current and (entry or words_in(current) + size > MAX_WORDS):
            emit()
            current = [] if entry else current[-OVERLAP_SENTENCES:]
            if words_in(current) + size > MAX_WORDS:
                current = []
            stored = len(current) if unbroken else 0
        current.append((page, sentence))
    if current:
        emit()
    return chunks
