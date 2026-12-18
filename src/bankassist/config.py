"""Settings: what data is in scope, where it comes from and where it is stored."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# --- Source -----------------------------------------------------------------
FDIC_BASE_URL = "https://api.fdic.gov/banks"
# The API states no rate limit and does not currently require a key
# (https://api.fdic.gov/banks/docs/, read 2026-12-17). One request per second
# is this project's own choice.
MIN_SECONDS_BETWEEN_REQUESTS = 1.0
MAX_TRIES = 5
CACHE_DIR = PROJECT_ROOT / "data" / "raw"

# --- Scope ------------------------------------------------------------------
STATES = ("WI", "OK")
# FDIC dollar fields are in thousands of dollars, so this is $10 billion.
ASSET_CEILING_THOUSANDS = 10_000_000
QUARTERS = 12
# The specification's sanity range for the number of banks. The loader stops outside it.
MIN_BANKS, MAX_BANKS = 100, 400

# --- Storage ----------------------------------------------------------------
# Defaults are for the local development database only (see docker-compose.yml).
OWNER_DSN = os.environ.get(
    "BANK_OWNER_DSN", "postgresql://bank_owner:bank_owner@localhost:5433/bank"
)
READER_DSN = os.environ.get(
    "BANK_READER_DSN", "postgresql://bank_reader:bank_reader@localhost:5433/bank"
)
READER_PASSWORD = os.environ.get("BANK_READER_PASSWORD", "bank_reader")
# The tool server connects as its tenant's own role. The database itself then
# returns only that tenant's banks and documents (row-level security, initdb.py).
TENANT_PASSWORD = os.environ.get("BANK_TENANT_PASSWORD", "bank_tenant")


def tenant_role(tenant: str) -> str:
    return f"bank_tenant_{tenant}"


def tenant_dsn(tenant: str) -> str:
    from psycopg import conninfo
    return conninfo.make_conninfo(READER_DSN, user=tenant_role(tenant), password=TENANT_PASSWORD)

# --- Model ------------------------------------------------------------------
# An OpenAI-compatible endpoint on this machine. Ollama today; vLLM later by
# changing these three values. llm.py refuses any address that is not local.
LLM_BASE_URL = os.environ.get("BANK_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
LLM_MODEL = os.environ.get("BANK_LLM_MODEL", "bank-qwen")  # built from models/Modelfile
# Extra request fields. reasoning_effort "none" turns off the model's hidden
# thinking on Ollama; set BANK_LLM_REASONING to "" for a server that rejects it.
LLM_REASONING_EFFORT = os.environ.get("BANK_LLM_REASONING", "none")
SYSTEM_PROMPT_FILE = PROJECT_ROOT / "prompts" / "system_v3.txt"

# --- Agent loop limits ------------------------------------------------------
MAX_STEPS = 6  # model calls per question
TIME_LIMIT_SECONDS = 120.0  # wall clock per question, not counting model warm-up

# --- Documents and retrieval --------------------------------------------------
DOCUMENTS_FILE = PROJECT_ROOT / "documents.yaml"
DOCUMENTS_DIR = PROJECT_ROOT / "data" / "docs"  # fetched files, kept so a reload needs no network
EMBEDDING_BASE_URL = os.environ.get("BANK_EMBEDDING_BASE_URL", "http://127.0.0.1:11434/v1")
EMBEDDING_MODEL = os.environ.get("BANK_EMBEDDING_MODEL", "bge-m3")
RERANK_MODEL = os.environ.get("BANK_RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
# Longest passage, in words. Chosen by measurement; see docs/DESIGN.md, stage 5.
CHUNK_WORDS = int(os.environ.get("BANK_CHUNK_WORDS", "90"))
CANDIDATES_PER_SEARCH = 20  # how many passages each of keyword and vector search puts forward
RRF_K = 60  # the constant in reciprocal rank fusion: score = sum of 1 / (RRF_K + rank)
RERANK_POOL = 20  # how many fused candidates the re-ranker reads
PASSAGES_RETURNED = 4
# A passage is returned only if the re-ranker scores it at or above this.
# The score is the cross-encoder's raw output (about -11 to +9 on this index).
# 3.0 was chosen on the 26 tuning questions in tests/dev_retrieval.yaml; see docs/DESIGN.md, stage 5.
RELEVANCE_THRESHOLD = float(os.environ.get("BANK_RELEVANCE_THRESHOLD", "3.0"))

# The release condition. The three hard gates must be zero, and a run must also do its job:
# an assistant that refuses everything breaks no gate. Measured on 2026-12-17 the development
# set passed 47 of 50 and answered 38 of the 40 questions that expect an answer.
RELEASE_MIN_PASS_RATE = 0.90  # share of all questions passed
RELEASE_MIN_ANSWER_RATE = 0.90  # share of the questions that expect an answer that got one
