# agents/agent2_classifier.py
# ─────────────────────────────────────────────────────────────────────────────
# Agent 2 — Classifier
#
# Responsibility:
#   - Takes the transaction list from Agent 1
#   - First tries RULES (free, instant, no API call)
#   - If rules can't decide → sends to LLM (OpenAI)
#   - NEVER sends PII to LLM (no account numbers, no customer names)
#   - Only sends: description + country + date
#   - Returns: { transactionid → category } mapping for every transaction
#
# Two-stage classification:
#   Stage 1: Rules Engine  (~60-70% of transactions resolved here for free)
#   Stage 2: LLM Fallback  (remaining ~30-40% sent to OpenAI in one batch)
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import re
import json
from openai import OpenAI
from core.config import (
    OPENAI_API_KEY,
    LLM_BULK_MODEL,
    VALID_CATEGORIES,
    CONFIDENCE_THRESHOLD,
)

client = OpenAI(api_key=OPENAI_API_KEY)


# ═════════════════════════════════════════════════════════════════════════════
# STAGE 1 — RULES ENGINE
# Country-aware regex rules. No API call. Instant. Free.
# Order matters — first match wins. Most specific rules go first.
# ═════════════════════════════════════════════════════════════════════════════

GLOBAL_RULES = [
    # ── Cheque FIRST — before ATM/cash rules so "ATM Check Deposit" → cheque ─
    (r"\bATM\s+check\b",                              "cheque"),    # "ATM Check Deposit"
    (r"\bcheque\s*deposit\b",                         "cheque"),    # "Cheque deposit"
    (r"\bcheque\b",                                   "cheque"),    # any cheque mention
    (r"\bchq\b",                                      "cheque"),    # shorthand
    (r"\bcheck\s*(number|no\.?|#)\b",                 "cheque"),    # "Check Number 1001"
    (r"\bCHECK\s*DEPOSIT\b",                          "cheque"),    # "CHECK DEPOSIT, LARSON"

    # ── Bank Transfers ────────────────────────────────────────────────────────
    (r"\b(NEFT|RTGS|SWIFT|wire\s*transfer|bank\s*transfer|transfer\s*(to|from)|netbank|net\s*banking)\b", "bank_transfer"),
    (r"\b(ACH|CCD|PPD)\b",                            "bank_transfer"),
    (r"\b(direct\s*debit|direct\s*credit)\b",         "bank_transfer"),
    (r"\blocal\s*transfer\b",                         "bank_transfer"),
    (r"\bLN\s*REPAY\b",                               "bank_transfer"),
    (r"\bloan\s*repay(ment)?\b",                      "bank_transfer"),

    # ── Card Payments ─────────────────────────────────────────────────────────
    (r"\bCARD\s*NO\.?\b",                             "card_payment"),
    (r"\b(POS|VISA|MASTERCARD|AMEX|debit\s*card|credit\s*card)\b", "card_payment"),
    (r"\bcard\s*(xx|ending|no\.?)\b",                 "card_payment"),

    # ── Cash Transactions (after cheque rules) ────────────────────────────────
    (r"\bcash\s*machine\b",                           "cash_transaction"),
    (r"\bcash\s*withdrawal\b",                        "cash_transaction"),
    (r"\bcash\s*deposit\b",                           "cash_transaction"),
    (r"\bATM\b",                                      "cash_transaction"),
    (r"\bCASH\b",                                     "cash_transaction"),
    (r"\bwithdrawal\b",                               "cash_transaction"),

    # ── Mobile Payments ───────────────────────────────────────────────────────
    (r"\b(UPI|MPAY|IMPS)\b",                          "mobile"),
    (r"\b(PhonePe|PHONEPE|phone\s*pe)\b",             "mobile"),
    (r"\b(PayTM|PAYTM|paytm)\b",                      "mobile"),
    (r"\b(BHIM|GPay|Google\s*Pay|goog-payment)\b",    "mobile"),
    (r"\b(BharatPe|BHARATPE)\b",                      "mobile"),
    (r"\b(FINO|EKO\s*INDIA)\b",                       "mobile"),

    # ── Online Payments ───────────────────────────────────────────────────────
    (r"\b(PayPal|PAYPAL)\b",                          "online"),
    (r"\b(Amazon|AMAZON|amzn)\b",                     "online"),
    (r"\b(Spotify|SPOTIFY)\b",                        "online"),
    (r"\b(iTunes|ITUNES|apple\s*itunes)\b",           "online"),
    (r"\b(QuickBooks|QUICKBOOKS)\b",                  "online"),
    (r"\b(online|internet|web|e-commerce)\b",         "online"),
    (r"\bAMZN\.COM\b",                                "online"),
    (r"\bWEB\s*TRANSFER\b",                           "online"),
    (r"\bMERCHANT\s*SVS\b",                          "online"),

    # ── Deposits (generic — last resort) ─────────────────────────────────────
    (r"\bdeposit\b",                                  "bank_transfer"),
]

