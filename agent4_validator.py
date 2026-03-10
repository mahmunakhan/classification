# agents/agent4_validator.py
# ─────────────────────────────────────────────────────────────────────────────
# Agent 4 — Validator
#
# Responsibility:
#   - Takes combined results from Agent 2 (rules) + Agent 3 (LLM)
#   - Validates every classification before it gets written to DB
#   - Splits into two buckets:
#       valid        → confidence above threshold, safe to write to DB
#       needs_review → low confidence or invalid category, flagged for human
#
# Validation checks:
#   1. Category is in VALID_CATEGORIES list
#   2. Confidence is above CONFIDENCE_THRESHOLD (0.6)
#   3. Description is not empty
#   4. transactionid exists
#
# What it does NOT do:
#   - Does not classify anything
#   - Does not write to DB
#   - Does not re-run LLM
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.config import VALID_CATEGORIES, CONFIDENCE_THRESHOLD


# ═════════════════════════════════════════════════════════════════════════════
# VALIDATION CHECKS
# Each check returns (passed: bool, reason: str)
# ═════════════════════════════════════════════════════════════════════════════

def check_has_transaction_id(txn: dict) -> tuple[bool, str]:
    if not txn.get("transactionid"):
        return False, "missing transactionid"
    return True, ""


def check_has_description(txn: dict) -> tuple[bool, str]:
    desc = txn.get("description", "").strip()
    if not desc:
        return False, "empty description"
    return True, ""


def check_valid_category(txn: dict) -> tuple[bool, str]:
    category = txn.get("category", "")
    if not category:
        return False, "category is empty"
    if category not in VALID_CATEGORIES:
        return False, f"invalid category '{category}' — not in allowed list"
    if category == "undetermined":
        return False, "category is undetermined — needs human review"
    return True, ""


def check_confidence(txn: dict) -> tuple[bool, str]:
    confidence = txn.get("confidence", 0.0)
    if confidence < CONFIDENCE_THRESHOLD:
        return False, f"confidence {confidence:.2f} below threshold {CONFIDENCE_THRESHOLD}"
    return True, ""


# All checks run in order — first failure stops and flags the transaction
ALL_CHECKS = [
    check_has_transaction_id,
    check_has_description,
    check_valid_category,
    check_confidence,
]


def validate_transaction(txn: dict) -> tuple[bool, str]:
    """
    Run all validation checks on a single transaction.

    Returns:
        (True, "")           → passed all checks → valid
        (False, "reason")    → failed a check   → needs_review
    """
    for check in ALL_CHECKS:
        passed, reason = check(txn)
        if not passed:
            return False, reason
    return True, ""


# ═════════════════════════════════════════════════════════════════════════════
# MAIN VALIDATOR
# ═════════════════════════════════════════════════════════════════════════════

