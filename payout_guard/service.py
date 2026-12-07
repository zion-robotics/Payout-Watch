"""Builds one report for one wallet. This is the agent's 'work' step."""
from datetime import datetime, timezone

from . import config as C
from .cg import CG, CGError
from .checks import (best_pool, flags_status, is_junk, parse_holdings, peg_check,
                     sell_check, to_float, token_flags, worst)
from .sources import SourceBook


def _gt_token(address):
    return f"https://www.geckoterminal.com/solana/tokens/{address}"


def build_report(cg: CG, wallet: str, sell_usd=None):
    src = SourceBook()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    report = {"wallet": wallet, "time": now, "holdings": [], "stables": [],
              "errors": [], "sell": None, "ngn_rate": None, "ngn_src": None}

    # 1. Holdings
    bal = cg.wallet_balances(wallet)
    bal_src = src.add(f"CoinGecko API {bal.endpoint}")
    holdings = parse_holdings(bal.data)
    report["total_usd"] = sum(h["value_usd"] for h in holdings)
    report["bal_src"] = bal_src

    # 2. Naira rate (CoinGecko market rate, an estimate, not a P2P rate)
    try:
        r = cg.simple_price("usd-coin", "usd,ngn")
        report["ngn_rate"] = to_float(r.data.get("usd-coin", {}).get("ngn"))
        report["ngn_src"] = src.add(f"CoinGecko API {r.endpoint} (USDC/NGN)")
    except CGError as e:
        report["errors"].append(f"Naira rate: {e}")

    # 3. Per-holding checks
    for h in holdings[: C.MAX_HOLDINGS_CHECKED]:
        row = dict(h, flags=[], status="SAFE", n=len(report["holdings"]) + 1,
                   pool=None, gt_score=None, native=False)
        addr = h["address"]
        sym = (h["symbol"] or "").upper()

        # Native coin (SOL): no token page exists, so skip token lookups. Listed by definition.
        if h.get("type") == "native" or addr == C.NATIVE_ADDRESS:
            row["native"] = True
            chg = h.get("change_24h")
            if chg is not None and abs(chg) >= C.BIG_SWING_24H:
                row["flags"], row["status"] = ["BIG_SWING"], "WATCH"
            report["holdings"].append(row)
            continue

        if not addr:
            row["flags"], row["status"] = ["NO_DATA"], "WATCH"
            report["holdings"].append(row)
            continue

        info_attrs, pools = {}, []
        try:
            info = cg.token_info(addr)
            info_attrs = info.data.get("data", {}).get("attributes", {})
            row["info_src"] = src.add(f"CoinGecko API {info.endpoint}", _gt_token(addr))
        except CGError as e:
            report["errors"].append(f"{h['symbol']} info: {e}")
        try:
            pl = cg.token_pools(addr)
            pools = pl.data.get("data", [])
            row["pool_src"] = src.add(f"CoinGecko API {pl.endpoint}", _gt_token(addr))
        except CGError as e:
            report["errors"].append(f"{h['symbol']} pools: {e}")

        coin_id = h.get("coin_id") or info_attrs.get("coingecko_coin_id")
        is_stable = coin_id in C.STABLE_COIN_IDS
        row["flags"] = token_flags(info_attrs, pools, is_stable, coin_id)
        # Lookalike check: uses a famous symbol but CoinGecko does not know this address.
        if sym in C.WELL_KNOWN_SYMBOLS and not coin_id:
            row["flags"].append("IMPERSONATOR")
        row["status"] = flags_status(row["flags"])
        row["pool"] = best_pool(pools)
        row["gt_score"] = to_float(info_attrs.get("gt_score"))

        # 4. Stablecoin peg and cash-out check (real stablecoins only)
        if is_stable:
            prices, prices_src = {}, None
            try:
                p = cg.simple_price(coin_id, "usd")
                prices["CoinGecko market price"] = p.data.get(coin_id, {}).get("usd")
                prices_src = src.add(f"CoinGecko API {p.endpoint} ({coin_id})")
            except CGError as e:
                report["errors"].append(f"{h['symbol']} price: {e}")
            onchain_src = None
            pool_price = (row["pool"] or {}).get("token_price_usd")
            if pool_price is not None:
                # Use the price from the pool we trust. The all-pools average can be pulled
                # around by fake pools, which would cause false depeg alerts.
                prices[f"Pool price ({row['pool']['name']})"] = pool_price
                onchain_src = row.get("pool_src")
            else:
                try:
                    o = cg.onchain_price(addr)
                    tp = o.data.get("data", {}).get("attributes", {}).get("token_prices", {})
                    prices["Onchain pool price"] = tp.get(addr)
                    onchain_src = src.add(f"CoinGecko API {o.endpoint}", _gt_token(addr))
                except CGError as e:
                    report["errors"].append(f"{h['symbol']} onchain price: {e}")
            peg = peg_check(prices)
            amount = sell_usd if sell_usd is not None else h["value_usd"]
            sell = sell_check(amount, (row["pool"] or {}).get("reserve_usd"))
            report["stables"].append({
                "symbol": h["symbol"], "address": addr, "held_usd": h["value_usd"], "peg": peg, "sell": sell, "amount_usd": amount,
                "pool": row["pool"],
                "srcs": list(dict.fromkeys(x for x in (prices_src, onchain_src, row.get("pool_src")) if x)),
            })
            row["status"] = worst(row["status"], peg["status"], sell["status"])
        report["holdings"].append(row)

    material = [r for r in report["holdings"] if not is_junk(r)]
    report["junk_count"] = len(report["holdings"]) - len(material)
    report["status"] = worst(*[r["status"] for r in material]) if material else "SAFE"
    report["sources"] = src
    return report
