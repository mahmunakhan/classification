# agents/agent5_persistence.py
# ─────────────────────────────────────────────────────────────────────────────
# Agent 5 — Persistence
#
# Responsibility:
#   - Takes valid + needs_review transactions from Agent 4
#   - Writes category back to pdf_transactions for ALL transactions:
#       valid        → writes actual category (bank_transfer, mobile etc)
#       needs_review → writes 'undetermined' so frontend can show them
#   - Updates classification_summary:
#       last_processed_id → highest transactionid processed this run
#       cnt_*            → increments category counters
#       total_classified → increments total count
#   - Returns final category totals for donut chart
#
# What it does NOT do:
#   - Does not classify anything
#   - Does not validate anything
#   - Does not touch leantech_transactions (not used yet)
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime
import psycopg2.extras
from db.connection import get_connection
from core.config import (
    PDF_TABLE,
    SUMMARY_TABLE,
    PDF_ID_COL,
    SOURCE_PDF,
    VALID_CATEGORIES,
)


# ═════════════════════════════════════════════════════════════════════════════
# CATEGORY → COLUMN MAPPING
# Maps category name to its counter column in classification_summary
# ═════════════════════════════════════════════════════════════════════════════

CATEGORY_COLUMN_MAP = {
    "bank_transfer"   : "cnt_bank_transfer",
    "card_payment"    : "cnt_card_payment",
    "cash_transaction": "cnt_cash_transaction",
    "mobile"          : "cnt_mobile",
    "online"          : "cnt_online",
    "cheque"          : "cnt_cheque",
    "undetermined"    : "cnt_undetermined",
}


def write_categories_to_db(
    conn,
    valid_transactions: list[dict],
    needs_review_transactions: list[dict],
) -> int:
    """
    UPDATE pdf_transactions SET category = '...' for each transaction.

    valid        → writes actual category
    needs_review → writes 'undetermined'

    Returns total rows updated.
    """
    cur          = conn.cursor()
    total_updated = 0

    # Write valid transactions — actual category
    for txn in valid_transactions:
        cur.execute(f"""
            UPDATE {PDF_TABLE}
            SET category      = %s,
                classified_at = %s
            WHERE {PDF_ID_COL} = %s
        """, (
            txn["category"],
            datetime.now(),
            txn["transactionid"],
        ))
        total_updated += cur.rowcount

    # Write needs_review transactions — 'undetermined'
    for txn in needs_review_transactions:
        cur.execute(f"""
            UPDATE {PDF_TABLE}
            SET category      = %s,
                classified_at = %s
            WHERE {PDF_ID_COL} = %s
        """, (
            "undetermined",
            datetime.now(),
            txn["transactionid"],
        ))
        total_updated += cur.rowcount

    cur.close()
    return total_updated


def build_category_counts(
    valid_transactions: list[dict],
    needs_review_transactions: list[dict],
) -> dict:
    """
    Count how many of each category were classified this run.
    needs_review all count as 'undetermined'.

    Returns: { "bank_transfer": 5, "mobile": 12, "undetermined": 3, ... }
    """
    counts = {cat: 0 for cat in VALID_CATEGORIES}

    for txn in valid_transactions:
        cat = txn.get("category", "undetermined")
        if cat in counts:
            counts[cat] += 1

    # needs_review all → undetermined
    counts["undetermined"] += len(needs_review_transactions)

    return counts


