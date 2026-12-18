"""Turn text into vectors with the local embedding model (OpenAI-compatible endpoint)."""

from __future__ import annotations

import httpx

from bankassist import config
from bankassist.local_only import require_local
from bankassist.versions import model_digest

BATCH = 32


class Embedder:
    def __init__(self, base_url: str = config.EMBEDDING_BASE_URL, model: str = config.EMBEDDING_MODEL) -> None:
        self.base_url = require_local(base_url).rstrip("/")
        self.model = model

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH):
            response = httpx.post(
                f"{self.base_url}/embeddings",
                json={"model": self.model, "input": texts[start:start + BATCH]},
                timeout=300,
                trust_env=False,  # no proxy from the environment: the request stays on this machine
            )
            response.raise_for_status()
            vectors += [item["embedding"] for item in sorted(response.json()["data"], key=lambda d: d["index"])]
        return vectors

    def digest(self) -> str:
        """The model file's digest, so the index records exactly which weights built it."""
        return model_digest(self.base_url, self.model)
