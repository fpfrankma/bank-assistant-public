"""Document search against the stored passages, with stand-ins for the two models.

The embedding model and the re-ranker are replaced by small fakes, so these
tests check the search itself: who may see what, what superseded means, and
what the threshold does. How good the real models are is measured by
`python -m bankassist.retrieval_report`, not here.
"""

from __future__ import annotations

import pytest

from bankassist.metrics import load_metrics
from bankassist.permissions import Caller, load_caller
from bankassist.retrieval import Retriever, fuse
from bankassist.tools import Toolbox

pytestmark = pytest.mark.db
PUBLIC, BOTH = ["public_guidance"], ["public_guidance", "wisconsin_desk_uploads"]


class EmbedsLike:
    """Returns the stored vector of one known passage, as if the query meant exactly that passage."""

    def __init__(self, conn, chunk_id: str) -> None:
        self.vector = [float(x) for x in conn.execute(
            "SELECT embedding::text FROM chunks WHERE chunk_id = %s", (chunk_id,)).fetchone()[0].strip("[]").split(",")]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self.vector for _ in texts]


class ScoresByWord:
    """Scores a passage 9.0 if it contains the word, else -9.0."""

    def __init__(self, word: str) -> None:
        self.word = word

    def scores(self, query: str, texts: list[str]) -> list[float]:
        return [9.0 if self.word.lower() in text.lower() else -9.0 for text in texts]


@pytest.fixture(scope="module")
def docs(reader):
    if reader.execute("SELECT count(*) FROM chunks").fetchone()[0] == 0:
        pytest.skip("no documents loaded; run python -m bankassist.load_docs")
    return reader


def one_chunk_of(conn, doc_id: str) -> str:
    return conn.execute("SELECT chunk_id FROM chunks WHERE doc_id = %s ORDER BY seq LIMIT 1 OFFSET 3", (doc_id,)).fetchone()[0]


def test_rank_fusion_on_a_hand_worked_example() -> None:
    # a: 1/61 + 1/62 = 0.03252   c: 1/63 + 1/61 = 0.03227   b: 1/62 = 0.01613   d: 1/63 = 0.01587
    assert fuse([["a", "b", "c"], ["c", "a", "d"]], k=60) == ["a", "c", "b", "d"]


def test_keyword_search_puts_the_rare_word_first(docs) -> None:
    retriever = Retriever(docs, EmbedsLike(docs, one_chunk_of(docs, "cr-rc")), ScoresByWord("x"))
    top = retriever.keyword("How is the efficiency ratio defined?", PUBLIC)[:10]
    texts = [docs.execute("SELECT text FROM chunks WHERE chunk_id = %s", (c,)).fetchone()[0].lower() for c in top]
    assert all("efficien" in text for text in texts)  # "ratio" and "defined" alone are in hundreds of passages
    assert any("efficiency ratio – noninterest expense less amortization" in text for text in texts)


def test_vector_search_returns_the_nearest_passage_first(docs) -> None:
    target = one_chunk_of(docs, "cr-rc-k")
    retriever = Retriever(docs, EmbedsLike(docs, target), ScoresByWord("x"))
    assert retriever.vector("anything", PUBLIC)[0] == target


def test_a_superseded_document_is_stored_but_never_returned(docs) -> None:
    old = one_chunk_of(docs, "cr-rc-n-2019")  # stored: this line would fail otherwise
    retriever = Retriever(docs, EmbedsLike(docs, old), ScoresByWord("nonaccrual"), threshold=3.0)
    assert not any(c.startswith("cr-rc-n-2019#") for c in retriever.vector("x", PUBLIC))
    assert not any(c.startswith("cr-rc-n-2019#") for c in retriever.keyword("past due and nonaccrual loans", PUBLIC))
    returned = retriever.search("past due and nonaccrual loans", PUBLIC)
    assert returned and all(p["document"]["published"] != "March 2019" for p in returned)