def update_summary_table(
    conn,
    user_id: int,
    last_processed_id: int,
    category_counts: dict,
) -> None:
    """
    UPSERT classification_summary for this user.

    Updates:
        last_processed_id → highest transactionid processed this run
        cnt_*             → increments each category counter
        total_classified  → increments total
        last_updated      → now
    """
    cur            = conn.cursor()
    total_this_run = sum(category_counts.values())

    cur.execute(f"""
        INSERT INTO {SUMMARY_TABLE} (
            user_id,
            source_table,
            last_processed_id,
            cnt_bank_transfer,
            cnt_card_payment,
            cnt_cash_transaction,
            cnt_mobile,
            cnt_online,
            cnt_cheque,
            cnt_undetermined,
            total_classified,
            last_updated
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (user_id, source_table)
        DO UPDATE SET
            last_processed_id    = GREATEST(
                                     {SUMMARY_TABLE}.last_processed_id,
                                     EXCLUDED.last_processed_id
                                   ),
            cnt_bank_transfer    = {SUMMARY_TABLE}.cnt_bank_transfer    + EXCLUDED.cnt_bank_transfer,
            cnt_card_payment     = {SUMMARY_TABLE}.cnt_card_payment     + EXCLUDED.cnt_card_payment,
            cnt_cash_transaction = {SUMMARY_TABLE}.cnt_cash_transaction + EXCLUDED.cnt_cash_transaction,
            cnt_mobile           = {SUMMARY_TABLE}.cnt_mobile           + EXCLUDED.cnt_mobile,
            cnt_online           = {SUMMARY_TABLE}.cnt_online           + EXCLUDED.cnt_online,
            cnt_cheque           = {SUMMARY_TABLE}.cnt_cheque           + EXCLUDED.cnt_cheque,
            cnt_undetermined     = {SUMMARY_TABLE}.cnt_undetermined     + EXCLUDED.cnt_undetermined,
            total_classified     = {SUMMARY_TABLE}.total_classified     + EXCLUDED.total_classified,
            last_updated         = EXCLUDED.last_updated
    """, (
        user_id,
        SOURCE_PDF,
        last_processed_id,
        category_counts.get("bank_transfer",    0),
        category_counts.get("card_payment",     0),
        category_counts.get("cash_transaction", 0),
        category_counts.get("mobile",           0),
        category_counts.get("online",           0),
        category_counts.get("cheque",           0),
        category_counts.get("undetermined",     0),
        total_this_run,
        datetime.now(),
    ))

    cur.close()


def get_category_totals_for_chart(user_id: int) -> dict:
    """
    Read final category totals from summary table for this user.
    This is what gets returned to the frontend for the donut chart.

    Returns:
        {
            "bank_transfer":    12,
            "card_payment":      8,
            "cash_transaction":  5,
            "mobile":           20,
            "online":            3,
            "cheque":            7,
            "undetermined":      4,
            "total":            59,
        }
    """
    with get_connection() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(f"""
            SELECT
                SUM(cnt_bank_transfer)    AS bank_transfer,
                SUM(cnt_card_payment)     AS card_payment,
                SUM(cnt_cash_transaction) AS cash_transaction,
                SUM(cnt_mobile)           AS mobile,
                SUM(cnt_online)           AS online,
                SUM(cnt_cheque)           AS cheque,
                SUM(cnt_undetermined)     AS undetermined,
                SUM(total_classified)     AS total
            FROM {SUMMARY_TABLE}
            WHERE user_id    = %s
            AND source_table = %s
        """, (user_id, SOURCE_PDF))

        row = cur.fetchone()
        cur.close()

    if not row:
        return {cat: 0 for cat in VALID_CATEGORIES} | {"total": 0}

    return {
        "bank_transfer"   : int(row["bank_transfer"]    or 0),
        "card_payment"    : int(row["card_payment"]     or 0),
        "cash_transaction": int(row["cash_transaction"] or 0),
        "mobile"          : int(row["mobile"]           or 0),
        "online"          : int(row["online"]           or 0),
        "cheque"          : int(row["cheque"]           or 0),
        "undetermined"    : int(row["undetermined"]     or 0),
        "total"           : int(row["total"]            or 0),
    }


