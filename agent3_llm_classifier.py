# agents/agent3_llm_classifier.py
# ─────────────────────────────────────────────────────────────────────────────
# Agent 3 — LLM Classifier
#
# Responsibility:
#   - Takes ONLY the unresolved transactions from Agent 2
#   - Sends them to OpenAI in ONE batch call (not one per transaction)
#   - NEVER sends PII — only description + country + date
#   - Returns classified results with confidence scores
#
# What it does NOT do:
#   - Does not handle transactions already resolved by rules
#   - Does not write to DB
#   - Does not validate results
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
from openai import OpenAI
from core.config import (
    OPENAI_API_KEY,
    LLM_BULK_MODEL,
    VALID_CATEGORIES,
)

client = OpenAI(api_key=OPENAI_API_KEY)


# ═════════════════════════════════════════════════════════════════════════════
# LLM SYSTEM PROMPT
# ═════════════════════════════════════════════════════════════════════════════

LLM_SYSTEM_PROMPT = """You are a financial transaction classifier for AML (Anti-Money Laundering) analysis.

Classify each transaction into exactly one of these categories:
- bank_transfer    : NEFT, RTGS, wire transfers, ACH, direct debit/credit, loan repayments, bank credits
- card_payment     : debit/credit card purchases, POS transactions, VISA/Mastercard, physical retail stores (supermarkets, restaurants, cafes, clothing shops, salons, pharmacies, petrol stations)
- cash_transaction : ATM withdrawals, cash deposits, cash machine transactions
- mobile           : UPI, PayTM, PhonePe, Google Pay, IMPS, mobile wallet payments
- online           : PayPal, Amazon, Spotify, iTunes, web purchases, e-commerce — ONLY if clearly internet or app based
- cheque           : cheque deposits, check payments, check withdrawals
- undetermined     : cannot be classified with confidence

Critical rules:
- Base your decision ONLY on the description, country, and date provided
- NEVER use account numbers, customer names, or any other PII in reasoning
- Physical stores (supermarkets, restaurants, cafes, clothing shops) = card_payment NOT online
- online is ONLY for transactions clearly done via internet or app (Amazon, PayPal, Spotify, iTunes etc)
- Never guess — use undetermined if truly unsure
- Return ONLY valid JSON, no explanation text

Input format:
[{"id": 1, "description": "...", "country": "...", "date": "..."}]

Output format:
{"results": [{"id": 1, "category": "bank_transfer", "confidence": 0.95}, ...]}
"""


def classify_with_llm(transactions: list[dict]) -> list[dict]:
    """
    Send unresolved transactions to OpenAI in one batch.

    Input:  list of transaction dicts from Agent 2 unresolved bucket
    Output: list of classified transaction dicts with category + confidence added

    Only sends: id, description, country, date  — NO PII
    """
    if not transactions:
        return []

    # Build safe payload — strip all PII
    safe_payload = []
    for txn in transactions:
        safe_payload.append({
            "id"         : txn["transactionid"],
            "description": txn.get("description", ""),
            "country"    : txn.get("customer_country", "unknown"),
            "date"       : txn.get("date", ""),
        })

    print(f"  Agent 3 (LLM): sending {len(safe_payload)} transactions to {LLM_BULK_MODEL}...")
    print(f"  PII stripped — only description + country + date sent to OpenAI")

    prompt = (
        f"Classify these {len(safe_payload)} transactions:\n"
        f"{json.dumps(safe_payload, indent=2)}"
    )

    try:
        response = client.chat.completions.create(
            model           = LLM_BULK_MODEL,
            temperature     = 0,
            messages        = [
                {"role": "system", "content": LLM_SYSTEM_PROMPT},
                {"role": "user",   "content": prompt},
            ],
            response_format = {"type": "json_object"},
        )

        raw  = response.choices[0].message.content
        data = json.loads(raw)

        # Build a lookup: transactionid → { category, confidence }
        llm_lookup = {}
        for item in data.get("results", []):
            txn_id     = item["id"]
            category   = item.get("category", "undetermined")
            confidence = float(item.get("confidence", 0.5))

            # Reject any category not in our allowed list
            if category not in VALID_CATEGORIES:
                category   = "undetermined"
                confidence = 0.0

            llm_lookup[txn_id] = {
                "category"  : category,
                "confidence": confidence,
            }

        # Merge LLM results back into original transaction dicts
        classified = []
        for txn in transactions:
            tid    = txn["transactionid"]
            result = llm_lookup.get(tid, {"category": "undetermined", "confidence": 0.0})
            classified.append({
                **txn,
                "category"  : result["category"],
                "confidence": result["confidence"],
                "source"    : "llm",
            })

        print(f"  Agent 3 done: {len(classified)} transactions classified by LLM")
        return classified

    except Exception as e:
        print(f"  ⚠ LLM call failed: {e}")
        # On failure mark all as undetermined so pipeline can continue
        return [
            {
                **txn,
                "category"  : "undetermined",
                "confidence": 0.0,
                "source"    : "llm_error",
            }
            for txn in transactions
        ]


