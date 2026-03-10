# agents/agent2_rules_classifier.py
# ─────────────────────────────────────────────────────────────────────────────
# Agent 2 — Rules Based Classifier
#
# Responsibility:
#   - Takes transaction list from Agent 1
#   - Applies country-aware regex rules to each transaction description
#   - Resolves ~60-70% of transactions instantly, for free, no API call
#   - Returns two buckets:
#       resolved   → transactions classified by rules (go to Agent 4 Validator)
#       unresolved → transactions rules couldn't classify (go to Agent 3 LLM)
#
# What it does NOT do:
#   - Does not call OpenAI
#   - Does not write to DB
#   - Does not validate results
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import re
from core.config import VALID_CATEGORIES


# ═════════════════════════════════════════════════════════════════════════════
# RULES ENGINE
# Order matters — first match wins. Most specific rules go first.
# ═════════════════════════════════════════════════════════════════════════════

GLOBAL_RULES = [
    # ── Cheque FIRST — before ATM/cash so "ATM Check Deposit" → cheque ───────
    (r"\bATM\s+check\b",                              "cheque"),
    (r"\bcheque\s*deposit\b",                         "cheque"),
    (r"\bcheque\b",                                   "cheque"),
    (r"\bchq\b",                                      "cheque"),
    (r"\bcheck\s*(number|no\.?|#)\b",                 "cheque"),
    (r"\bCHECK\s*DEPOSIT\b",                          "cheque"),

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

# Country-specific rules — checked BEFORE global rules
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


def apply_rules(description: str, country: str) -> tuple[str, str] | tuple[None, None]:
    """
    Apply country-aware rules to a transaction description.
    Returns (category, rule_name) if matched, (None, None) if no rule matched.
    """
    country = (country or "").lower().strip()

    # Country-specific rules first
    for pattern, category in COUNTRY_RULES.get(country, []):
        if re.search(pattern, description, re.IGNORECASE):
            rule_name = f"COUNTRY[{country.upper()}] pattern={pattern}"
            return category, rule_name

    # Global rules
    for pattern, category in GLOBAL_RULES:
        if re.search(pattern, description, re.IGNORECASE):
            rule_name = f"GLOBAL pattern={pattern}"
            return category, rule_name

    return None, None


def run_agent2(transactions: list[dict]) -> dict:
    """
    Main entry point for Agent 2 — Rules Classifier.
    Takes transaction list from Agent 1 output.

    Returns:
        {
            "success": True,
            "resolved": [
                {
                    "transactionid": 1,
                    "category":      "cheque",
                    "confidence":    1.0,
                    "source":        "rules",
                    ... (all original transaction fields)
                },
                ...
            ],
            "unresolved": [
                { ...original transaction dict... },  ← sent to Agent 3 LLM
                ...
            ],
            "stats": {
                "total":      59,
                "resolved":   41,
                "unresolved": 18,
            },
            "error": None
        }
    """
    if not transactions:
        return {
            "success"   : True,
            "resolved"  : [],
            "unresolved": [],
            "stats"     : {"total": 0, "resolved": 0, "unresolved": 0},
            "error"     : None,
        }

    resolved   = []
    unresolved = []

    print(f"  Agent 2 (Rules): processing {len(transactions)} transactions...")

    for txn in transactions:
        description = txn.get("description", "")
        country     = txn.get("customer_country", "")
        category, rule_name = apply_rules(description, country)

        if category:
            resolved.append({
                **txn,                   # keep all original fields
                "category"  : category,
                "confidence": 1.0,
                "source"    : "rules",
                "rule_applied": rule_name,   # which rule matched — display only, not saved to DB
            })
        else:
            unresolved.append(txn)       # pass as-is to Agent 3

    print(f"  Agent 2 done: {len(resolved)} resolved by rules, {len(unresolved)} passed to Agent 3 (LLM)")

    return {
        "success"   : True,
        "resolved"  : resolved,
        "unresolved": unresolved,
        "stats"     : {
            "total"     : len(transactions),
            "resolved"  : len(resolved),
            "unresolved": len(unresolved),
        },
        "error": None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Quick test
# python agents/agent2_rules_classifier.py
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":

    sample_transactions = [
        {"transactionid": 1,  "description": "ATM Check Deposit",                                 "customer_country": "Venezuela",                "date": "2019-10-12"},
        {"transactionid": 2,  "description": "ATM Cash Deposit",                                  "customer_country": "Venezuela",                "date": "2019-10-16"},
        {"transactionid": 3,  "description": "Qwest 2514552154578 CCD ID: 5L854p4521",            "customer_country": "Venezuela",                "date": "2019-10-20"},
        {"transactionid": 5,  "description": "Deposit Ref Nbr: 130012345",                        "customer_country": "USA",                      "date": "2003-05-15"},
        {"transactionid": 6,  "description": "ATM Withdrawal 1000 Walnut St Kansas City",         "customer_country": "USA",                      "date": "2003-05-18"},
        {"transactionid": 7,  "description": "Check Number 1001 Reference Number 00012576",       "customer_country": "USA",                      "date": "2003-05-12"},
        {"transactionid": 10, "description": "Transfer to another Bank NetBank Rob Ubank",        "customer_country": "Australia",                "date": "2018-07-02"},
        {"transactionid": 11, "description": "WOOLWORTHS 3149 EASTLA Card xx4521",                "customer_country": "Australia",                "date": "2018-07-03"},
        {"transactionid": 20, "description": "CARD NO.443913XXXXXX7816 ARABIAN GRILL RESTAURA",   "customer_country": "United Arab Emirates",     "date": "2024-11-10"},
        {"transactionid": 25, "description": "Cash Machine wdl Nationwide",                       "customer_country": "UK",                       "date": "2020-04-06"},
        {"transactionid": 26, "description": "Apple itunes store-GBP ITUNES.COM",                 "customer_country": "UK",                       "date": "2020-04-06"},
        {"transactionid": 27, "description": "Cheque deposit",                                    "customer_country": "UK",                       "date": "2020-04-20"},
        {"transactionid": 30, "description": "CHECK DEPOSIT, 59317 LARSON CONTRACTORS",           "customer_country": "United States of America", "date": "2018-07-02"},
        {"transactionid": 31, "description": "ACH DEPOSIT, QUICKBOOKS DEPOSIT 479395622313",      "customer_country": "United States of America", "date": "2018-07-02"},
        {"transactionid": 32, "description": "CCD DEPOSIT, TO MERCHANT SVS DEPOSIT 95821695889", "customer_country": "United States of America", "date": "2018-07-02"},
        # These two are ambiguous — rules won't catch them → should go to Agent 3
        {"transactionid": 40, "description": "TESCO Store",                                       "customer_country": "UK",                       "date": "2020-04-01"},
        {"transactionid": 41, "description": "Bank Credit 0000000",                               "customer_country": "UK",                       "date": "2020-04-19"},
    ]

    print("Testing Agent 2 — Rules Classifier")
    print("=" * 60)
    print(f"Input: {len(sample_transactions)} transactions")
    print()

    result = run_agent2(sample_transactions)

    if result["success"]:
        print()
        print(f"── RESOLVED by rules ({len(result['resolved'])}) ──────────────────────")
        print(f"  {'ID':<6} {'Category':<20} {'Rule Applied':<45} {'Description'}")
        print(f"  {'-'*6} {'-'*20} {'-'*45} {'-'*38}")
        for txn in result["resolved"]:
            print(f"  {txn['transactionid']:<6} {txn['category']:<20} {txn.get('rule_applied',''):<45} {txn['description'][:38]}")

        print()
        print(f"── UNRESOLVED → going to Agent 3 LLM ({len(result['unresolved'])}) ───")
        print(f"  {'ID':<6} {'Description'}")
        print(f"  {'-'*6} {'-'*38}")
        for txn in result["unresolved"]:
            print(f"  {txn['transactionid']:<6} {txn['description'][:38]}")

        print()
        stats = result["stats"]
        print(f"Stats:")
        print(f"  Total      : {stats['total']}")
        print(f"  Resolved   : {stats['resolved']} (free, no API call)")
        print(f"  Unresolved : {stats['unresolved']} (will go to Agent 3 LLM)")
    else:
        print(f"✗ Agent 2 failed: {result['error']}")
