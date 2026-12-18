"""What exactly produced an answer: the versions of the model, prompt, metric definitions and passage index.

An evaluation run and every trace record these, so two runs can be compared
knowing what changed between them.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import subprocess
from typing import Any

import httpx
import psycopg

from bankassist import config
from bankassist.local_only import require_local
from bankassist.metrics import load_metrics


def model_digest(base_url: str, model: str) -> str:
    """The digest of a model's weights as Ollama reports it, or 'unknown' on another server.
    Raises NotLocal for an address that is not this machine; nothing is sent to it."""
    url = require_local(base_url).rstrip("/").removesuffix("/v1") + "/api/tags"
    try:
        tags = httpx.get(url, timeout=10, trust_env=False).json()
        for entry in tags["models"]:
            if entry["name"] in (model, f"{model}:latest"):
                return entry["digest"][:12]
    except (httpx.HTTPError, KeyError, ValueError):
        pass
    return "unknown"


CODE_PATHS = ("src", "prompts", "metrics.yaml", "tenants.yaml")


def code_version() -> str:
    """The last git commit that changed the code, prompts or definitions; "+changes" if files differ from it."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=config.PROJECT_ROOT, capture_output=True, text=True, timeout=20).stdout.strip()
    try:
        commit = git("log", "-1", "--format=%h", "--", *CODE_PATHS) or "unknown"
        return commit + ("+changes" if git("status", "--porcelain", "--", *CODE_PATHS) else "")
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def loop_named(name: str):
    """The loop function for "hand" or "langgraph". LangGraph is imported only if it is asked for."""
    if name == "langgraph":
        from bankassist.graph_agent import langgraph_loop
        return langgraph_loop
    from bankassist.agent import hand_written_loop
    return hand_written_loop


def current_versions(conn: psycopg.Connection, loop: str = "hand") -> dict[str, Any]:
    prompt = config.SYSTEM_PROMPT_FILE
    index = conn.execute("SELECT index_version, embedding_model, embedding_digest FROM index_state").fetchone()
    data = conn.execute("SELECT index_name FROM load_state WHERE endpoint = 'financials'").fetchone()
    return {
        "code": code_version(),
        "loop": "hand-written" if loop == "hand" else f"langgraph {importlib.metadata.version('langgraph')}",
        "model": f"{config.LLM_MODEL}@{model_digest(config.LLM_BASE_URL, config.LLM_MODEL)}",
        "prompt": f"{prompt.name}@{hashlib.sha256(prompt.read_bytes()).hexdigest()[:12]}",
        "metric_definitions": load_metrics().version,
        "passage_index": index[0] if index else None,
        "embedding_model": f"{index[1]}@{index[2]}" if index else None,
        "reranker": config.RERANK_MODEL,
        "relevance_threshold": config.RELEVANCE_THRESHOLD,
        "bank_data": data[0] if data else None,
    }
