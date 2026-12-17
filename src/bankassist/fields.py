"""The exact FDIC fields this project loads, with the titles the API gives them.

Names and titles are copied from the API's own definition files, saved in
reference/fdic_api/. tests/test_fields.py fails if a name or title here does
not match those files, so a field name cannot be guessed or mistyped.

Dollar fields are in thousands of dollars. Ratio fields are percentages.
"""

from __future__ import annotations

# From institution_properties.yaml (the /institutions endpoint).
INSTITUTION_FIELDS: dict[str, str] = {
    "CERT": "FDIC Certificate #",
    "NAME": "Institution name",
    "CITY": "City",
    "STALP": "State Alpha code",
    "ACTIVE": "Institution Status",
    "ASSET": "Total assets",
    "REPDTE": "Report Date",
}

# From risview_properties.yaml (the /financials endpoint).
FINANCIAL_KEY_FIELDS: dict[str, str] = {
    "CERT": "FDIC Certificate #",
    "REPDTE": "Report Date",
}

# Balances and year-to-date income amounts that the ten metrics are built from.
FINANCIAL_AMOUNT_FIELDS: dict[str, str] = {
    "ASSET": "Total assets",
    "ASSET5": "TOTAL ASSETS-CAVG5",
    "DEP": "Total deposits",
    "LNLSNET": "LOANS AND LEASES-NET",
    "LNLSGR": "LOANS AND LEASES-TOTAL",
    "LNLSGR5": "LOANS AND LEASES-TOTAL-CAVG5",
    "ERNAST": "TOTAL EARNING ASSETS",
    "ERNAST5": "TOTAL EARNING ASSETS-CAVG5I",
    "EQ": "Equity capital",
    "EQ5": "TOTAL BANK EQUITY CAPITAL-CAVG5",
    "NIM": "NET INTEREST INCOME",
    "NETINC": "Net income",
    "NONII": "TOTAL NONINTEREST INCOME",
    "NONIX": "TOTAL NONINTEREST EXPENSE",
    "EAMINTAN": "AMORT & IMPAIR LOSS AST",
    "NCLNLS": "TOTAL N/C-LOANS & LEASES",
    "NTLNLS": "TOTAL LN&LS NET CHARGE-OFFS",
}

# Amounts the FDIC derives from the fields above and uses as the numerator or
# denominator of its published ratios. tests/test_fdic_derivations_db.py shows,
# on the loaded data, how each one relates to the plain fields.
FINANCIAL_DERIVED_FIELDS: dict[str, str] = {
    "NETINCA": "NET INCOME- BANK- ANN",
    "NIMA": "NET INTEREST INCOME ANNUALLY",
    "NTLNLSA": "TOTAL LN&LS NET-CHG-ANN",
    "LNLSGRJ": "LOANS AND LEASES-TOTAL ADJUSTED",
    "EEFF": "EFFICIENCY RATIO EXPENSE",
    "IEFF": "EFFICIENCY RATIO INCOME",
}

# The FDIC's own published ratios, kept only to check our computed values.
FINANCIAL_PUBLISHED_RATIO_FIELDS: dict[str, str] = {
    "LNLSDEPR": "NET LOANS & LEASES/DEPOSITS",
    "NIMY": "NET INTEREST MARGIN",
    "ROA": "Return on assets (ROA)",
    "ROE": "Return on Equity (ROE)",
    "NCLNLSR": "N/C LNS & LS/GROSS LNS & LS",
    "NTLNLSR": "NET CHARGE-OFFS/LOANS & LEASES",
    "EEFFR": "EFFICIENCY RATIO",
}

FINANCIAL_FIELDS: dict[str, str] = {
    **FINANCIAL_KEY_FIELDS,
    **FINANCIAL_AMOUNT_FIELDS,
    **FINANCIAL_DERIVED_FIELDS,
    **FINANCIAL_PUBLISHED_RATIO_FIELDS,
}
