"""A question must be embedded by the model that built the index. No database, no model."""

from __future__ import annotations

import pytest

from bankassist.retrieval import Retriever


class Index:
    def __init__(self, row) -> None:
        self.row = row

    def execute(self, *_):
        return self

    def fetchone(self):
        return self.row


class Embedder:
    def __init__(self, model: str, digest: str) -> None:
        self.model, self.weights = model, digest

    def digest(self) -> str:
        return self.weights


@pytest.mark.parametrize("model, digest, same", [
    ("bge-m3", "790764", True), ("other", "790764", False), ("bge-m3", "ffffff", False),
    ("bge-m3", "unknown", True)])  # a server that reports no digest can't be compared
def test_another_model_than_the_indexs_is_refused(model: str, digest: str, same: bool) -> None:
    retriever = Retriever(Index(("bge-m3", "790764")), Embedder(model, digest), None)
    if same:
        retriever._check_model()
    else:
        with pytest.raises(RuntimeError, match="load_docs"):
            retriever._check_model()
