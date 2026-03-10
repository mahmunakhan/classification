# agents/rule.py
# ─────────────────────────────────────────────────────────────────────────────
# Standalone rule-based classifier for a single bank statement JSON file
# Supports individual bank files (separate JSONs) and combined multi-bank file
#
# Usage:
#   python agents\rule.py
# ─────────────────────────────────────────────────────────────────────────────

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import re
import json
from collections import Counter
from core.config import VALID_CATEGORIES


# ═════════════════════════════════════════════════════════════════════════════
# RULES ENGINE
# ═════════════════════════════════════════════════════════════════════════════

GLOBAL_RULES = [
    # ── Cheque FIRST ─────────────────────────────────────────────────────────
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

    # ── Cash Transactions ─────────────────────────────────────────────────────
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

    # ── Deposits (generic last resort) ────────────────────────────────────────
    (r"\bdeposit\b",                                  "bank_transfer"),
]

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


def apply_rules(description: str, country: str):
    country = (country or "").lower().strip()

    for pattern, category in COUNTRY_RULES.get(country, []):
        if re.search(pattern, description, re.IGNORECASE):
            rule_name = f"COUNTRY[{country.upper()}] pattern={pattern}"
            return category, rule_name

    for pattern, category in GLOBAL_RULES:
        if re.search(pattern, description, re.IGNORECASE):
            rule_name = f"GLOBAL pattern={pattern}"
            return category, rule_name

    return None, None


def run_agent2(transactions):
    if not transactions:
        return {"success": True, "resolved": [], "unresolved": [],
                "stats": {"total": 0, "resolved": 0, "unresolved": 0}, "error": None}

    resolved   = []
    unresolved = []

    print(f"  Agent 2 (Rules): processing {len(transactions)} transactions...")

    for txn in transactions:
        description = txn.get("description", "")
        country     = txn.get("customer_country", "")
        category, rule_name = apply_rules(description, country)

        if category:
            resolved.append({
                **txn,
                "category"    : category,
                "confidence"  : 1.0,
                "source"      : "rules",
                "rule_applied": rule_name,
            })
        else:
            unresolved.append(txn)

    print(f"  Agent 2 done: {len(resolved)} resolved by rules, {len(unresolved)} passed to LLM")

    return {
        "success"   : True,
        "resolved"  : resolved,
        "unresolved": unresolved,
        "stats"     : {"total": len(transactions), "resolved": len(resolved), "unresolved": len(unresolved)},
        "error"     : None,
    }


# ═════════════════════════════════════════════════════════════════════════════
# FILE PARSER
# Handles both individual bank files and combined multi-bank files
# ═════════════════════════════════════════════════════════════════════════════

def parse_multi_json_file(file_path: str) -> list[dict]:
    """
    Reads a bank statement JSON file.
    Handles two formats:
      1. Individual file : {"success": true, "data": {...}}
      2. Combined file   : multiple JSON blocks in one file
    """
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        raw = f.read()

    statements = []

    # ── Try 1: Clean single JSON file (individual bank files) ────────────────
    try:
        parsed = json.loads(raw)
        if "data" in parsed:
            statements.append(parsed["data"])
            return statements
        elif "bank_name" in parsed:
            statements.append(parsed)
            return statements
    except json.JSONDecodeError:
        pass

    # ── Try 2: Multi-bank combined file ──────────────────────────────────────
    cleaned = raw.replace('""', '"')
    blocks  = []
    depth   = 0
    start   = -1

    for i, ch in enumerate(cleaned):
        if ch == '{':
            if depth == 0:
                start = i
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0 and start != -1:
                blocks.append(cleaned[start:i+1])
                start = -1

    for block in blocks:
        try:
            parsed = json.loads(block)
            if "data" in parsed:
                statements.append(parsed["data"])
            elif "bank_name" in parsed:
                statements.append(parsed)
        except json.JSONDecodeError:
            continue

    return statements