# Country-specific rules — checked BEFORE global rules if country matches
COUNTRY_RULES = {
    "india": [
        (r"\b(UPI|MPAY|IMPS|NEFT|RTGS)\b",           "mobile"),
        (r"\b(PhonePe|PayTM|PAYTM|GPay|BharatPe)\b", "mobile"),
        (r"\b(FINO|EKO)\b",                           "mobile"),
    ],
    "united arab emirates": [
        (r"\bCARD\s*NO\.?\b",                         "card_payment"),
    ],
    "australia": [
        (r"\bCard\s*xx\d+\b",                         "card_payment"),
        (r"\bNetBank\b",                              "bank_transfer"),
    ],
    "usa": [
        (r"\b(ACH|CCD|PPD)\b",                        "bank_transfer"),
        (r"\bPOS\b",                                  "card_payment"),
    ],
    "united states of america": [
        (r"\b(ACH|CCD|PPD)\b",                        "bank_transfer"),
        (r"\bPOS\b",                                  "card_payment"),
    ],
    "venezuela": [
        (r"\bCCD\b",                                  "bank_transfer"),
    ],
    "uk": [
        (r"\bcash\s*machine\b",                       "cash_transaction"),
        (r"\bcheque\b",                               "cheque"),
    ],
}


def apply_rules(description: str, country: str) -> str | None:
    """
    Apply country-aware rules to a transaction description.
    Returns category string if matched, None if no rule matched.
    None means → send to LLM.
    """
    country = (country or "").lower().strip()

    # Check country-specific rules first (more precise)
    country_specific = COUNTRY_RULES.get(country, [])
    for pattern, category in country_specific:
        if re.search(pattern, description, re.IGNORECASE):
            return category

    # Check global rules
    for pattern, category in GLOBAL_RULES:
        if re.search(pattern, description, re.IGNORECASE):
            return category

    return None   # no rule matched → LLM will handle this


# ═════════════════════════════════════════════════════════════════════════════
# STAGE 2 — LLM FALLBACK
# Only called for transactions rules couldn't classify.
# Sent in ONE batch to minimize API calls.
# PII is never sent — only description + country + date.
# ═════════════════════════════════════════════════════════════════════════════

LLM_SYSTEM_PROMPT = """You are a financial transaction classifier for AML (Anti-Money Laundering) analysis.

Classify each transaction into exactly one of these categories:
- bank_transfer    : NEFT, RTGS, wire transfers, ACH, direct debit/credit, loan repayments
- card_payment     : debit/credit card purchases, POS transactions, VISA/Mastercard
- cash_transaction : ATM withdrawals, cash deposits, cash machine transactions
- mobile           : UPI, PayTM, PhonePe, Google Pay, IMPS, mobile wallet payments
- online           : PayPal, Amazon, Spotify, iTunes, web purchases, e-commerce
- cheque           : cheque deposits, check payments, check withdrawals
- undetermined     : cannot be classified with confidence

Rules:
- Base your decision ONLY on the description, country, and date provided
- Never guess — use undetermined if unsure
- Return ONLY valid JSON, no explanation

Input format: list of transactions with id, description, country, date
Output format: {"results": [{"id": 1, "category": "bank_transfer", "confidence": 0.95}, ...]}
"""


