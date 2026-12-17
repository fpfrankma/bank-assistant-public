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
# The brief's sanity range for the number of banks. The loader stops outside it.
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
