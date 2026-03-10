# agents/agent5_leantech_persistence.py
# ─────────────────────────────────────────────────────────────────────────────
# Agent 5 (LeanTech Channel) — Persistence
#
# Mirror of agent5_persistence.py but writes to leantech_transactions
# using leetransactionid and SOURCE_LEANTECH in summary table.
#
# Agents 2, 3, 4 are SHARED — no changes needed there.
# Only Agent 1 (read) and Agent 5 (write) are channel-specific.
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime
import psycopg2.extras
from db.connection import get_connection
from core.config import (
    LEANTECH_TABLE,
    SUMMARY_TABLE,
    LEANTECH_ID_COL,
    SOURCE_LEANTECH,
    VALID_CATEGORIES,
)

CATEGORY_COLUMN_MAP = {
    "bank_transfer"   : "cnt_bank_transfer",
    "card_payment"    : "cnt_card_payment",
    "cash_transaction": "cnt_cash_transaction",
    "mobile"          : "cnt_mobile",
    "online"          : "cnt_online",
    "cheque"          : "cnt_cheque",
    "undetermined"    : "cnt_undetermined",
}


def write_categories_to_db(conn, valid_transactions, needs_review_transactions) -> int:
    """Write category back to leantech_transactions for all transactions."""
    cur           = conn.cursor()
    total_updated = 0

    for txn in valid_transactions:
        cur.execute(f"""
            UPDATE {LEANTECH_TABLE}
            SET category      = %s,
                classified_at = %s
            WHERE {LEANTECH_ID_COL} = %s
        """, (txn["category"], datetime.now(), txn["transactionid"]))
        total_updated += cur.rowcount

    for txn in needs_review_transactions:
        cur.execute(f"""
            UPDATE {LEANTECH_TABLE}
            SET category      = %s,
                classified_at = %s
            WHERE {LEANTECH_ID_COL} = %s
        """, ("undetermined", datetime.now(), txn["transactionid"]))
        total_updated += cur.rowcount

    cur.close()
    return total_updated


def build_category_counts(valid_transactions, needs_review_transactions) -> dict:
    counts = {cat: 0 for cat in VALID_CATEGORIES}
    for txn in valid_transactions:
        cat = txn.get("category", "undetermined")
        if cat in counts:
            counts[cat] += 1
    counts["undetermined"] += len(needs_review_transactions)
    return counts


def update_summary_table(conn, user_id, last_processed_id, category_counts) -> None:
    cur            = conn.cursor()
    total_this_run = sum(category_counts.values())

    cur.execute(f"""
        INSERT INTO {SUMMARY_TABLE} (
            user_id, source_table, last_processed_id,
            cnt_bank_transfer, cnt_card_payment, cnt_cash_transaction,
            cnt_mobile, cnt_online, cnt_cheque, cnt_undetermined,
            total_classified, last_updated
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (user_id, source_table)
        DO UPDATE SET
            last_processed_id    = GREATEST({SUMMARY_TABLE}.last_processed_id, EXCLUDED.last_processed_id),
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
        user_id, SOURCE_LEANTECH, last_processed_id,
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
        """, (user_id, SOURCE_LEANTECH))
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


def run_agent5_leantech(user_id, valid_transactions, needs_review_transactions) -> dict:
    """
    Main entry point — called by leantech_pipeline.py
    Same return structure as run_agent5() in pdf channel.
    """
    all_transactions = valid_transactions + needs_review_transactions

    if not all_transactions:
        print("  Agent 5 LeanTech (Persistence): nothing to write — skipping")
        return {
            "success"        : True,
            "rows_updated"   : 0,
            "category_totals": {cat: 0 for cat in VALID_CATEGORIES} | {"total": 0},
            "stats"          : {"valid_written": 0, "review_written": 0, "last_processed_id": 0},
            "error"          : None,
        }

    all_ids           = [t["transactionid"] for t in all_transactions]
    last_processed_id = max(all_ids)
    category_counts   = build_category_counts(valid_transactions, needs_review_transactions)

    print(f"  Agent 5 LeanTech (Persistence): writing {len(all_transactions)} rows...")
    print(f"  Valid: {len(valid_transactions)} | Needs review: {len(needs_review_transactions)}")
    print(f"  Last processed ID: {last_processed_id}")

    try:
        with get_connection() as conn:
            rows_updated = write_categories_to_db(conn, valid_transactions, needs_review_transactions)
            update_summary_table(conn, user_id, last_processed_id, category_counts)

        print(f"  Agent 5 LeanTech done: {rows_updated} rows updated in DB")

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
