# core/config.py
# ─────────────────────────────────────────────────────────────────────────────
# All settings in one place.
# Every other file imports from here — never hardcode values elsewhere.
# ─────────────────────────────────────────────────────────────────────────────

import os
from dotenv import load_dotenv

load_dotenv()

# ── PostgreSQL connection ─────────────────────────────────────────────────────
DB_HOST     = os.getenv("DB_HOST",     "localhost")
DB_PORT     = int(os.getenv("DB_PORT", "5432"))
DB_NAME     = os.getenv("DB_NAME",     "aml_db")
DB_USER     = os.getenv("DB_USER",     "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

# ── Table names — exact names from your database ──────────────────────────────
PDF_TABLE           = "pdf_transactions"
LEANTECH_TABLE      = "leantech_transactions"   # not used yet, ready for later
SUMMARY_TABLE       = "classification_summary"
USERS_TABLE         = "users"

# ── Column names ──────────────────────────────────────────────────────────────
# PDF channel
PDF_ID_COL          = "transactionid"           # unique ID column

# LeanTech channel (ready for later)
LEANTECH_ID_COL     = "leetransactionid"

# Shared columns — same name in both tables
DESCRIPTION_COL     = "description"             # classifier reads this
USER_ID_COL         = "user_id"
COUNTRY_COL         = "customer_country"        # from users table join
DATE_COL            = "date"
AMOUNT_COL          = "amount"
CATEGORY_COL        = "category"                # NULL → you write this
CLASSIFIED_AT_COL   = "classified_at"

# ── OpenAI ────────────────────────────────────────────────────────────────────
OPENAI_API_KEY      = os.getenv("OPENAI_API_KEY", "")
LLM_BULK_MODEL      = "gpt-4o-mini"             # cheap + fast for bulk
LLM_RETRY_MODEL     = "gpt-4o"                  # stronger for low confidence
LLM_TEMPERATURE     = 0                         # deterministic output
MAX_TOKENS_PER_CHUNK = 6000                     # safe token limit per LLM call

# ── Classification settings ───────────────────────────────────────────────────
CONFIDENCE_THRESHOLD = 0.6                      # below this → human review

VALID_CATEGORIES = [
    "bank_transfer",
    "card_payment",
    "cash_transaction",
    "mobile",
    "online",
    "cheque",
    "undetermined",
]

# ── Source table identifiers (used in classification_summary) ─────────────────
SOURCE_PDF      = "pdf_transactions"
SOURCE_LEANTECH = "leantech_transactions"
