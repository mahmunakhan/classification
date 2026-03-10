# evaluate.py
# ─────────────────────────────────────────────────────────────────────────────
# AML Pipeline Evaluation
#
# Tests the full pipeline against ground truth labels for all 59 transactions
# across all 6 bank statements from the original JSON data.
#
# Evaluates:
#   1. Agent 2 — Rules accuracy
#   2. Agent 3 — LLM accuracy
#   3. Agent 4 — Validator correctness
#   4. Full pipeline — end-to-end accuracy
#   5. Per-user accuracy breakdown
#   6. Per-category accuracy breakdown
#
# Usage:
#   python evaluate.py
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agents.agent2_rules_classifier import run_agent2
from agents.agent3_llm_classifier   import run_agent3
from agents.agent4_validator        import run_agent4


# ═════════════════════════════════════════════════════════════════════════════
# GROUND TRUTH
# All 59 transactions from the 6 JSON bank statements
# Label assigned based on transaction description + country + banking knowledge
# ═════════════════════════════════════════════════════════════════════════════

GROUND_TRUTH = [

    # ── User 1: John Chosen — BBVA USA — Venezuela (4 transactions) ───────────
    {"transactionid": 1,  "description": "ATM Check Deposit",                                          "customer_country": "Venezuela",                "expected": "cheque"},
    {"transactionid": 2,  "description": "ATM Cash Deposit",                                           "customer_country": "Venezuela",                "expected": "cash_transaction"},
    {"transactionid": 3,  "description": "Qwest 2514552154578 CCD ID: 5L854p4521",                     "customer_country": "Venezuela",                "expected": "bank_transfer"},
    {"transactionid": 4,  "description": "Qwest 2514552154578 CCD ID: 5L854p4521",                     "customer_country": "Venezuela",                "expected": "bank_transfer"},

    # ── User 2: Jane Customer — Commerce Bank — USA (5 transactions) ──────────
    {"transactionid": 5,  "description": "Deposit Ref Nbr: 130012345",                                 "customer_country": "USA",                      "expected": "bank_transfer"},
    {"transactionid": 6,  "description": "ATM Withdrawal 1000 Walnut St Kansas City MO M119 00005678", "customer_country": "USA",                      "expected": "cash_transaction"},
    {"transactionid": 7,  "description": "Check Number 1001 Reference Number 00012576589",             "customer_country": "USA",                      "expected": "cheque"},
    {"transactionid": 8,  "description": "Check Number 1002 Reference Number 00036547854",             "customer_country": "USA",                      "expected": "cheque"},
    {"transactionid": 9,  "description": "Check Number 1003 Reference Number 00094613547",             "customer_country": "USA",                      "expected": "cheque"},

    # ── User 3: Robert Gee — Commonwealth Bank — Australia (10 transactions) ──
    {"transactionid": 10, "description": "DEBIT INTEREST CHARGED on this account to June 30. 2018 is S0.11", "customer_country": "Australia",         "expected": "bank_transfer"},
    {"transactionid": 11, "description": "Transfer to another Bank NetBank Rob Ubank Transfer",        "customer_country": "Australia",                "expected": "bank_transfer"},
    {"transactionid": 12, "description": "Transfer from MCKAY MJ Mick Mckay - Neck hackles.",         "customer_country": "Australia",                "expected": "bank_transfer"},
    {"transactionid": 13, "description": "Direct Debit 000115 COLONIAL MUTUAL 1200180874627741",       "customer_country": "Australia",                "expected": "bank_transfer"},
    {"transactionid": 14, "description": "Loan Repayment LN REPAY694259331",                          "customer_country": "Australia",                "expected": "bank_transfer"},
    {"transactionid": 15, "description": "PETSTOCK HEATHMONT P HEATHMONT AUS Card xx4521 Value Date: 01/07/2018", "customer_country": "Australia",     "expected": "card_payment"},
    {"transactionid": 16, "description": "WOOLWORTHS 3149 EASTLA RINGWOOD AUS Card xx4521 Value Date: 01/07/2018","customer_country": "Australia",     "expected": "card_payment"},
    {"transactionid": 17, "description": "HEATHMONT IGA HEATHMONT AUS Card xx4521 Value Date: 30/06/2018",        "customer_country": "Australia",     "expected": "card_payment"},
    {"transactionid": 18, "description": "POST HEATHMONT LPOHE HEATHMONT CA AUS Card xx4521 Value Date: 29/06/2018","customer_country": "Australia",   "expected": "card_payment"},
    {"transactionid": 19, "description": "FIVE STAR MUSIC PL RINGWOOD VI AUS Card xx4521 Value Date: 28/06/2018", "customer_country": "Australia",     "expected": "card_payment"},

    # ── User 4: Rahul Sharma — Emirates NBD — UAE (7 transactions) ────────────
    {"transactionid": 20, "description": "CARD NO.443913XXXXXX7816 ARABIAN GRILL RESTAURA DUBAI AE 103854XX XX-2024 885344",              "customer_country": "UNITED ARAB EMIRATES", "expected": "card_payment"},
    {"transactionid": 21, "description": "CARD NO.443913XXXXXX7816 BEAUTIFUL PARADISE BEA DUBAI AE 103511XX XX-2024 535291",              "customer_country": "UNITED ARAB EMIRATES", "expected": "card_payment"},
    {"transactionid": 22, "description": "CARD NO.443913XXXXXX7816 BEAUTIFUL PARADISE BEA DUBAI AE 103511XX XX-2024 926685",              "customer_country": "UNITED ARAB EMIRATES", "expected": "card_payment"},
    {"transactionid": 23, "description": "CARD NO.443913XXXXXX7816 NINE STAR SUPER MARKET DUBAI AE 101269XX XX-2024 939248",              "customer_country": "UNITED ARAB EMIRATES", "expected": "card_payment"},
    {"transactionid": 24, "description": "CARD NO.443913XXXXXX7816 WEST ZONE FRESH SUPERM DUBAI AE 900333XX XX-XX-2024 538862",           "customer_country": "UNITED ARAB EMIRATES", "expected": "card_payment"},
    {"transactionid": 25, "description": "CARD NO.443913XXXXXX7816 GRAND TAHERA RESTAURAN DUBAI AE 103509XX XX-XX-2024 872718",           "customer_country": "UNITED ARAB EMIRATES", "expected": "card_payment"},
    {"transactionid": 26, "description": "CARD NO.443913XXXXXX7816 ARABIAN GRILL RESTAURA DUBAI AE 103854XX XX-XX-2024 120145",           "customer_country": "UNITED ARAB EMIRATES", "expected": "card_payment"},

    # ── User 5: Miss Alicia Black — Nationwide — UK (12 transactions) ─────────
    {"transactionid": 27, "description": "Tesco Store",                                                "customer_country": "N/A",                      "expected": "card_payment"},
    {"transactionid": 28, "description": "Cash Machine wdl Nationwide",                               "customer_country": "N/A",                      "expected": "cash_transaction"},
    {"transactionid": 29, "description": "Apple itunes store-GBP ITUNES.COM",                         "customer_country": "N/A",                      "expected": "online"},
    {"transactionid": 30, "description": "Cash Machine wdl Nationwide",                               "customer_country": "N/A",                      "expected": "cash_transaction"},
    {"transactionid": 31, "description": "Apple itunes store- GBP ITUNES.COM",                        "customer_country": "N/A",                      "expected": "online"},
    {"transactionid": 32, "description": "Visa New Look 1793 Stroud",                                  "customer_country": "N/A",                      "expected": "card_payment"},
    {"transactionid": 33, "description": "Costa Cofee Stroud",                                        "customer_country": "N/A",                      "expected": "card_payment"},
    {"transactionid": 34, "description": "McDonalds Cirencester",                                     "customer_country": "N/A",                      "expected": "card_payment"},
    {"transactionid": 35, "description": "Bank Credit 0000000",                                       "customer_country": "N/A",                      "expected": "bank_transfer"},
    {"transactionid": 36, "description": "Cheque deposit",                                            "customer_country": "N/A",                      "expected": "cheque"},
    {"transactionid": 37, "description": "Cheque deposit",                                            "customer_country": "N/A",                      "expected": "cheque"},
    {"transactionid": 38, "description": "Transfer to 00000000",                                      "customer_country": "N/A",                      "expected": "bank_transfer"},

    # ── User 6: KE 2 Contract LLC — TD Bank — USA (21 transactions) ───────────
    {"transactionid": 39, "description": "CHECK DEPOSIT, 59317 LARSON CONTRACTORS",                   "customer_country": "United States of America",  "expected": "cheque"},
    {"transactionid": 40, "description": "CHECK DEPOSIT, 29484 VISION MEDIA INC",                     "customer_country": "United States of America",  "expected": "cheque"},
    {"transactionid": 41, "description": "CHECK DEPOSIT, 3659 A D REAL ESTATE INVESTORS",             "customer_country": "United States of America",  "expected": "cheque"},
    {"transactionid": 42, "description": "CHECK DEPOSIT, 41825 JHACS ELECTRICAL",                     "customer_country": "United States of America",  "expected": "cheque"},
    {"transactionid": 43, "description": "CHECK DEPOSIT, 25208 VIDALES AND SONS",                     "customer_country": "United States of America",  "expected": "cheque"},
    {"transactionid": 44, "description": "DEPOSIT, COUNTER",                                          "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 45, "description": "DEPOSIT, ATM",                                              "customer_country": "United States of America",  "expected": "cash_transaction"},
    {"transactionid": 46, "description": "DEPOSIT, ATM",                                              "customer_country": "United States of America",  "expected": "cash_transaction"},
    {"transactionid": 47, "description": "CCD DEPOSIT, TO MERCHANT SVS DEPOSIT 95821695889",          "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 48, "description": "CCD DEPOSIT, TO MERCHANT SVS DEPOSIT 95821695889",          "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 49, "description": "ACH DEPOSIT, QUICKBOOKS DEPOSIT 479395622313",              "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 50, "description": "CCD DEPOSIT, TO MERCHANT SVS DEPOSIT 95821695889",          "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 51, "description": "ACH DEPOSIT, QUICKBOOKS DEPOSIT 479395622313",              "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 52, "description": "CCD DEPOSIT, TO MERCHANT SVS DEPOSIT 95821695889",          "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 53, "description": "ACH DEPOSIT, QUICKBOOKS DEPOSIT 479395622313",              "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 54, "description": "ACH DEPOSIT, QUICKBOOKS DEPOSIT 479395622313",              "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 55, "description": "CCD DEPOSIT, TO MERCHANT SVS DEPOSIT 958216955889",         "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 56, "description": "ACH DEPOSIT, QUICKBOOKS DEPOSIT 479395622313",              "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 57, "description": "CCD DEPOSIT, TO MERCHANT SVS DEPOSIT 958216955889",         "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 58, "description": "CCD DEPOSIT, TO MERCHANT SVS DEPOSIT 958216955889",         "customer_country": "United States of America",  "expected": "bank_transfer"},
    {"transactionid": 59, "description": "CCD DEPOSIT, TO MERCHANT SVS DEPOSIT 958216955889",         "customer_country": "United States of America",  "expected": "bank_transfer"},
]

# User metadata for reporting
USER_INFO = {
    1:  {"name": "John Chosen",       "bank": "BBVA USA",               "country": "Venezuela"},
    2:  {"name": "Jane Customer",     "bank": "Commerce Bank",          "country": "USA"},
    3:  {"name": "Robert Gee",        "bank": "Commonwealth Bank",      "country": "Australia"},
    4:  {"name": "Rahul Sharma",      "bank": "Emirates NBD",           "country": "UAE"},
    5:  {"name": "Miss Alicia Black", "bank": "Nationwide",             "country": "UK"},
    6:  {"name": "KE 2 Contract LLC", "bank": "TD Bank",                "country": "USA"},
}

# Transaction ID ranges per user
USER_TXN_RANGES = {
    1: range(1,  5),
    2: range(5,  10),
    3: range(10, 20),
    4: range(20, 27),
    5: range(27, 39),
    6: range(39, 60),
}


# ═════════════════════════════════════════════════════════════════════════════
# EVALUATION HELPERS
# ═════════════════════════════════════════════════════════════════════════════

def get_user_id(txn_id: int) -> int:
    for uid, r in USER_TXN_RANGES.items():
        if txn_id in r:
            return uid
    return 0


def evaluate_agent2(ground_truth: list[dict]) -> dict:
    """Evaluate Agent 2 rules classifier against ground truth."""
    result      = run_agent2(ground_truth)
    resolved    = result["resolved"]
    unresolved  = result["unresolved"]

    resolved_ids = {t["transactionid"]: t["category"] for t in resolved}
    gt_map       = {t["transactionid"]: t["expected"] for t in ground_truth}

    correct   = 0
    incorrect = []
    skipped   = []

    for txn in ground_truth:
        tid      = txn["transactionid"]
        expected = txn["expected"]

        if tid in resolved_ids:
            predicted = resolved_ids[tid]
            if predicted == expected:
                correct += 1
            else:
                incorrect.append({
                    "transactionid": tid,
                    "description"  : txn["description"][:50],
                    "expected"     : expected,
                    "predicted"    : predicted,
                })
        else:
            skipped.append(tid)   # sent to LLM — not evaluated here

    resolved_count = len(resolved)
    accuracy       = (correct / resolved_count * 100) if resolved_count > 0 else 0

    return {
        "resolved_count"  : resolved_count,
        "unresolved_count": len(unresolved),
        "correct"         : correct,
        "incorrect"       : incorrect,
        "skipped_to_llm"  : skipped,
        "accuracy"        : accuracy,
        "resolved"        : resolved,
        "unresolved"      : unresolved,
    }


def evaluate_agent3(unresolved: list[dict], gt_map: dict) -> dict:
    """Evaluate Agent 3 LLM classifier against ground truth for unresolved txns."""
    if not unresolved:
        return {
            "classified_count": 0,
            "correct"         : 0,
            "incorrect"       : [],
            "accuracy"        : 100.0,
            "classified"      : [],
        }

    result     = run_agent3(unresolved)
    classified = result["classified"]

    correct   = 0
    incorrect = []

    for txn in classified:
        tid       = txn["transactionid"]
        expected  = gt_map.get(tid, "unknown")
        predicted = txn["category"]

        if predicted == expected:
            correct += 1
        else:
            incorrect.append({
                "transactionid": tid,
                "description"  : txn.get("description", "")[:50],
                "expected"     : expected,
                "predicted"    : predicted,
                "confidence"   : txn.get("confidence", 0),
            })

    accuracy = (correct / len(classified) * 100) if classified else 0

    return {
        "classified_count": len(classified),
        "correct"         : correct,
        "incorrect"       : incorrect,
        "accuracy"        : accuracy,
        "classified"      : classified,
    }


def evaluate_pipeline(agent2_resolved: list[dict], agent3_classified: list[dict], gt_map: dict) -> dict:
    """Evaluate full pipeline end-to-end accuracy."""
    agent4_result = run_agent4(agent2_resolved, agent3_classified)
    valid         = agent4_result["valid"]
    needs_review  = agent4_result["needs_review"]

    all_classified = valid + needs_review
    total          = len(all_classified)
    correct        = 0
    wrong          = []
    undetermined   = []

    for txn in all_classified:
        tid       = txn["transactionid"]
        expected  = gt_map.get(tid, "unknown")
        predicted = txn["category"]

        if predicted == "undetermined":
            undetermined.append({
                "transactionid": tid,
                "description"  : txn.get("description", "")[:50],
                "expected"     : expected,
                "reason"       : txn.get("review_reason", "flagged"),
            })
        elif predicted == expected:
            correct += 1
        else:
            wrong.append({
                "transactionid": tid,
                "description"  : txn.get("description", "")[:50],
                "expected"     : expected,
                "predicted"    : predicted,
                "source"       : txn.get("source", ""),
            })

    classified_count = total - len(undetermined)
    accuracy         = (correct / classified_count * 100) if classified_count > 0 else 0
    overall_accuracy = (correct / total * 100) if total > 0 else 0

    return {
        "total"           : total,
        "correct"         : correct,
        "wrong"           : wrong,
        "undetermined"    : undetermined,
        "accuracy"        : accuracy,
        "overall_accuracy": overall_accuracy,
        "valid"           : valid,
        "needs_review"    : needs_review,
    }


def per_user_accuracy(valid: list[dict], needs_review: list[dict], gt_map: dict) -> dict:
    """Break down accuracy per user."""
    all_txns = valid + needs_review
    user_results = {uid: {"correct": 0, "total": 0, "wrong": []} for uid in USER_INFO}

    for txn in all_txns:
        tid      = txn["transactionid"]
        uid      = get_user_id(tid)
        expected = gt_map.get(tid, "unknown")
        predicted = txn["category"]

        if uid not in user_results:
            continue

        user_results[uid]["total"] += 1
        if predicted == expected:
            user_results[uid]["correct"] += 1
        else:
            user_results[uid]["wrong"].append({
                "transactionid": tid,
                "expected"     : expected,
                "predicted"    : predicted,
            })

    return user_results


def per_category_accuracy(valid: list[dict], needs_review: list[dict], gt_map: dict) -> dict:
    """Break down accuracy per category."""
    from core.config import VALID_CATEGORIES
    cat_results = {cat: {"correct": 0, "total": 0} for cat in VALID_CATEGORIES}

    for txn in (valid + needs_review):
        tid      = txn["transactionid"]
        expected = gt_map.get(tid, "unknown")
        predicted = txn["category"]

        if expected not in cat_results:
            continue

        cat_results[expected]["total"] += 1
        if predicted == expected:
            cat_results[expected]["correct"] += 1

    return cat_results


# ═════════════════════════════════════════════════════════════════════════════
# PRINT HELPERS
# ═════════════════════════════════════════════════════════════════════════════

def print_section(title: str):
    print(f"\n{'═'*60}")
    print(f"  {title}")
    print(f"{'═'*60}")


def accuracy_bar(accuracy: float, width: int = 30) -> str:
    filled = int(accuracy / 100 * width)
    return f"[{'█' * filled}{'░' * (width - filled)}] {accuracy:.1f}%"


# ═════════════════════════════════════════════════════════════════════════════
# MAIN EVALUATION
# ═════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":

    print("\n" + "═" * 60)
    print("  AML PIPELINE EVALUATION")
    print(f"  Total transactions: {len(GROUND_TRUTH)}")
    print(f"  Users: {len(USER_INFO)}")
    print("═" * 60)

    gt_map = {t["transactionid"]: t["expected"] for t in GROUND_TRUTH}

    # ── Evaluate Agent 2 ──────────────────────────────────────────────────────
    print_section("AGENT 2 — Rules Classifier")
    print("  Running rules on all 59 transactions...")
    a2 = evaluate_agent2(GROUND_TRUTH)

    print(f"\n  Resolved by rules : {a2['resolved_count']}/{len(GROUND_TRUTH)}")
    print(f"  Sent to LLM       : {a2['unresolved_count']}")
    print(f"  Correct           : {a2['correct']}/{a2['resolved_count']}")
    print(f"  Accuracy          : {accuracy_bar(a2['accuracy'])}")

    if a2["incorrect"]:
        print(f"\n  ✗ Incorrect classifications ({len(a2['incorrect'])}):")
        for item in a2["incorrect"]:
            print(f"    ID={item['transactionid']:<4} expected={item['expected']:<20} got={item['predicted']:<20} | {item['description']}")
    else:
        print(f"\n  ✓ All rules-resolved transactions classified correctly")

    print(f"\n  Sent to LLM (unresolved by rules):")
    for tid in a2["skipped_to_llm"]:
        txn = next(t for t in GROUND_TRUTH if t["transactionid"] == tid)
        print(f"    ID={tid:<4} expected={txn['expected']:<20} | {txn['description'][:50]}")

    # ── Evaluate Agent 3 ──────────────────────────────────────────────────────
    print_section("AGENT 3 — LLM Classifier")
    if a2["unresolved_count"] == 0:
        print("  No unresolved transactions — LLM not called")
        a3 = {"classified_count": 0, "correct": 0, "incorrect": [], "accuracy": 100.0, "classified": []}
    else:
        print(f"  Sending {a2['unresolved_count']} unresolved transactions to LLM...")
        a3 = evaluate_agent3(a2["unresolved"], gt_map)
        print(f"\n  Classified by LLM : {a3['classified_count']}")
        print(f"  Correct           : {a3['correct']}/{a3['classified_count']}")
        print(f"  Accuracy          : {accuracy_bar(a3['accuracy'])}")

        if a3["incorrect"]:
            print(f"\n  ✗ Incorrect LLM classifications ({len(a3['incorrect'])}):")
            for item in a3["incorrect"]:
                print(f"    ID={item['transactionid']:<4} expected={item['expected']:<20} got={item['predicted']:<20} conf={item['confidence']:.2f} | {item['description']}")
        else:
            print(f"\n  ✓ All LLM-classified transactions classified correctly")

    # ── Evaluate Full Pipeline ────────────────────────────────────────────────
    print_section("FULL PIPELINE — End-to-End Accuracy")
    pipeline = evaluate_pipeline(a2["resolved"], a3["classified"], gt_map)

    print(f"\n  Total transactions    : {pipeline['total']}")
    print(f"  Correctly classified  : {pipeline['correct']}")
    print(f"  Incorrectly classified: {len(pipeline['wrong'])}")
    print(f"  Flagged undetermined  : {len(pipeline['undetermined'])}")
    print(f"\n  Accuracy (classified) : {accuracy_bar(pipeline['accuracy'])}")
    print(f"  Overall accuracy      : {accuracy_bar(pipeline['overall_accuracy'])}")

    if pipeline["wrong"]:
        print(f"\n  ✗ Wrong classifications:")
        for item in pipeline["wrong"]:
            print(f"    ID={item['transactionid']:<4} expected={item['expected']:<20} got={item['predicted']:<20} source={item['source']} | {item['description']}")

    if pipeline["undetermined"]:
        print(f"\n  ⚠ Flagged as undetermined:")
        for item in pipeline["undetermined"]:
            print(f"    ID={item['transactionid']:<4} expected={item['expected']:<20} reason={item['reason']} | {item['description']}")

    # ── Per User Accuracy ─────────────────────────────────────────────────────
    print_section("PER USER ACCURACY")
    user_acc = per_user_accuracy(pipeline["valid"], pipeline["needs_review"], gt_map)

    print(f"\n  {'User':<22} {'Bank':<25} {'Score':<10} Accuracy")
    print(f"  {'-'*22} {'-'*25} {'-'*10} {'-'*34}")
    for uid, info in USER_INFO.items():
        r      = user_acc.get(uid, {"correct": 0, "total": 0, "wrong": []})
        score  = f"{r['correct']}/{r['total']}"
        acc    = (r["correct"] / r["total"] * 100) if r["total"] > 0 else 0
        bar    = accuracy_bar(acc, width=20)
        print(f"  {info['name']:<22} {info['bank']:<25} {score:<10} {bar}")
        if r["wrong"]:
            for w in r["wrong"]:
                print(f"    ✗ ID={w['transactionid']} expected={w['expected']} got={w['predicted']}")

    # ── Per Category Accuracy ─────────────────────────────────────────────────
    print_section("PER CATEGORY ACCURACY")
    cat_acc = per_category_accuracy(pipeline["valid"], pipeline["needs_review"], gt_map)

    print(f"\n  {'Category':<22} {'Score':<10} Accuracy")
    print(f"  {'-'*22} {'-'*10} {'-'*34}")
    for cat, r in cat_acc.items():
        if r["total"] == 0:
            continue
        score = f"{r['correct']}/{r['total']}"
        acc   = (r["correct"] / r["total"] * 100) if r["total"] > 0 else 0
        bar   = accuracy_bar(acc, width=20)
        print(f"  {cat:<22} {score:<10} {bar}")

    # ── Final Verdict ─────────────────────────────────────────────────────────
    print_section("FINAL VERDICT")
    overall = pipeline["overall_accuracy"]
    classified_acc = pipeline["accuracy"]

    print(f"\n  Agent 2 (Rules) accuracy : {a2['accuracy']:.1f}%")
    if a2['unresolved_count'] > 0:
        print(f"  Agent 3 (LLM) accuracy   : {a3['accuracy']:.1f}%")
    print(f"  Pipeline overall         : {overall:.1f}%")
    print(f"  Pipeline (classified)    : {classified_acc:.1f}%")
    print()

    if classified_acc >= 95:
        print("  ✓ EXCELLENT — System is production ready (≥95% accuracy)")
    elif classified_acc >= 90:
        print("  ✓ GOOD — System is reliable, minor improvements possible (≥90%)")
    elif classified_acc >= 80:
        print("  ⚠ ACCEPTABLE — Review incorrect classifications before production")
    else:
        print("  ✗ NEEDS WORK — Accuracy below 80%, review rules and LLM prompt")

    print()
    print("═" * 60)
