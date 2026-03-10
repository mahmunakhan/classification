# pipeline.py
# ─────────────────────────────────────────────────────────────────────────────
# AML Classification Pipeline
#
# Connects all 5 agents in sequence for a given user_id:
#
#   Agent 1 → DB Reader          fetch unclassified rows from pdf_transactions
#   Agent 2 → Rules Classifier   resolve ~65% instantly via regex rules
#   Agent 3 → LLM Classifier     resolve remaining ~35% via OpenAI
#   Agent 4 → Validator          validate all results, split valid/needs_review
#   Agent 5 → Persistence        write categories to DB, update summary table
#
# Usage:
#   Run for one user:   python pipeline.py --user_id 1
#   Run for all users:  python pipeline.py --all
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
from datetime import datetime

from agents.agent1_db_reader         import run_agent1
from agents.agent2_rules_classifier  import run_agent2
from agents.agent3_llm_classifier    import run_agent3
from agents.agent4_validator         import run_agent4
from agents.agent5_persistence       import run_agent5
from db.connection                   import get_cursor
import psycopg2.extras


# ─────────────────────────────────────────────────────────────────────────────
# SINGLE USER PIPELINE
# ─────────────────────────────────────────────────────────────────────────────

def run_pipeline_for_user(user_id: int) -> dict:
    """
    Run the full classification pipeline for one user.

    Returns final result dict with category totals for donut chart.
    """
    start_time = datetime.now()
    print(f"\n{'='*60}")
    print(f"Pipeline starting — user_id: {user_id}")
    print(f"Time: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}")

    # ── Agent 1: Fetch unclassified transactions from DB ──────────────────────
    print(f"\n[Agent 1] DB Reader")
    agent1_result = run_agent1(user_id)

    if not agent1_result["success"]:
        return {"success": False, "user_id": user_id, "error": f"Agent 1 failed: {agent1_result['error']}"}

    transactions = agent1_result["transactions"]
    print(f"  Fetched {agent1_result['fetched_count']} unclassified transactions")
    print(f"  Last processed ID was: {agent1_result['last_processed_id']}")

    if not transactions:
        print(f"  No new transactions to classify — skipping pipeline")
        return {
            "success"        : True,
            "user_id"        : user_id,
            "message"        : "No new transactions",
            "category_totals": {},
            "stats"          : {"total": 0},
        }

    # ── Agent 2: Rules-based classification ───────────────────────────────────
    print(f"\n[Agent 2] Rules Classifier")
    agent2_result = run_agent2(transactions)

    if not agent2_result["success"]:
        return {"success": False, "user_id": user_id, "error": f"Agent 2 failed: {agent2_result['error']}"}

    resolved   = agent2_result["resolved"]
    unresolved = agent2_result["unresolved"]

    # ── Agent 3: LLM classification for unresolved ────────────────────────────
    print(f"\n[Agent 3] LLM Classifier")
    agent3_result = run_agent3(unresolved)

    if not agent3_result["success"]:
        return {"success": False, "user_id": user_id, "error": f"Agent 3 failed: {agent3_result['error']}"}

    llm_classified = agent3_result["classified"]

    # ── Agent 4: Validate all results ─────────────────────────────────────────
    print(f"\n[Agent 4] Validator")
    agent4_result = run_agent4(resolved, llm_classified)

    if not agent4_result["success"]:
        return {"success": False, "user_id": user_id, "error": f"Agent 4 failed: {agent4_result['error']}"}

    valid        = agent4_result["valid"]
    needs_review = agent4_result["needs_review"]

    # ── Agent 5: Write to DB ──────────────────────────────────────────────────
    print(f"\n[Agent 5] Persistence")
    agent5_result = run_agent5(user_id, valid, needs_review)

    if not agent5_result["success"]:
        return {"success": False, "user_id": user_id, "error": f"Agent 5 failed: {agent5_result['error']}"}

    # ── Pipeline complete ─────────────────────────────────────────────────────
    elapsed = (datetime.now() - start_time).total_seconds()

    print(f"\n{'='*60}")
    print(f"Pipeline complete — user_id: {user_id} ({elapsed:.2f}s)")
    print(f"{'='*60}")
    print(f"  Fetched          : {agent1_result['fetched_count']}")
    print(f"  Rules resolved   : {agent2_result['stats']['resolved']}")
    print(f"  LLM resolved     : {agent3_result['stats']['classified']}")
    print(f"  Valid → DB       : {agent4_result['stats']['valid']}")
    print(f"  Needs review → DB: {agent4_result['stats']['needs_review']} (saved as undetermined)")
    print(f"  Rows written     : {agent5_result['rows_updated']}")
    print(f"  LLM API calls    : {agent3_result['stats']['llm_calls']}")

    print(f"\n  Category totals (donut chart data):")
    totals = agent5_result["category_totals"]
    for cat, count in totals.items():
        if cat != "total" and count > 0:
            bar = "█" * min(count, 30)
            print(f"    {cat:<20} {count:>4}  {bar}")
    print(f"    {'TOTAL':<20} {totals.get('total', 0):>4}")

    return {
        "success"        : True,
        "user_id"        : user_id,
        "category_totals": agent5_result["category_totals"],
        "stats"          : {
            "fetched"          : agent1_result["fetched_count"],
            "rules_resolved"   : agent2_result["stats"]["resolved"],
            "llm_resolved"     : agent3_result["stats"]["classified"],
            "valid"            : agent4_result["stats"]["valid"],
            "needs_review"     : agent4_result["stats"]["needs_review"],
            "rows_written"     : agent5_result["rows_updated"],
            "llm_calls"        : agent3_result["stats"]["llm_calls"],
            "elapsed_seconds"  : elapsed,
        },
        "error": None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# ALL USERS PIPELINE
# ─────────────────────────────────────────────────────────────────────────────

def get_all_pdf_user_ids() -> list[int]:
    """Fetch all user_ids that have rows in pdf_transactions."""
    with get_cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT DISTINCT user_id
            FROM pdf_transactions
            WHERE category IS NULL
            ORDER BY user_id
        """)
        rows = cur.fetchall()
    return [row["user_id"] for row in rows]


def run_pipeline_for_all_users() -> dict:
    """
    Run the full pipeline for every user that has unclassified transactions.
    """
    print(f"\n{'='*60}")
    print(f"Running pipeline for ALL users")
    print(f"{'='*60}")

    user_ids = get_all_pdf_user_ids()

    if not user_ids:
        print("No users with unclassified transactions found.")
        return {"success": True, "message": "Nothing to process", "results": []}

    print(f"Found {len(user_ids)} users with unclassified transactions: {user_ids}")

    all_results = []
    total_start = datetime.now()

    for user_id in user_ids:
        result = run_pipeline_for_user(user_id)
        all_results.append(result)

    total_elapsed = (datetime.now() - total_start).total_seconds()

    # Summary across all users
    print(f"\n{'='*60}")
    print(f"ALL USERS COMPLETE — {total_elapsed:.2f}s total")
    print(f"{'='*60}")
    print(f"  {'UserID':<8} {'Fetched':>8} {'Written':>8} {'LLM Calls':>10} {'Status'}")
    print(f"  {'-'*8} {'-'*8} {'-'*8} {'-'*10} {'-'*10}")

    for r in all_results:
        if r["success"]:
            s = r.get("stats", {})
            print(f"  {r['user_id']:<8} {s.get('fetched', 0):>8} {s.get('rows_written', 0):>8} {s.get('llm_calls', 0):>10}  ✓")
        else:
            print(f"  {r['user_id']:<8} {'':>8} {'':>8} {'':>10}  ✗ {r.get('error', '')}")

    return {
        "success": True,
        "results": all_results,
        "total_elapsed": total_elapsed,
    }


# ─────────────────────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AML Classification Pipeline")
    group  = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--user_id", type=int, help="Run pipeline for a specific user_id")
    group.add_argument("--all",     action="store_true", help="Run pipeline for all users")
    args = parser.parse_args()

    if args.all:
        run_pipeline_for_all_users()
    else:
        run_pipeline_for_user(args.user_id)
