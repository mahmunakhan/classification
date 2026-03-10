# test_dummy_user.py
# ─────────────────────────────────────────────────────────────────────────────
# Dummy user test — inserts 3 test transactions and runs full pipeline
#
# Transaction 1: ATM Cash Withdrawal     → rules → cash_transaction
# Transaction 2: Amazon Purchase         → rules → online
# Transaction 3: Starbucks Times Square  → LLM   → card_payment
#
# Usage:
#   python test_dummy_user.py
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db.connection import get_connection, get_cursor
import psycopg2.extras
from pipeline import run_pipeline_for_user

# ── Config ────────────────────────────────────────────────────────────────────
TEST_USER_ID   = 11
TEST_USER_NAME = "Test User"
TEST_BANK      = "Test Bank"
TEST_ACCOUNT   = "999000111222"
TEST_COUNTRY   = "USA"

TEST_TRANSACTIONS = [
    {
        "description"     : "ATM Cash Withdrawal Times Square",
        "transaction_type": "debit",
        "amount"          : 200.00,
        "debit"           : 200.00,
        "credit"          : 0,
        "expected"        : "cash_transaction",
        "expected_source" : "rules",
    },
    {
        "description"     : "Amazon Purchase Order 123456",
        "transaction_type": "debit",
        "amount"          : 49.99,
        "debit"           : 49.99,
        "credit"          : 0,
        "expected"        : "online",
        "expected_source" : "rules",
    },
    {
        "description"     : "Starbucks Times Square New York",
        "transaction_type": "debit",
        "amount"          : 8.50,
        "debit"           : 8.50,
        "credit"          : 0,
        "expected"        : "card_payment",
        "expected_source" : "llm",
    },
]


# ── Step 1: Cleanup any previous test run ────────────────────────────────────
def cleanup():
    print("  Cleaning up previous test data...")
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM pdf_transactions       WHERE user_id = %s", (TEST_USER_ID,))
        cur.execute("DELETE FROM classification_summary WHERE user_id = %s", (TEST_USER_ID,))
        cur.execute("DELETE FROM users                  WHERE user_id = %s", (TEST_USER_ID,))
        cur.close()
    print("  ✓ Cleanup done")


# ── Step 2: Insert dummy user ─────────────────────────────────────────────────
def insert_user():
    print(f"  Inserting test user (user_id={TEST_USER_ID})...")
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO users (user_id, customer_name, customer_address, customer_city, customer_country, customer_pincode)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id) DO NOTHING
        """, (TEST_USER_ID, TEST_USER_NAME, "123 Test Street", "New York", TEST_COUNTRY, "10001"))
        cur.close()
    print(f"  ✓ User inserted: {TEST_USER_NAME}")


# ── Step 3: Insert test transactions ─────────────────────────────────────────
def insert_transactions():
    print(f"  Inserting {len(TEST_TRANSACTIONS)} test transactions...")
    with get_connection() as conn:
        cur = conn.cursor()
        for txn in TEST_TRANSACTIONS:
            cur.execute("""
                INSERT INTO pdf_transactions
                (user_id, account_number, bank_name, currency, account_type,
                 date, description, beneficiary, debit, credit, balance,
                 transaction_type, amount, category)
                VALUES (%s,%s,%s,%s,%s, CURRENT_DATE,%s,NULL,%s,%s,'N/A',%s,%s,NULL)
            """, (
                TEST_USER_ID,
                TEST_ACCOUNT,
                TEST_BANK,
                "USD",
                "CHECKING",
                txn["description"],
                txn["debit"],
                txn["credit"],
                txn["transaction_type"],
                txn["amount"],
            ))
        cur.execute("""
            INSERT INTO classification_summary (user_id, source_table, last_processed_id)
            VALUES (%s, 'pdf_transactions', 0)
            ON CONFLICT (user_id, source_table) DO UPDATE SET last_processed_id = 0
        """, (TEST_USER_ID,))
        cur.close()
    print(f"  ✓ Transactions inserted")


# ── Step 4: Verify results after pipeline ─────────────────────────────────────
def verify_results():
    print("\n  Verifying DB results...")
    with get_cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT transactionid, description, category, classified_at
            FROM pdf_transactions
            WHERE user_id = %s
            ORDER BY transactionid
        """, (TEST_USER_ID,))
        rows = cur.fetchall()

    print(f"\n  {'ID':<6} {'Category':<22} {'Description':<40} {'Result'}")
    print(f"  {'-'*6} {'-'*22} {'-'*40} {'-'*10}")

    all_passed = True
    for i, row in enumerate(rows):
        expected = TEST_TRANSACTIONS[i]["expected"] if i < len(TEST_TRANSACTIONS) else "unknown"
        got      = row["category"]
        mark     = "✓ PASS" if got == expected else f"✗ FAIL (expected {expected})"
        if got != expected:
            all_passed = False
        print(f"  {row['transactionid']:<6} {str(got):<22} {row['description'][:40]:<40} {mark}")

    print()
    if all_passed:
        print("  ✓ ALL TESTS PASSED")
    else:
        print("  ✗ SOME TESTS FAILED — check classifications above")

    return all_passed


# ── Main ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":

    print("\n" + "="*60)
    print("  DUMMY USER TEST")
    print("="*60)

    print("\n[Step 1] Setup")
    cleanup()
    insert_user()
    insert_transactions()

    print("\n[Step 2] Running Pipeline")
    print("-"*60)
    result = run_pipeline_for_user(TEST_USER_ID)

    print("\n[Step 3] Verification")
    print("-"*60)
    passed = verify_results()

    print("\n[Step 4] Summary")
    print("-"*60)
    print(f"  User        : {TEST_USER_NAME} (user_id={TEST_USER_ID})")
    print(f"  Transactions: {len(TEST_TRANSACTIONS)}")
    print(f"  Expected    :")
    for txn in TEST_TRANSACTIONS:
        print(f"    '{txn['description'][:40]}' → {txn['expected']} via {txn['expected_source']}")

    print()
    if result["success"] and passed:
        print("  ✓ TEST COMPLETE — Pipeline working correctly")
    else:
        print("  ✗ TEST FAILED — Check output above")

    print("\n[Step 5] Cleanup")
    print("-"*60)
    cleanup()
    print("  ✓ Test data removed from DB")
    print("="*60)
