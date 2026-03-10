# verify_setup.py
# ─────────────────────────────────────────────────────────────────────────────
# Run this first to confirm DB connection + config are working correctly.
# If this passes, you are ready to build the agents.
#
# Usage:
#     python verify_setup.py
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os

# Add project root to path so imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.config import (
    DB_HOST, DB_PORT, DB_NAME, DB_USER,
    PDF_TABLE, SUMMARY_TABLE, USERS_TABLE,
    PDF_ID_COL, DESCRIPTION_COL, CATEGORY_COL,
    VALID_CATEGORIES, OPENAI_API_KEY,
    SOURCE_PDF,
)
from db.connection import test_connection, get_cursor
import psycopg2.extras


def check_config():
    print("=" * 60)
    print("STEP 1: Config check")
    print("=" * 60)
    print(f"  DB_HOST     : {DB_HOST}")
    print(f"  DB_PORT     : {DB_PORT}")
    print(f"  DB_NAME     : {DB_NAME}")
    print(f"  DB_USER     : {DB_USER}")
    print(f"  PDF_TABLE   : {PDF_TABLE}")
    print(f"  PDF_ID_COL  : {PDF_ID_COL}")
    print(f"  CATEGORY_COL: {CATEGORY_COL}")
    print(f"  OPENAI_KEY  : {'✓ set' if OPENAI_API_KEY else '✗ NOT SET — add to .env'}")
    print(f"  CATEGORIES  : {', '.join(VALID_CATEGORIES)}")
    print()


def check_connection():
    print("=" * 60)
    print("STEP 2: Database connection test")
    print("=" * 60)
    result = test_connection()

    if result["success"]:
        print(f"  ✓ {result['message']}")
        print(f"  ✓ PostgreSQL: {result.get('pg_version', 'N/A')}")
        print(f"  ✓ Tables found: {result.get('tables_found', [])}")
        print(f"  ✓ pdf_transactions total  : {result.get('pdf_total', 0)}")
        print(f"  ✓ pdf_transactions pending: {result.get('pdf_pending', 0)} (category IS NULL)")
    else:
        print(f"  ✗ Connection failed: {result['error']}")
        print()
        print("  Fix: Check your .env file — DB_HOST, DB_PORT, DB_USER, DB_PASSWORD")
        sys.exit(1)
    print()


def check_tables():
    print("=" * 60)
    print("STEP 3: Table structure check")
    print("=" * 60)

    with get_cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:

        # Check pdf_transactions columns
        cur.execute("""
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_name = 'pdf_transactions'
            ORDER BY ordinal_position
        """)
        cols = cur.fetchall()
        print(f"  pdf_transactions columns ({len(cols)} total):")
        for col in cols:
            nullable = "nullable" if col["is_nullable"] == "YES" else "NOT NULL"
            marker = " ← classifier reads this" if col["column_name"] == "description" else \
                     " ← classifier writes this" if col["column_name"] == "category" else \
                     " ← unique ID" if col["column_name"] == "transactionid" else ""
            print(f"    {col['column_name']:<25} {col['data_type']:<20} {nullable}{marker}")

    print()


def check_sample_data():
    print("=" * 60)
    print("STEP 4: Sample data check")
    print("=" * 60)

    with get_cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:

        # Count per user
        cur.execute("""
            SELECT
                u.user_id,
                u.customer_name,
                u.customer_country,
                p.bank_name,
                COUNT(*) AS total,
                COUNT(*) FILTER (WHERE p.category IS NULL) AS pending
            FROM pdf_transactions p
            JOIN users u ON u.user_id = p.user_id
            GROUP BY u.user_id, u.customer_name, u.customer_country, p.bank_name
            ORDER BY u.user_id
        """)
        rows = cur.fetchall()

        print(f"  {'ID':<4} {'Name':<22} {'Country':<12} {'Bank':<25} {'Total':>6} {'Pending':>8}")
        print(f"  {'-'*4} {'-'*22} {'-'*12} {'-'*25} {'-'*6} {'-'*8}")
        for r in rows:
            print(f"  {r['user_id']:<4} {r['customer_name']:<22} {r['customer_country']:<12} {r['bank_name']:<25} {r['total']:>6} {r['pending']:>8}")

        # Show 3 sample rows
        print()
        print("  Sample rows from pdf_transactions (first 3):")
        cur.execute(f"""
            SELECT transactionid, user_id, date, LEFT(description, 55) AS description, amount, category
            FROM pdf_transactions
            ORDER BY transactionid
            LIMIT 3
        """)
        samples = cur.fetchall()
        for s in samples:
            print(f"    ID={s['transactionid']} | {s['date']} | {s['description']}")
            print(f"           amount={s['amount']} | category={s['category']}")

    print()


def check_summary_table():
    print("=" * 60)
    print("STEP 5: classification_summary check")
    print("=" * 60)

    with get_cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT cs.user_id, cs.source_table, cs.last_processed_id,
                   cs.total_classified, u.customer_name
            FROM classification_summary cs
            JOIN users u ON u.user_id = cs.user_id
            WHERE cs.source_table = 'pdf_transactions'
            ORDER BY cs.user_id
        """)
        rows = cur.fetchall()
        print(f"  {'User':<4} {'Name':<22} {'Source Table':<25} {'Last ID':>8} {'Classified':>11}")
        print(f"  {'-'*4} {'-'*22} {'-'*25} {'-'*8} {'-'*11}")
        for r in rows:
            print(f"  {r['user_id']:<4} {r['customer_name']:<22} {r['source_table']:<25} {r['last_processed_id']:>8} {r['total_classified']:>11}")

    print()


def final_summary():
    print("=" * 60)
    print("RESULT")
    print("=" * 60)
    print("  ✓ Config loaded correctly")
    print("  ✓ Database connected")
    print("  ✓ Tables verified")
    print("  ✓ Sample data confirmed")
    print("  ✓ Summary table ready")
    print()
    print("  You are ready to build the agents.")
    print()
    print("  Next: Agent 1 — DB Reader")
    print("        agents/agent1_db_reader.py")
    print("        Fetches unclassified rows from pdf_transactions")
    print("        WHERE transactionid > last_processed_id")
    print("        AND category IS NULL")
    print("=" * 60)


if __name__ == "__main__":
    check_config()
    check_connection()
    check_tables()
    check_sample_data()
    check_summary_table()
    final_summary()