# ═════════════════════════════════════════════════════════════════════════════
# MAIN — change file_path and TARGET_BANK only
# ═════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":

    # ── CHANGE THESE TWO VALUES ───────────────────────────────────────────────
    file_path   = r"D:\work\growhut\project\statements\axis_bank.json"
    TARGET_BANK = "AXIS BANK"
    # ─────────────────────────────────────────────────────────────────────────
    # File name → TARGET_BANK reference:
    #   axis_bank.json              → "AXIS BANK"
    #   bbva_usa.json               → "BBVA USA"
    #   commerce_bank.json          → "Commerce Bank"
    #   commonwealth_bank.json      → "Commonwealth Bank of Australia"
    #   contract_llc_td_bank.json   → "TD Bank"
    #   emirates_nbd.json           → "Emirates NBD"
    #   nationwide_bank.json        → "Nationwide Building Society"
    #   punjab_national_bank.json   → "Punjab National Bank"
    #   tcf_national_bank.json      → "TCF NATIONAL BANK"
    #   uco_bank.json               → "UCO BANK"
    # ─────────────────────────────────────────────────────────────────────────

    print(f"Loading file: {file_path}")
    print(f"Looking for: {TARGET_BANK}")
    print()

    statements = parse_multi_json_file(file_path)

    if not statements:
        print("ERROR: Could not parse any bank statements from file.")
        print("Check that the file exists and is not empty.")
        exit()

    print(f"Found {len(statements)} bank statement(s) in file:")
    for s in statements:
        print(f"  - {s.get('bank_name', 'Unknown')} | {s.get('customer_name', '')} | {len(s.get('transactions', []))} txns")

    print()

    # Find target bank
    target_data = None
    for s in statements:
        if TARGET_BANK.lower() in s.get("bank_name", "").lower():
            target_data = s
            break

    if not target_data:
        print(f"ERROR: Bank '{TARGET_BANK}' not found.")
        print("Check the bank name spelling from the list above.")
        exit()

    # Build transactions list
    transactions = []
    for i, txn in enumerate(target_data.get("transactions", []), start=1):
        transactions.append({
            "transactionid"   : i,
            "description"     : txn.get("description", ""),
            "customer_country": target_data.get("customer_country", ""),
            "date"            : txn.get("date", ""),
        })

    print(f"{'='*60}")
    print(f"Bank     : {target_data.get('bank_name', '')}")
    print(f"Customer : {target_data.get('customer_name', '')}")
    print(f"Country  : {target_data.get('customer_country', '')}")
    print(f"Period   : {target_data.get('statement_period', '')}")
    print(f"Loaded   : {len(transactions)} transactions")
    print(f"{'='*60}")
    print()

    result = run_agent2(transactions)

    if result["success"]:
        print()
        print(f"── RESOLVED by rules ({len(result['resolved'])}) ──────────────────────")
        print(f"  {'ID':<6} {'Category':<22} {'Description'}")
        print(f"  {'-'*6} {'-'*22} {'-'*42}")
        for txn in result["resolved"]:
            print(f"  {txn['transactionid']:<6} {txn['category']:<22} {txn['description'][:42]}")

        if result["unresolved"]:
            print()
            print(f"── UNRESOLVED → needs LLM ({len(result['unresolved'])}) ─────────────")
            print(f"  {'ID':<6} {'Description'}")
            print(f"  {'-'*6} {'-'*42}")
            for txn in result["unresolved"]:
                print(f"  {txn['transactionid']:<6} {txn['description'][:42]}")

        # ── CATEGORY COUNT SUMMARY ────────────────────────────────────────────
        counts           = Counter(txn["category"] for txn in result["resolved"])
        categories       = ["bank_transfer", "card_payment", "cash_transaction", "mobile", "online", "cheque"]
        total_resolved   = result["stats"]["resolved"]
        total_unresolved = result["stats"]["unresolved"]
        total_all        = result["stats"]["total"]

        print()
        print(f"── CATEGORY COUNT SUMMARY ───────────────────────────────────")
        for cat in categories:
            count = counts.get(cat, 0)
            bar   = "█" * min(count, 50)
            print(f"  {cat:<22} : {count:>4}  {bar}")

        print()
        print(f"  {'─'*44}")
        print(f"  {'Resolved by rules':<22} : {total_resolved:>4}  (free, no API)")
        print(f"  {'Needs LLM':<22} : {total_unresolved:>4}")
        print(f"  {'TOTAL':<22} : {total_all:>4}")
        print(f"  {'─'*44}")
        print(f"  Bank     : {target_data.get('bank_name', '')}")
        print(f"  Customer : {target_data.get('customer_name', '')}")
        print(f"  Period   : {target_data.get('statement_period', '')}")