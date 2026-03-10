# agents/agent1_leantech_reader.py
# ─────────────────────────────────────────────────────────────────────────────
# Agent 1 (LeanTech Channel) — DB Reader
#
# Mirror of agent1_db_reader.py but reads from leantech_transactions
# using leetransactionid instead of transactionid.
#
# Usage:
#   python agents/agent1_leantech_reader.py
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psycopg2.extras
from db.connection import get_cursor
from core.config import (
    LEANTECH_TABLE,
    SUMMARY_TABLE,
    USERS_TABLE,
    LEANTECH_ID_COL,
    SOURCE_LEANTECH,
)


def get_last_processed_id(user_id: int) -> int:
    """
    Read the last classified leetransactionid for this user from summary table.
    Returns 0 if no record exists yet (first run).
    """
    with get_cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(f"""
            SELECT last_processed_id
            FROM {SUMMARY_TABLE}
            WHERE user_id = %s
            AND source_table = %s
        """, (user_id, SOURCE_LEANTECH))

        row = cur.fetchone()

        if row is None:
            cur.execute(f"""
                INSERT INTO {SUMMARY_TABLE} (user_id, source_table, last_processed_id)
                VALUES (%s, %s, 0)
                ON CONFLICT (user_id, source_table) DO NOTHING
            """, (user_id, SOURCE_LEANTECH))
            return 0

        return row["last_processed_id"]


def fetch_unclassified_transactions(user_id: int) -> list[dict]:
    """
    Fetch all unclassified transactions for a user from leantech_transactions.

    Returns list of dicts each containing:
        leetransactionid, user_id, bank_name, currency,
        date, description, beneficiary, debit, credit,
        amount, transaction_type, category, customer_country
    """
    last_id = get_last_processed_id(user_id)

    with get_cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(f"""
            SELECT
                t.leetransactionid,
                t.user_id,
                t.account_number,
                t.bank_name,
                t.currency,
                t.date,
                t.description,
                t.beneficiary,
                t.debit,
                t.credit,
                t.amount,
                t.transaction_type,
                t.category,
                u.customer_country
            FROM {LEANTECH_TABLE} t
            JOIN {USERS_TABLE} u ON u.user_id = t.user_id
            WHERE t.user_id = %s
            AND t.{LEANTECH_ID_COL} > %s
            AND t.category IS NULL
            ORDER BY t.{LEANTECH_ID_COL} ASC
        """, (user_id, last_id))

        rows = cur.fetchall()

    transactions = []
    for row in rows:
        txn = dict(row)
        # Rename leetransactionid → transactionid so agents 2-5 work unchanged
        txn["transactionid"] = txn.pop("leetransactionid")
        if txn["date"]:
            txn["date"] = str(txn["date"])
        for field in ["debit", "credit", "amount"]:
            if txn[field] is not None:
                txn[field] = float(txn[field])
        transactions.append(txn)

    return transactions


def run_agent1_leantech(user_id: int) -> dict:
    """
    Main entry point — called by leantech_pipeline.py

    Returns same structure as run_agent1() so agents 2-5 are unchanged.
    """
    try:
        last_id      = get_last_processed_id(user_id)
        transactions = fetch_unclassified_transactions(user_id)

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
# Quick test — python agents/agent1_leantech_reader.py
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":

    print("Testing Agent 1 LeanTech — DB Reader")
    print("=" * 60)

    print(f"\n  {'UserID':<8} {'Name':<20} {'Fetched':>8} {'Last ID':>8}")
    print(f"  {'-'*8} {'-'*20} {'-'*8} {'-'*8}")

    # LeanTech users are 7, 8, 9
    names = {7: "PARAS GUPTA", 8: "LALITA DEVI", 9: "SUKHRAJ SINGH"}
    for uid in [7, 8, 9]:
        r = run_agent1_leantech(user_id=uid)
        if r["success"]:
            print(f"  {uid:<8} {names[uid]:<20} {r['fetched_count']:>8} {r['last_processed_id']:>8}")
        else:
            print(f"  {uid:<8} {'ERROR':<20} {r['error']}")

    print()
    print("Sample transactions for user 7 (PARAS GUPTA):")
    r = run_agent1_leantech(user_id=7)
    if r["success"] and r["transactions"]:
        print(f"  {'ID':<6} {'Date':<12} {'Amount':>8}  Description")
        print(f"  {'-'*6} {'-'*12} {'-'*8}  {'-'*45}")
        for txn in r["transactions"][:5]:
            print(f"  {txn['transactionid']:<6} {txn['date']:<12} {txn['amount']:>8.2f}  {txn['description'][:45]}")
        if len(r["transactions"]) > 5:
            print(f"  ... and {len(r['transactions']) - 5} more")
