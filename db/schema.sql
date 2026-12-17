-- Tables for the figures. Safe to run more than once.
-- Column names are the FDIC field names in lower case (see src/bankassist/fields.py).
-- Dollar columns are in thousands of dollars. Ratio columns are percentages.

CREATE TABLE IF NOT EXISTS institutions (
    cert    integer PRIMARY KEY,   -- FDIC Certificate #
    name    text    NOT NULL,      -- Institution name
    city    text,                  -- City
    stalp   text    NOT NULL,      -- State Alpha code
    active  integer NOT NULL,      -- Institution Status (1 = open and insured)
    asset   numeric,               -- Total assets, as of repdte
    repdte  date                   -- Report Date of the figures on this row
);

CREATE TABLE IF NOT EXISTS financials (
    cert     integer NOT NULL REFERENCES institutions (cert),
    repdte   date    NOT NULL,     -- Report Date: the quarter end
    -- balances and year-to-date amounts
    asset    numeric,              -- Total assets
    asset5   numeric,              -- TOTAL ASSETS-CAVG5
    dep      numeric,              -- Total deposits
    lnlsnet  numeric,              -- LOANS AND LEASES-NET
    lnlsgr   numeric,              -- LOANS AND LEASES-TOTAL
    lnlsgr5  numeric,              -- LOANS AND LEASES-TOTAL-CAVG5
    ernast   numeric,              -- TOTAL EARNING ASSETS
    ernast5  numeric,              -- TOTAL EARNING ASSETS-CAVG5I
    eq       numeric,              -- Equity capital
    eq5      numeric,              -- TOTAL BANK EQUITY CAPITAL-CAVG5
    nim      numeric,              -- NET INTEREST INCOME
    netinc   numeric,              -- Net income
    nonii    numeric,              -- TOTAL NONINTEREST INCOME
    nonix    numeric,              -- TOTAL NONINTEREST EXPENSE
    eamintan numeric,              -- AMORT & IMPAIR LOSS AST
    nclnls   numeric,              -- TOTAL N/C-LOANS & LEASES
    ntlnls   numeric,              -- TOTAL LN&LS NET CHARGE-OFFS
    -- amounts the FDIC derives and uses in its published ratios
    netinca  numeric,              -- NET INCOME- BANK- ANN
    nima     numeric,              -- NET INTEREST INCOME ANNUALLY
    ntlnlsa  numeric,              -- TOTAL LN&LS NET-CHG-ANN
    lnlsgrj  numeric,              -- LOANS AND LEASES-TOTAL ADJUSTED
    eeff     numeric,              -- EFFICIENCY RATIO EXPENSE
    ieff     numeric,              -- EFFICIENCY RATIO INCOME
    -- the FDIC's own published ratios, kept to check computed values
    lnlsdepr numeric,              -- NET LOANS & LEASES/DEPOSITS
    nimy     numeric,              -- NET INTEREST MARGIN
    roa      numeric,              -- Return on assets (ROA)
    roe      numeric,              -- Return on Equity (ROE)
    nclnlsr  numeric,              -- N/C LNS & LS/GROSS LNS & LS
    ntlnlsr  numeric,              -- NET CHARGE-OFFS/LOANS & LEASES
    eeffr    numeric,              -- EFFICIENCY RATIO
    PRIMARY KEY (cert, repdte)
);

-- One row per endpoint: which version of the FDIC data is loaded, and the
-- API's own row count for it. Answers cite this as the data source.
CREATE TABLE IF NOT EXISTS load_state (
    endpoint    text PRIMARY KEY,
    index_name  text        NOT NULL,   -- e.g. risview_20261119164126
    api_total   integer     NOT NULL,   -- rows the API said match the scope
    rows_stored integer     NOT NULL,
    loaded_at   timestamptz NOT NULL
);

-- ---------------------------------------------------------------------------
-- Stage 5: regulator documents, cut into passages, for search_guidance.
-- ---------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS vector;

-- One row per loaded document. The list itself is documents.yaml.
CREATE TABLE IF NOT EXISTS documents (
    doc_id        text PRIMARY KEY,
    collection    text    NOT NULL,   -- who may read it: see tenants.yaml
    title         text    NOT NULL,
    agency        text    NOT NULL,
    url           text,               -- where it was fetched from; null for a local test file
    published     text    NOT NULL,   -- the date as printed on the document
    superseded    boolean NOT NULL,
    superseded_by text,               -- doc_id or URL of the newer version
    sha256        text    NOT NULL,   -- of the file as fetched
    pages         integer NOT NULL
);

-- One row per passage. A citation points at one of these rows.
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id   text PRIMARY KEY,      -- doc_id#sequence number
    doc_id     text    NOT NULL REFERENCES documents,
    seq        integer NOT NULL,
    page_start integer NOT NULL,
    page_end   integer NOT NULL,
    text       text    NOT NULL,      -- exactly what an answer quotes
    tsv        tsvector NOT NULL,     -- keyword index over title + text
    embedding  vector(1024) NOT NULL  -- from the embedding model named in index_state
);
CREATE INDEX IF NOT EXISTS chunks_tsv ON chunks USING gin (tsv);

-- One row: what the passage index was built with. Answers and traces cite index_version.
CREATE TABLE IF NOT EXISTS index_state (
    only_row          boolean PRIMARY KEY DEFAULT true CHECK (only_row),
    index_version     text        NOT NULL,
    embedding_model   text        NOT NULL,
    embedding_digest  text        NOT NULL,
    chunker           text        NOT NULL,
    documents         integer     NOT NULL,
    chunks            integer     NOT NULL,
    built_at          timestamptz NOT NULL
);

-- ---------------------------------------------------------------------------
-- Who may see what, inside the database. Filled from tenants.yaml by initdb.py,
-- which also creates one role per tenant and the row-level security policies.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tenant_banks (
    db_role text    NOT NULL,   -- e.g. bank_tenant_wisconsin_desk
    cert    integer NOT NULL,
    PRIMARY KEY (db_role, cert)
);

CREATE TABLE IF NOT EXISTS tenant_collections (
    db_role    text NOT NULL,
    collection text NOT NULL,
    PRIMARY KEY (db_role, collection)
);
