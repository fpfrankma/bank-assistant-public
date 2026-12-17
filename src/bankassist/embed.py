"""Turn text into vectors with the local embedding model (OpenAI-compatible endpoint)."""

from __future__ import annotations

import httpx

from bankassist import config
from bankassist.local_only import require_local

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
            )
            response.raise_for_status()
            vectors += [item["embedding"] for item in sorted(response.json()["data"], key=lambda d: d["index"])]
        return vectors

    def digest(self) -> str:
        """The model file's digest, so the index records exactly which weights built it.
        Ollama reports it at /api/tags; another server may not, and then it is 'unknown'."""
        try:
            tags = httpx.get(self.base_url.removesuffix("/v1") + "/api/tags", timeout=10).json()
            for model in tags["models"]:
                if model["name"] in (self.model, f"{self.model}:latest"):
                    return model["digest"][:12]
        except (httpx.HTTPError, KeyError, ValueError):
            pass
        return "unknown"
