# agents/agent1_db_reader.py
# ─────────────────────────────────────────────────────────────────────────────
# Agent 1 — DB Reader
#
# Responsibility:
#   - Connect to PostgreSQL
#   - Read last_processed_id from classification_summary for this user
#   - Fetch only UNCLASSIFIED rows from pdf_transactions
#     WHERE transactionid > last_processed_id AND category IS NULL
#   - Join with users table to get country (needed for rule-based classifier)
#   - Return clean list of transaction dicts to the pipeline
#
# What it does NOT do:
#   - Does not classify anything
#   - Does not write anything to DB
#   - Does not touch leantech_transactions (not used yet)
# ─────────────────────────────────────────────────────────────────────────────
# agents/agent1_db_reader.py
# ─────────────────────────────...

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psycopg2.extras
from db.connection import get_cursor






import psycopg2.extras
from db.connection import get_cursor
from core.config import (
    PDF_TABLE,
    SUMMARY_TABLE,
    USERS_TABLE,
    PDF_ID_COL,
    SOURCE_PDF,
)


def get_last_processed_id(user_id: int) -> int:
    """
    Read the last classified transactionid for this user from summary table.
    Returns 0 if no record exists yet (first run).

    Example:
        First run  → returns 0   → fetch WHERE transactionid > 0 (all rows)
        Second run → returns 47  → fetch WHERE transactionid > 47 (only new rows)
    """
    with get_cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(f"""
            SELECT last_processed_id
            FROM {SUMMARY_TABLE}
            WHERE user_id = %s
            AND source_table = %s
        """, (user_id, SOURCE_PDF))

        row = cur.fetchone()

        if row is None:
            # No summary record yet — this is the very first run for this user
            # Insert a fresh record so update works later
            cur.execute(f"""
                INSERT INTO {SUMMARY_TABLE} (user_id, source_table, last_processed_id)
                VALUES (%s, %s, 0)
                ON CONFLICT (user_id, source_table) DO NOTHING
            """, (user_id, SOURCE_PDF))
            return 0

        return row["last_processed_id"]


def fetch_unclassified_transactions(user_id: int) -> list[dict]:
    """
    Fetch all unclassified transactions for a user from pdf_transactions.

    Query logic:
        SELECT from pdf_transactions
        JOIN users to get country
        WHERE user_id = ?
        AND transactionid > last_processed_id   ← skip already classified
        AND category IS NULL                     ← only unclassified rows
        ORDER BY transactionid ASC              ← oldest first

    Returns list of dicts, each containing:
        {
            "transactionid": 1,
            "user_id":        1,
            "account_number": "254100541522695",
            "bank_name":      "BBVA USA",
            "currency":       "USD",
            "date":           "2019-10-12",
            "description":    "ATM Check Deposit",
            "beneficiary":    None,
            "debit":          0.0,
            "credit":         125.0,
            "amount":         125.0,
            "transaction_type": "credit",
            "category":       None,
            "customer_country": "Venezuela",    ← from users table
        }
    """
    last_id = get_last_processed_id(user_id)

    with get_cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(f"""
            SELECT
                p.transactionid,
                p.user_id,
                p.account_number,
                p.bank_name,
                p.currency,
                p.date,
                p.description,
                p.beneficiary,
                p.debit,
                p.credit,
                p.amount,
                p.transaction_type,
                p.category,
                u.customer_country
            FROM {PDF_TABLE} p
            JOIN {USERS_TABLE} u ON u.user_id = p.user_id
            WHERE p.user_id = %s
            AND p.{PDF_ID_COL} > %s
            AND p.category IS NULL
            ORDER BY p.{PDF_ID_COL} ASC
        """, (user_id, last_id))

        rows = cur.fetchall()

    # Convert RealDictRow to plain dict and clean up types
    transactions = []
    for row in rows:
        txn = dict(row)
        # Convert date to string for consistent handling
        if txn["date"]:
            txn["date"] = str(txn["date"])
        # Convert decimals to float
        for field in ["debit", "credit", "amount"]:
            if txn[field] is not None:
                txn[field] = float(txn[field])
        transactions.append(txn)

    return transactions


def run_agent1(user_id: int) -> dict:
    """
    Main entry point for Agent 1.
    Called by the pipeline with a user_id.

    Returns:
        {
            "success":          True/False,
            "user_id":          1,
            "last_processed_id": 0,
            "fetched_count":    4,
            "transactions":     [ list of transaction dicts ],
            "error":            None or error string
        }
    """
    try:
        last_id       = get_last_processed_id(user_id)
        transactions  = fetch_unclassified_transactions(user_id)

        return {
            "success"           : True,
            "user_id"           : user_id,
            "last_processed_id" : last_id,
            "fetched_count"     : len(transactions),
            "transactions"      : transactions,
            "error"             : None,
        }

    except Exception as e:
        return {
            "success"           : False,
            "user_id"           : user_id,
            "last_processed_id" : 0,
            "fetched_count"     : 0,
            "transactions"      : [],
            "error"             : str(e),
        }


# ─────────────────────────────────────────────────────────────────────────────
# Quick test — run this file directly to verify Agent 1 works
# python agents/agent1_db_reader.py
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

    print("Testing Agent 1 — DB Reader")
    print("=" * 60)

    # Test with user_id 1 (John Chosen — BBVA USA — 4 transactions)
    result = run_agent1(user_id=1)

    if result["success"]:
        print(f"✓ Fetched {result['fetched_count']} unclassified transactions")
        print(f"  last_processed_id was: {result['last_processed_id']}")
        print()
        print(f"  {'ID':<6} {'Date':<12} {'Amount':>8}  Description")
        print(f"  {'-'*6} {'-'*12} {'-'*8}  {'-'*45}")
        for txn in result["transactions"]:
            print(f"  {txn['transactionid']:<6} {txn['date']:<12} {txn['amount']:>8.2f}  {txn['description'][:45]}")
        print()
        print(f"  Country (for classifier): {result['transactions'][0]['customer_country'] if result['transactions'] else 'N/A'}")
    else:
        print(f"✗ Agent 1 failed: {result['error']}")

    print()
    print("Testing all users:")
    print(f"  {'UserID':<8} {'Fetched':>8} {'Last ID':>8}")
    print(f"  {'-'*8} {'-'*8} {'-'*8}")
    for uid in range(1, 7):   # users 1-6 are in pdf_transactions
        r = run_agent1(user_id=uid)
        if r["success"]:
            print(f"  {uid:<8} {r['fetched_count']:>8} {r['last_processed_id']:>8}")
        else:
            print(f"  {uid:<8} ERROR: {r['error']}")
