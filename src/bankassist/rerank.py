"""Score how well each passage answers a query, with a cross-encoder on this machine.

A cross-encoder reads the query and one passage together and returns one
score. It is slower than comparing vectors, so it only reads the few
candidates the two searches put forward.

    python -m bankassist.rerank     downloads the model once (the only step that uses the network)
"""

from __future__ import annotations

import os
from pathlib import Path

from bankassist import config


class Reranker:
    def __init__(self, name: str = config.RERANK_MODEL) -> None:
        self.name = name
        self._model = None

    def _load(self, offline: bool = True):
        if self._model is None:
            if offline:
                os.environ["HF_HUB_OFFLINE"] = "1"  # use the downloaded copy; ask the network nothing
            from sentence_transformers import CrossEncoder  # slow import, so only when first needed

            self._model = CrossEncoder(self.name, device="cpu", local_files_only=offline)
        return self._model

    def scores(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        return [float(score) for score in self._load().predict([(query, text) for text in texts])]

    def version(self) -> str:
        """Model name and the commit of the downloaded copy (its folder name in the local cache)."""
        from huggingface_hub import snapshot_download

        self._load()
        return f"{self.name}@{Path(snapshot_download(self.name, local_files_only=True)).name[:12]}"


if __name__ == "__main__":
    reranker = Reranker()
    reranker._load(offline=False)
    print("Re-ranker ready:", reranker.version())