def classify_with_llm(transactions: list[dict]) -> dict[int, dict]:
    """
    Send unresolved transactions to OpenAI in one batch.
    Input:  list of transaction dicts (only id, description, country, date sent)
    Output: { transactionid: { "category": "...", "confidence": 0.95 } }
    """
    if not transactions:
        return {}

    # Build safe payload — NO PII
    safe_payload = []
    for txn in transactions:
        safe_payload.append({
            "id"         : txn["transactionid"],
            "description": txn["description"],
            "country"    : txn.get("customer_country", "unknown"),
            "date"       : txn.get("date", ""),
        })

    prompt = f"Classify these {len(safe_payload)} transactions:\n{json.dumps(safe_payload, indent=2)}"

    try:
        response = client.chat.completions.create(
            model       = LLM_BULK_MODEL,
            temperature = 0,
            messages    = [
                {"role": "system", "content": LLM_SYSTEM_PROMPT},
                {"role": "user",   "content": prompt},
            ],
            response_format={"type": "json_object"},
        )

        raw  = response.choices[0].message.content
        data = json.loads(raw)

        result_map = {}
        for item in data.get("results", []):
            txn_id     = item["id"]
            category   = item.get("category", "undetermined")
            confidence = float(item.get("confidence", 0.5))

            if category not in VALID_CATEGORIES:
                category   = "undetermined"
                confidence = 0.0

            result_map[txn_id] = {
                "category"  : category,
                "confidence": confidence,
                "source"    : "llm",
            }

        return result_map

    except Exception as e:
        print(f"  ⚠ LLM call failed: {e}")
        return {
            txn["transactionid"]: {
                "category"  : "undetermined",
                "confidence": 0.0,
                "source"    : "llm_error",
            }
            for txn in transactions
        }


# ═════════════════════════════════════════════════════════════════════════════
# MAIN CLASSIFIER — combines Stage 1 + Stage 2
# ═════════════════════════════════════════════════════════════════════════════