def run_agent3(unresolved_transactions: list[dict]) -> dict:
    """
    Main entry point for Agent 3 — LLM Classifier.
    Takes the unresolved list from Agent 2 output.

    Returns:
        {
            "success": True,
            "classified": [
                {
                    "transactionid": 40,
                    "category":      "card_payment",
                    "confidence":    0.88,
                    "source":        "llm",
                    ... (all original transaction fields)
                },
                ...
            ],
            "stats": {
                "total"     : 18,
                "classified": 18,
                "llm_calls" : 1,
            },
            "error": None
        }
    """
    if not unresolved_transactions:
        print("  Agent 3 (LLM): no unresolved transactions — skipping LLM call")
        return {
            "success"   : True,
            "classified": [],
            "stats"     : {"total": 0, "classified": 0, "llm_calls": 0},
            "error"     : None,
        }

    classified = classify_with_llm(unresolved_transactions)

    return {
        "success"   : True,
        "classified": classified,
        "stats"     : {
            "total"     : len(unresolved_transactions),
            "classified": len(classified),
            "llm_calls" : 1,
        },
        "error": None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Quick test
# python agents/agent3_llm_classifier.py
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":

    # Simulate what Agent 2 passes as unresolved
    # These are transactions rules couldn't classify
    unresolved_transactions = [
        {"transactionid": 40, "description": "TESCO Store",          "customer_country": "UK", "date": "2020-04-01"},
        {"transactionid": 41, "description": "Bank Credit 0000000",   "customer_country": "UK", "date": "2020-04-19"},
        {"transactionid": 42, "description": "McDonalds Cirencester", "customer_country": "UK", "date": "2020-04-18"},
        {"transactionid": 43, "description": "Costa Cofee Stroud",    "customer_country": "UK", "date": "2020-04-17"},
        {"transactionid": 44, "description": "Visa New Look 1793 Stroud", "customer_country": "UK", "date": "2020-04-11"},
    ]

    print("Testing Agent 3 — LLM Classifier")
    print("=" * 60)
    print(f"Input: {len(unresolved_transactions)} unresolved transactions from Agent 2")
    print()

    result = run_agent3(unresolved_transactions)

    if result["success"]:
        print()
        print(f"── CLASSIFIED by LLM ({len(result['classified'])}) ─────────────────────")
        print(f"  {'ID':<6} {'Category':<20} {'Confidence':>10}  Description")
        print(f"  {'-'*6} {'-'*20} {'-'*10}  {'-'*35}")
        for txn in result["classified"]:
            print(f"  {txn['transactionid']:<6} {txn['category']:<20} {txn['confidence']:>10.2f}  {txn['description'][:35]}")

        print()
        stats = result["stats"]
        print(f"Stats:")
        print(f"  Total sent to LLM  : {stats['total']}")
        print(f"  Classified by LLM  : {stats['classified']}")
        print(f"  LLM API calls made : {stats['llm_calls']}")
    else:
        print(f"✗ Agent 3 failed: {result['error']}")
