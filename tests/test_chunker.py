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


def test_a_word_split_across_two_lines_is_rejoined_as_the_document_writes_it() -> None:
    assert sentences(["The loan is in non-\naccrual status.", "Nonaccrual loans."])[0] == (1, "The loan is in nonaccrual status.")
    for kept in ("open-end", "closed-end", "310-10", "1-4"):  # never seen unbroken: the hyphen is the document's own
        first, second = kept.split("-")
        assert sentences([f"See {first}-\n{second} here."]) == [(1, f"See {kept} here.")]
    assert sentences(["A run-\noff of the run-off and the runoff."]) == [(1, "A run-off of the run-off and the runoff.")]
    assert sentences(["Items 1-\n4 of 14."]) == [(1, "Items 1-4 of 14.")]  # a range is never closed up


def test_rules_that_differ_only_in_a_number_stay_and_page_numbers_go() -> None:
    filler = [f"{word} line of the page." for word in ("First", "Second", "Third", "Fourth", "Fifth")]
    pages = ["\n".join(["HEADER", *(f"{f} {'abcdef'[i]}" for f in filler), f"Charge off after {30 * i + 90} days.",
                        *(f"{f} {'uvwxyz'[i]}" for f in filler), str(i + 1)]) for i in range(6)]
    cleaned = drop_repeated_lines(pages)
    assert [f"Charge off after {30 * i + 90} days." in page for i, page in enumerate(cleaned)] == [True] * 6
    assert all("HEADER" not in page and page.splitlines()[-1].startswith("Fifth") for page in cleaned)


def test_a_short_sentence_between_two_long_ones_is_kept() -> None:
    long = lambda word: " ".join([word.capitalize()] + [word] * (MAX_WORDS - 6)) + "."
    short = "This short rule must not be lost here at all."
    chunks = chunk_pages([f"{long('alpha')} {short}", long("beta")])
    assert [short in c.text for c in chunks] == [True, False]
    assert chunk_pages([long("alpha"), short])[-1].text.endswith(short) and chunk_pages([long("alpha"), short])[-1].page_end == 2


def test_the_tail_of_a_sentence_over_the_limit_is_kept() -> None:
    chunks = chunk_pages([" ".join(["Word"] + ["word"] * (MAX_WORDS + 5)) + " end."])
    assert len(chunks) == 1 and chunks[0].text.endswith("word end.")


def test_leftovers_shorter_than_fifteen_words_are_dropped() -> None:
    assert chunk_pages(["Page 3 of 9."]) == []


# --- Glossary entries start a passage of their own (2026-12-19) ------------------------------------

GLOSSARY = ("Exposure can result from market risk, credit risk, operational risk, and interest rate risk in several ways. "
            "Earning assets \u2013 all loans and other investments that earn interest or dividend income. "
            "Efficiency ratio \u2013 Noninterest expense less amortization of intangible assets as a percent of net interest "
            "income plus noninterest income. This ratio measures the proportion of net operating revenues that are absorbed "
            "by overhead expenses, so that a lower value indicates greater efficiency.")


def test_each_glossary_entry_starts_its_own_passage_without_the_previous_term() -> None:
    texts = [c.text for c in chunk_pages([GLOSSARY])]
    assert texts[1] == "Earning assets \u2013 all loans and other investments that earn interest or dividend income."
    assert texts[2].startswith("Efficiency ratio \u2013") and texts[2].endswith("greater efficiency.")


def test_a_short_entry_is_kept_and_a_short_leftover_is_not() -> None:
    from bankassist.chunker import ENTRY_MIN_WORDS, MIN_WORDS
    texts = [c.text for c in chunk_pages(["Net loans \u2013 loans less the allowance. Then a few words."])]
    assert texts == ["Net loans \u2013 loans less the allowance. Then a few words."]
    assert ENTRY_MIN_WORDS < len(texts[0].split()) < MIN_WORDS
    assert chunk_pages(["Then a few short words here."]) == []


def test_what_counts_as_an_entry() -> None:
    from bankassist.chunker import is_entry
    assert is_entry("Earning assets \u2013 all loans")
    assert is_entry("Deposit Insurance Fund (DIF) \u2013 the fund")
    assert is_entry("(b) Time deposits are deposits that")
    assert not is_entry("SCHEDULE RC-E \u2013 DEPOSIT LIABILITIES")  # a heading in capitals
    assert not is_entry("For instance, prior to the adoption of the standard by the bank \u2013 as noted")  # a clause, not a term
    assert not is_entry("Earning assets are all loans")  # no dash: an ordinary sentence
