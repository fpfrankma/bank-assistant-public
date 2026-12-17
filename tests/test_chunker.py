"""Cutting pages into passages. No database, no model."""

from __future__ import annotations

from bankassist.chunker import MAX_WORDS, chunk_pages, drop_repeated_lines, sentences


def page(*sentence_lengths: int, start: int = 0) -> str:
    """A page of sentences with the given word counts. Every sentence is different."""
    return " ".join(
        f"Sentence{start + i} " + " ".join(f"w{start + i}x{j}" for j in range(n - 2)) + " end."
        for i, n in enumerate(sentence_lengths)
    )


def test_a_passage_is_whole_sentences_and_never_longer_than_the_limit() -> None:
    chunks = chunk_pages([page(40, 40, 40, 40, 40)])
    assert all(len(c.text.split()) <= MAX_WORDS for c in chunks)
    assert all(c.text.startswith("Sentence") and c.text.endswith("end.") for c in chunks)


def test_each_passage_starts_with_the_last_sentence_of_the_one_before() -> None:
    first, second = chunk_pages([page(40, 40, 40, 40)])[:2]  # the limit is 90 words, so two sentences fit
    assert first.text.startswith("Sentence0 ") and "Sentence1 " in first.text and "Sentence2 " not in first.text
    assert second.text.startswith("Sentence1 ") and "Sentence2 " in second.text


def test_a_passage_records_the_pages_it_came_from() -> None:
    chunks = chunk_pages([page(40, 30), page(30, 40, start=10)])
    assert (chunks[0].page_start, chunks[0].page_end) == (1, 1)
    assert (chunks[1].page_start, chunks[1].page_end) == (1, 2)  # starts with the overlap sentence from page 1
    assert [c.seq for c in chunks] == list(range(len(chunks)))


def test_a_very_long_sentence_such_as_a_table_is_cut_at_the_limit() -> None:
    table = " ".join(f"cell{i}" for i in range(MAX_WORDS * 2 + 30))
    assert [len(s.split()) for _, s in sentences([table])] == [MAX_WORDS, MAX_WORDS, 30]


def test_running_headers_and_footers_are_removed() -> None:
    bodies = ["Loans past due are reported here.", "Nonaccrual assets follow other rules.", "Leases are included too.",
              "Debt securities are in item ten.", "Restructured loans stay disclosed.", "Amounts are in thousands."]
    pages = [f"FFIEC 031 and 041 RC-N - PAST DUE\nSentence. {body}\nRC-N-{i} (3-25)" for i, body in enumerate(bodies, 1)]
    cleaned = drop_repeated_lines(pages)
    assert all("PAST DUE" not in p and "RC-N-" not in p for p in cleaned)
    assert all("Sentence" in p for p in cleaned)


def test_a_short_document_keeps_every_line() -> None:
    pages = ["Title\nBody one.", "Title\nBody two."]
    assert drop_repeated_lines(pages) == pages


def test_a_word_split_across_two_lines_is_rejoined() -> None:
    assert sentences(["The loan is in non-\naccrual status."]) == [(1, "The loan is in nonaccrual status.")]


def test_leftovers_shorter_than_fifteen_words_are_dropped() -> None:
    assert chunk_pages(["Page 3 of 9."]) == []
