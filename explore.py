"""Saves the raw wallet balances response so we can check the real field names.
Usage: python explore.py <solana_address>    (writes raw_balances.json; do not commit it)"""
import json
import sys

from payout_guard.cg import CG

if len(sys.argv) < 2:
    raise SystemExit("Usage: python explore.py <solana_address>")
res = CG().wallet_balances(sys.argv[1])
with open("raw_balances.json", "w") as f:
    json.dump(res.data, f, indent=2)
items = res.data.get("data", {}).get("attributes", {}).get("balances", [])
print("holdings found:", len(items))
if items:
    print("first item keys:", list(items[0].keys()))
    print(json.dumps(items[0], indent=2)[:1200])