def run_agent4(rules_resolved: list[dict], llm_classified: list[dict]) -> dict:
    """
    Main entry point for Agent 4 — Validator.

    Takes:
        rules_resolved  → resolved list from Agent 2
        llm_classified  → classified list from Agent 3

    Returns:
        {
            "success": True,
            "valid": [
                {
                    "transactionid": 1,
                    "category":      "cheque",
                    "confidence":    1.0,
                    "source":        "rules",
                    ... all original fields
                },
                ...
            ],
            "needs_review": [
                {
                    "transactionid": 99,
                    "category":      "undetermined",
                    "confidence":    0.4,
                    "source":        "llm",
                    "review_reason": "confidence 0.40 below threshold 0.6",
                    ... all original fields
                },
                ...
            ],
            "stats": {
                "total":        59,
                "valid":        55,
                "needs_review":  4,
                "from_rules":   41,
                "from_llm":     18,
            },
            "error": None
        }
    """
    # Combine both sources into one list
    all_transactions = rules_resolved + llm_classified

    if not all_transactions:
        return {
            "success"     : True,
            "valid"       : [],
            "needs_review": [],
            "stats"       : {
                "total": 0, "valid": 0, "needs_review": 0,
                "from_rules": 0, "from_llm": 0,
            },
            "error": None,
        }

    valid        = []
    needs_review = []

    print(f"  Agent 4 (Validator): validating {len(all_transactions)} transactions...")

    for txn in all_transactions:
        passed, reason = validate_transaction(txn)

        if passed:
            valid.append(txn)
        else:
            needs_review.append({
                **txn,
                "review_reason": reason,
            })

    # Count by source
    from_rules = sum(1 for t in valid if t.get("source") == "rules")
    from_llm   = sum(1 for t in valid if t.get("source") == "llm")

    print(f"  Agent 4 done: {len(valid)} valid, {len(needs_review)} flagged for review")

    return {
        "success"     : True,
        "valid"       : valid,
        "needs_review": needs_review,
        "stats"       : {
            "total"       : len(all_transactions),
            "valid"       : len(valid),
            "needs_review": len(needs_review),
            "from_rules"  : from_rules,
            "from_llm"    : from_llm,
        },
        "error": None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Quick test
# python agents/agent4_validator.py
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":

    # Simulate Agent 2 resolved output
    rules_resolved = [
        {"transactionid": 1,  "description": "ATM Check Deposit",                   "customer_country": "Venezuela", "category": "cheque",           "confidence": 1.0,  "source": "rules"},
        {"transactionid": 2,  "description": "ATM Cash Deposit",                    "customer_country": "Venezuela", "category": "cash_transaction",  "confidence": 1.0,  "source": "rules"},
        {"transactionid": 3,  "description": "Qwest 2514552154578 CCD ID: 5L854p4", "customer_country": "Venezuela", "category": "bank_transfer",     "confidence": 1.0,  "source": "rules"},
        {"transactionid": 5,  "description": "Deposit Ref Nbr: 130012345",          "customer_country": "USA",       "category": "bank_transfer",     "confidence": 1.0,  "source": "rules"},
        {"transactionid": 6,  "description": "ATM Withdrawal 1000 Walnut St",       "customer_country": "USA",       "category": "cash_transaction",  "confidence": 1.0,  "source": "rules"},
        {"transactionid": 7,  "description": "Check Number 1001 Ref 00012576",      "customer_country": "USA",       "category": "cheque",            "confidence": 1.0,  "source": "rules"},
        {"transactionid": 10, "description": "Transfer to another Bank NetBank",    "customer_country": "Australia", "category": "bank_transfer",     "confidence": 1.0,  "source": "rules"},
        {"transactionid": 11, "description": "WOOLWORTHS 3149 EASTLA Card xx4521",  "customer_country": "Australia", "category": "card_payment",      "confidence": 1.0,  "source": "rules"},
        {"transactionid": 20, "description": "CARD NO.443913XXXXXX7816 ARABIAN",    "customer_country": "UAE",       "category": "card_payment",      "confidence": 1.0,  "source": "rules"},
        {"transactionid": 25, "description": "Cash Machine wdl Nationwide",         "customer_country": "UK",        "category": "cash_transaction",  "confidence": 1.0,  "source": "rules"},
        {"transactionid": 30, "description": "CHECK DEPOSIT, 59317 LARSON",         "customer_country": "USA",       "category": "cheque",            "confidence": 1.0,  "source": "rules"},
        {"transactionid": 31, "description": "ACH DEPOSIT, QUICKBOOKS",             "customer_country": "USA",       "category": "bank_transfer",     "confidence": 1.0,  "source": "rules"},
    ]

    # Simulate Agent 3 LLM output — including some that should fail validation
    llm_classified = [
        {"transactionid": 40, "description": "TESCO Store",          "customer_country": "UK", "category": "card_payment",  "confidence": 0.95, "source": "llm"},
        {"transactionid": 41, "description": "Bank Credit 0000000",  "customer_country": "UK", "category": "bank_transfer", "confidence": 0.95, "source": "llm"},
        {"transactionid": 42, "description": "McDonalds Cirencester","customer_country": "UK", "category": "card_payment",  "confidence": 0.95, "source": "llm"},
        {"transactionid": 43, "description": "Costa Cofee Stroud",   "customer_country": "UK", "category": "card_payment",  "confidence": 0.95, "source": "llm"},
        {"transactionid": 44, "description": "Visa New Look 1793",   "customer_country": "UK", "category": "card_payment",  "confidence": 0.95, "source": "llm"},
        # These should fail validation
        {"transactionid": 50, "description": "Some unknown payment",  "customer_country": "UK", "category": "undetermined",  "confidence": 0.3,  "source": "llm"},
        {"transactionid": 51, "description": "Transfer XYZ",          "customer_country": "UK", "category": "bank_transfer", "confidence": 0.4,  "source": "llm"},
        {"transactionid": 52, "description": "",                       "customer_country": "UK", "category": "card_payment",  "confidence": 0.9,  "source": "llm"},
    ]

    print("Testing Agent 4 — Validator")
    print("=" * 60)
    print(f"Input: {len(rules_resolved)} from rules + {len(llm_classified)} from LLM = {len(rules_resolved) + len(llm_classified)} total")
    print()

    result = run_agent4(rules_resolved, llm_classified)

    if result["success"]:
        print()
        print(f"── VALID ({len(result['valid'])}) — safe to write to DB ──────────────────")
        print(f"  {'ID':<6} {'Category':<20} {'Conf':>6} {'Source':<8}")
        print(f"  {'-'*6} {'-'*20} {'-'*6} {'-'*8}")
        for txn in result["valid"]:
            print(f"  {txn['transactionid']:<6} {txn['category']:<20} {txn['confidence']:>6.2f} {txn['source']:<8}")

        print()
        print(f"── NEEDS REVIEW ({len(result['needs_review'])}) — flagged for human ──────")
        print(f"  {'ID':<6} {'Category':<20} {'Conf':>6} {'Reason'}")
        print(f"  {'-'*6} {'-'*20} {'-'*6} {'-'*35}")
        for txn in result["needs_review"]:
            print(f"  {txn['transactionid']:<6} {txn['category']:<20} {txn['confidence']:>6.2f} {txn['review_reason']}")

        print()
        stats = result["stats"]
        print(f"Stats:")
        print(f"  Total processed : {stats['total']}")
        print(f"  Valid           : {stats['valid']} (going to Agent 5 → DB)")
        print(f"  Needs review    : {stats['needs_review']} (flagged for human)")
        print(f"  From rules      : {stats['from_rules']}")
        print(f"  From LLM        : {stats['from_llm']}")
    else:
        print(f"✗ Agent 4 failed: {result['error']}")
