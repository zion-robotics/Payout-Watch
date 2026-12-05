"""Shows the pools CoinGecko returns for a token, so you can see which one we would trust.
Usage: python explore_pools.py <token_mint_address>"""
import sys

from payout_guard.cg import CG
from payout_guard.checks import best_pool

if len(sys.argv) < 2:
    raise SystemExit("Usage: python explore_pools.py <token_mint_address>")
res = CG().token_pools(sys.argv[1])
pools = res.data.get("data", [])
print("pools returned:", len(pools))
for p in pools[:10]:
    a = p["attributes"]
    print(f"{a.get('name'):28} reserve=${a.get('reserve_in_usd')}  vol24h=${(a.get('volume_usd') or {}).get('h24')}  created={a.get('pool_created_at')}")
chosen = best_pool(pools)
print("\nWe would use:", chosen and (chosen["name"], chosen["reserve_usd"], chosen["volume_24h_usd"]))