def run_agent5(
    user_id: int,
    valid_transactions: list[dict],
    needs_review_transactions: list[dict],
) -> dict:
    """
    Main entry point for Agent 5 — Persistence.

    Takes:
        user_id                   → which user's transactions
        valid_transactions        → from Agent 4 valid bucket
        needs_review_transactions → from Agent 4 needs_review bucket

    Returns:
        {
            "success":        True,
            "rows_updated":   59,
            "category_totals": {
                "bank_transfer":    12,
                "card_payment":      8,
                "cash_transaction":  5,
                "mobile":           20,
                "online":            3,
                "cheque":            7,
                "undetermined":      4,
                "total":            59,
            },
            "stats": {
                "valid_written"  : 56,
                "review_written" : 3,
                "last_processed_id": 59,
            },
            "error": None
        }
    """
    all_transactions = valid_transactions + needs_review_transactions

    if not all_transactions:
        print("  Agent 5 (Persistence): nothing to write — skipping")
        return {
            "success"        : True,
            "rows_updated"   : 0,
            "category_totals": {cat: 0 for cat in VALID_CATEGORIES} | {"total": 0},
            "stats"          : {"valid_written": 0, "review_written": 0, "last_processed_id": 0},
            "error"          : None,
        }

    # Find highest transactionid processed this run
    all_ids           = [t["transactionid"] for t in all_transactions]
    last_processed_id = max(all_ids)

    # Count categories for summary
    category_counts = build_category_counts(valid_transactions, needs_review_transactions)

    print(f"  Agent 5 (Persistence): writing {len(all_transactions)} rows to DB...")
    print(f"  Valid: {len(valid_transactions)} | Needs review: {len(needs_review_transactions)}")
    print(f"  Last processed ID: {last_processed_id}")

    try:
        with get_connection() as conn:
            # Step 1: Write categories to pdf_transactions
            rows_updated = write_categories_to_db(
                conn,
                valid_transactions,
                needs_review_transactions,
            )

            # Step 2: Update classification_summary
            update_summary_table(
                conn,
                user_id,
                last_processed_id,
                category_counts,
            )

        print(f"  Agent 5 done: {rows_updated} rows updated in DB")

        # Step 3: Read final totals for donut chart
        category_totals = get_category_totals_for_chart(user_id)

        return {
            "success"        : True,
            "rows_updated"   : rows_updated,
            "category_totals": category_totals,
            "stats"          : {
                "valid_written"     : len(valid_transactions),
                "review_written"    : len(needs_review_transactions),
                "last_processed_id" : last_processed_id,
            },
            "error": None,
        }

    except Exception as e:
        return {
            "success"        : False,
            "rows_updated"   : 0,
            "category_totals": {},
            "stats"          : {},
            "error"          : str(e),
        }


# ─────────────────────────────────────────────────────────────────────────────
# Quick test — uses real DB
# python agents/agent5_persistence.py
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":

    # Simulate Agent 4 valid output for user_id 1 (John Chosen — BBVA USA)
    valid_transactions = [
        {"transactionid": 1, "description": "ATM Check Deposit",               "category": "cheque",          "confidence": 1.0,  "source": "rules"},
        {"transactionid": 2, "description": "ATM Cash Deposit",                "category": "cash_transaction", "confidence": 1.0,  "source": "rules"},
        {"transactionid": 3, "description": "Qwest 2514552154578 CCD ID: 5L8", "category": "bank_transfer",   "confidence": 1.0,  "source": "rules"},
    ]

    # Simulate Agent 4 needs_review output for user_id 1
    needs_review_transactions = [
        {"transactionid": 4, "description": "Qwest 2514552154578 CCD ID: 5L8", "category": "undetermined", "confidence": 0.4, "source": "llm", "review_reason": "confidence 0.40 below threshold 0.6"},
    ]

    print("Testing Agent 5 — Persistence")
    print("=" * 60)
    print(f"User ID     : 1 (John Chosen — BBVA USA)")
    print(f"Valid       : {len(valid_transactions)}")
    print(f"Needs review: {len(needs_review_transactions)}")
    print()

    result = run_agent5(
        user_id                   = 1,
        valid_transactions        = valid_transactions,
        needs_review_transactions = needs_review_transactions,
    )

    if result["success"]:
        print()
        print(f"── DB WRITE RESULT ──────────────────────────────────")
        print(f"  Rows updated in pdf_transactions : {result['rows_updated']}")
        print(f"  Valid written                    : {result['stats']['valid_written']}")
        print(f"  Needs review written             : {result['stats']['review_written']}")
        print(f"  last_processed_id set to         : {result['stats']['last_processed_id']}")

        print()
        print(f"── CATEGORY TOTALS (for donut chart) ────────────────")
        totals = result["category_totals"]
        for cat, count in totals.items():
            if cat != "total" and count > 0:
                bar = "█" * count
                print(f"  {cat:<20} {count:>4}  {bar}")
        print(f"  {'TOTAL':<20} {totals['total']:>4}")

        print()
        print("  Verify in pgAdmin:")
        print("  SELECT transactionid, description, category, classified_at")
        print("  FROM pdf_transactions WHERE user_id = 1;")

    else:
        print(f"✗ Agent 5 failed: {result['error']}")