def run_agent2(transactions: list[dict]) -> dict:
    """
    Main entry point for Agent 2.
    Takes transaction list from Agent 1 output.

    Returns:
        {
            "success": True,
            "results": {
                1: { "category": "cheque", "confidence": 1.0, "source": "rules" },
                2: { "category": "bank_transfer", "confidence": 0.92, "source": "llm" },
                ...
            },
            "stats": {
                "total":          59,
                "rules_resolved": 41,
                "llm_resolved":   18,
                "llm_calls":       1,
            },
            "error": None
        }
    """
    if not transactions:
        return {
            "success": True,
            "results": {},
            "stats"  : {"total": 0, "rules_resolved": 0, "llm_resolved": 0, "llm_calls": 0},
            "error"  : None,
        }

    results        = {}
    needs_llm      = []
    rules_resolved = 0

    # ── Stage 1: Rules Engine ─────────────────────────────────────────────────
    print(f"  Stage 1 (Rules): processing {len(transactions)} transactions...")

    for txn in transactions:
        txn_id      = txn["transactionid"]
        description = txn.get("description", "")
        country     = txn.get("customer_country", "")

        category = apply_rules(description, country)

        if category:
            results[txn_id] = {
                "category"  : category,
                "confidence": 1.0,
                "source"    : "rules",
            }
            rules_resolved += 1
        else:
            needs_llm.append(txn)

    print(f"  Stage 1 done: {rules_resolved} resolved by rules, {len(needs_llm)} sent to LLM")

    # ── Stage 2: LLM Fallback ─────────────────────────────────────────────────
    llm_calls = 0
    if needs_llm:
        print(f"  Stage 2 (LLM): sending {len(needs_llm)} transactions to {LLM_BULK_MODEL}...")
        llm_results = classify_with_llm(needs_llm)
        results.update(llm_results)
        llm_calls = 1
        print(f"  Stage 2 done: {len(llm_results)} classified by LLM")

    return {
        "success": True,
        "results": results,
        "stats"  : {
            "total"         : len(transactions),
            "rules_resolved": rules_resolved,
            "llm_resolved"  : len(needs_llm),
            "llm_calls"     : llm_calls,
        },
        "error": None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Quick test — run directly to verify Agent 2 works
# python agents/agent2_classifier.py
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":

    sample_transactions = [
        # BBVA USA — Venezuela
        {"transactionid": 1,  "description": "ATM Check Deposit",                                 "customer_country": "Venezuela",                "date": "2019-10-12"},
        {"transactionid": 2,  "description": "ATM Cash Deposit",                                  "customer_country": "Venezuela",                "date": "2019-10-16"},
        {"transactionid": 3,  "description": "Qwest 2514552154578 CCD ID: 5L854p4521",            "customer_country": "Venezuela",                "date": "2019-10-20"},
        # Commerce Bank — USA
        {"transactionid": 5,  "description": "Deposit Ref Nbr: 130012345",                        "customer_country": "USA",                      "date": "2003-05-15"},
        {"transactionid": 6,  "description": "ATM Withdrawal 1000 Walnut St Kansas City",         "customer_country": "USA",                      "date": "2003-05-18"},
        {"transactionid": 7,  "description": "Check Number 1001 Reference Number 00012576",       "customer_country": "USA",                      "date": "2003-05-12"},
        # Commonwealth — Australia
        {"transactionid": 10, "description": "Transfer to another Bank NetBank Rob Ubank",        "customer_country": "Australia",                "date": "2018-07-02"},
        {"transactionid": 11, "description": "WOOLWORTHS 3149 EASTLA Card xx4521",                "customer_country": "Australia",                "date": "2018-07-03"},
        # Emirates NBD — UAE
        {"transactionid": 20, "description": "CARD NO.443913XXXXXX7816 ARABIAN GRILL RESTAURA",   "customer_country": "United Arab Emirates",     "date": "2024-11-10"},
        # Nationwide — UK
        {"transactionid": 25, "description": "Cash Machine wdl Nationwide",                       "customer_country": "UK",                       "date": "2020-04-06"},
        {"transactionid": 26, "description": "Apple itunes store-GBP ITUNES.COM",                 "customer_country": "UK",                       "date": "2020-04-06"},
        {"transactionid": 27, "description": "Cheque deposit",                                    "customer_country": "UK",                       "date": "2020-04-20"},
        # TD Bank — USA
        {"transactionid": 30, "description": "CHECK DEPOSIT, 59317 LARSON CONTRACTORS",           "customer_country": "United States of America", "date": "2018-07-02"},
        {"transactionid": 31, "description": "ACH DEPOSIT, QUICKBOOKS DEPOSIT 479395622313",      "customer_country": "United States of America", "date": "2018-07-02"},
        {"transactionid": 32, "description": "CCD DEPOSIT, TO MERCHANT SVS DEPOSIT 95821695889", "customer_country": "United States of America", "date": "2018-07-02"},
    ]

    print("Testing Agent 2 — Classifier")
    print("=" * 60)
    print(f"Input: {len(sample_transactions)} transactions")
    print()

    result = run_agent2(sample_transactions)

    if result["success"]:
        print()
        print("Results:")
        print(f"  {'ID':<6} {'Category':<20} {'Conf':>6} {'Source':<10} {'Check':>6}  Description")
        print(f"  {'-'*6} {'-'*20} {'-'*6} {'-'*10} {'-'*6}  {'-'*38}")

        expected = {
            1:  "cheque",           2:  "cash_transaction", 3:  "bank_transfer",
            5:  "bank_transfer",    6:  "cash_transaction", 7:  "cheque",
            10: "bank_transfer",    11: "card_payment",     20: "card_payment",
            25: "cash_transaction", 26: "online",           27: "cheque",
            30: "cheque",           31: "bank_transfer",    32: "bank_transfer",
        }

        all_correct = True
        for txn in sample_transactions:
            tid    = txn["transactionid"]
            res    = result["results"].get(tid, {})
            cat    = res.get("category",   "N/A")
            conf   = res.get("confidence", 0.0)
            source = res.get("source",     "N/A")
            desc   = txn["description"][:38]
            exp    = expected.get(tid, "?")
            mark   = "  ✓" if cat == exp else f"  ✗ exp:{exp}"
            if cat != exp:
                all_correct = False
            print(f"  {tid:<6} {cat:<20} {conf:>6.2f} {source:<10} {mark}  {desc}")

        print()
        stats = result["stats"]
        print(f"Stats:")
        print(f"  Total              : {stats['total']}")
        print(f"  Resolved by rules  : {stats['rules_resolved']} (free, no API call)")
        print(f"  Resolved by LLM    : {stats['llm_resolved']}")
        print(f"  LLM API calls made : {stats['llm_calls']}")
        print()
        if all_correct:
            print("  ✓ All classifications correct — ready for Agent 3")
        else:
            print("  ✗ Some classifications wrong — fix rules before proceeding")
    else:
        print(f"✗ Agent 2 failed: {result['error']}")