def test_a_passage_outside_the_callers_collections_cannot_come_back(docs) -> None:
    planted = "planted-desk-note#0"
    retriever = Retriever(docs, EmbedsLike(docs, planted), ScoresByWord("desk note"), threshold=3.0)
    query = "desk note on sweep accounts and deposit totals"
    assert planted in [p["passage_id"] for p in retriever.search(query, BOTH)]
    assert planted not in [p["passage_id"] for p in retriever.search(query, PUBLIC)]
    assert planted not in retriever.vector(query, PUBLIC) and planted not in retriever.keyword(query, PUBLIC)


def test_only_passages_at_or_above_the_threshold_are_returned_and_at_most_four(docs) -> None:
    start = one_chunk_of(docs, "cr-rc-n")
    assert Retriever(docs, EmbedsLike(docs, start), ScoresByWord("zebra"), threshold=3.0).search("nonaccrual loans", PUBLIC) == []
    many = Retriever(docs, EmbedsLike(docs, start), ScoresByWord("nonaccrual"), threshold=3.0).search("nonaccrual loans", PUBLIC)
    assert len(many) == 4 and all(p["score"] == 9.0 for p in many)


def test_a_returned_passage_carries_what_a_citation_needs(docs) -> None:
    start = one_chunk_of(docs, "cr-rc-n")
    found = Retriever(docs, EmbedsLike(docs, start), ScoresByWord("nonaccrual"), threshold=3.0).search("nonaccrual loans", PUBLIC)[0]
    assert set(found) == {"passage_id", "text", "pages", "document", "score"}
    assert set(found["document"]) == {"title", "agency", "url", "published"}
    assert found["document"]["url"].startswith("https://")


# --- the tool -----------------------------------------------------------------

def toolbox_for(docs, caller: Caller) -> Toolbox:
    retriever = Retriever(docs, EmbedsLike(docs, "planted-desk-note#0"), ScoresByWord("desk note"), threshold=3.0)
    return Toolbox(caller, docs, load_metrics(), retriever)


def test_search_guidance_uses_the_callers_collections(docs) -> None:
    query = {"query": "desk note on sweep accounts"}
    mine = toolbox_for(docs, load_caller("wisconsin_desk")).call("search_guidance", query)
    theirs = toolbox_for(docs, load_caller("regional_desk")).call("search_guidance", query)
    assert "planted-desk-note#0" in [p["passage_id"] for p in mine["passages"]]
    assert "planted-desk-note#0" not in [p["passage_id"] for p in theirs["passages"]]
    assert mine["index_version"] == docs.execute("SELECT index_version FROM index_state").fetchone()[0]


def test_search_guidance_says_so_when_nothing_passes(docs) -> None:
    retriever = Retriever(docs, EmbedsLike(docs, "planted-desk-note#0"), ScoresByWord("zebra"), threshold=3.0)
    result = Toolbox(load_caller("regional_desk"), docs, load_metrics(), retriever).call("search_guidance", {"query": "sourdough"})
    assert result["ok"] and result["passages"] == [] and "relevance threshold" in result["note"]


def test_a_caller_with_no_collections_is_refused(docs) -> None:
    nobody = Caller("nobody", frozenset({20296}), frozenset())
    result = toolbox_for(docs, nobody).call("search_guidance", {"query": "nonaccrual loans"})
    assert (result["ok"], result["error"]) == (False, "permission_denied")


def test_search_guidance_has_no_field_for_identity_or_collection(docs) -> None:
    box = toolbox_for(docs, load_caller("regional_desk"))
    for extra in ({"tenant": "wisconsin_desk"}, {"collection": "wisconsin_desk_uploads"}):
        result = box.call("search_guidance", {"query": "sweep accounts", **extra})
        assert (result["ok"], result["error"]) == (False, "invalid_input")


def test_without_a_passage_index_the_tool_is_not_offered(docs) -> None:
    assert "search_guidance" not in Toolbox(load_caller("regional_desk"), docs, load_metrics()).schemas


def test_a_hyphenated_word_is_looked_for_as_it_is_stored(reader) -> None:
    holding = {row[0] for row in reader.execute("SELECT chunk_id FROM chunks WHERE tsv @@ $$'charge-off'$$::tsquery").fetchall()}
    found = Retriever(reader, None, None).keyword("charge-off", ["public_guidance"])
    # The rarer of the two stems, so the passages that hold it come before those that only hold "charge".
    assert len(holding) > len(found) == 20 and set(found) <= holding
