"""Pure functions. No network calls, so they are easy to test.
Every function says "no data" (UNKNOWN) instead of guessing."""
from datetime import datetime, timezone

from . import config as C

ORDER = {"SAFE": 0, "WATCH": 1, "WARNING": 2}


def to_float(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def worst(*statuses):
    known = [s for s in statuses if s in ORDER]
    return max(known, key=lambda s: ORDER[s]) if known else "SAFE"


def peg_check(prices):
    """prices: {source_name: price or None}. A stablecoin should sit near $1.
    With two or more sources, the gap must show in ALL of them before we flag it.
    Single-pool prices are noisy (the USDC price in a SOL pool moves with SOL),
    so one odd source should not trigger a depeg warning."""
    valid = {k: to_float(v) for k, v in prices.items() if to_float(v) is not None}
    if not valid:
        return {"status": "UNKNOWN", "deviation_pct": None, "prices": dict(prices)}
    gaps = [abs(v - 1.0) for v in valid.values()]
    dev = min(gaps) if len(gaps) >= 2 else gaps[0]
    if dev >= C.PEG_WARN:
        status = "WARNING"
    elif dev >= C.PEG_WATCH:
        status = "WATCH"
    else:
        status = "SAFE"
    return {"status": status, "deviation_pct": dev * 100, "prices": valid,
            "widest_gap_pct": max(gaps) * 100}


def _age_days(created):
    try:
        dt = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - dt).total_seconds() / 86400
    except (TypeError, ValueError):
        return None


def best_pool(pools):
    """Pick the pool a seller can really use. Scam pools can report huge fake reserves,
    so we do NOT trust size alone: ignore brand-new pools when older ones exist,
    then prefer the pool with the most real trading volume. Falls back to largest
    reserve only when no volume data is available."""
    cands = []
    for p in pools or []:
        a = p.get("attributes", {})
        reserve = to_float(a.get("reserve_in_usd"))
        if reserve is None:
            continue
        cands.append({
            "name": a.get("name"),
            "address": a.get("address"),
            "reserve_usd": reserve,
            "volume_24h_usd": to_float((a.get("volume_usd") or {}).get("h24")),
            "token_price_usd": to_float(a.get("token_price_usd")),
            "h24_change": to_float((a.get("price_change_percentage") or {}).get("h24")),
            "age_days": _age_days(a.get("pool_created_at")),
        })
    if not cands:
        return None
    mature = [c for c in cands if c["age_days"] is None or c["age_days"] >= C.MIN_POOL_AGE_DAYS]
    pool_set = mature or cands
    with_vol = [c for c in pool_set if c["volume_24h_usd"] is not None]
    if with_vol:
        return max(with_vol, key=lambda c: c["volume_24h_usd"])
    return max(pool_set, key=lambda c: c["reserve_usd"])


def sell_check(amount_usd, reserve_usd):
    """Grounded measure: how big is your sale compared with the pool's liquidity?
    This is not a price simulation. It is the size ratio, which is traceable data."""
    amount = to_float(amount_usd)
    reserve = to_float(reserve_usd)
    if amount is None or not reserve:
        return {"status": "UNKNOWN", "share_pct": None}
    share = amount / reserve
    if share >= C.SELL_WARN:
        status = "WARNING"
    elif share >= C.SELL_WATCH:
        status = "WATCH"
    else:
        status = "SAFE"
    return {"status": status, "share_pct": share * 100}


def token_flags(info_attrs, pools, is_stable=False, coin_id=None):
    """Return a list of flag codes for a token. Empty list means nothing found."""
    flags = []
    info_attrs = info_attrs or {}
    pool = best_pool(pools)
    if not pools:
        flags.append("NO_POOLS")
    elif pool is None:
        flags.append("NO_LIQUIDITY_DATA")
    elif pool["reserve_usd"] < C.THIN_LIQUIDITY_USD:
        flags.append("THIN_LIQUIDITY")
    score = to_float(info_attrs.get("gt_score"))
    if score is not None and score < C.LOW_GT_SCORE:
        flags.append("LOW_SCORE")
    listed = coin_id or info_attrs.get("coingecko_coin_id")
    if not is_stable and not listed:
        flags.append("NOT_LISTED")
    # Only flag authority fields if CoinGecko actually returns them. Never assume.
    for key in ("mint_authority", "freeze_authority"):
        if info_attrs.get(key):
            if is_stable:
                # Company-issued stablecoins (USDC, USDT) can always be frozen. Normal, informational only.
                if "ISSUER_CONTROLS" not in flags:
                    flags.append("ISSUER_CONTROLS")
            else:
                flags.append(key.upper())
    if pool and pool["h24_change"] is not None and abs(pool["h24_change"]) >= C.BIG_SWING_24H:
        flags.append("BIG_SWING")
    return flags


FLAG_SEVERITY = {
    "NO_POOLS": "WARNING",
    "NO_LIQUIDITY_DATA": "WATCH",
    "THIN_LIQUIDITY": "WARNING",
    "LOW_SCORE": "WATCH",
    "NOT_LISTED": "WATCH",
    "IMPERSONATOR": "WARNING",
    "ISSUER_CONTROLS": "SAFE",
    "MINT_AUTHORITY": "WATCH",
    "FREEZE_AUTHORITY": "WATCH",
    "BIG_SWING": "WATCH",
}


def flags_status(flags):
    return worst(*[FLAG_SEVERITY.get(f, "WATCH") for f in flags]) if flags else "SAFE"


def _pick(d, *keys):
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def parse_holdings(resp):
    """Read the wallet balances response defensively.
    Field names are tried in several spellings. Run explore.py with a funded wallet
    and adjust here if your real response differs."""
    attrs = (resp or {}).get("data", {}).get("attributes", {})
    out = []
    for item in attrs.get("balances", []) or []:
        a = item.get("attributes", item)
        token = a.get("token") if isinstance(a.get("token"), dict) else {}
        out.append({
            "address": _pick(a, "token_address", "address", "mint", "contract_address")
                       or _pick(token, "address"),
            "symbol": _pick(a, "symbol", "token_symbol") or _pick(token, "symbol") or "?",
            "name": _pick(a, "name", "token_name") or _pick(token, "name"),
            "amount": to_float(_pick(a, "balance", "amount", "balance_formatted")),
            "value_usd": to_float(_pick(a, "value_usd", "usd_value", "balance_usd")) or 0.0,
            "liquidity_usd": to_float(_pick(a, "total_reserve_in_usd", "liquidity_usd", "liquidity")),
            "coin_id": _pick(a, "coingecko_coin_id"),
            "change_24h": to_float(_pick(a, "h24_price_change_percentage")),
            "type": _pick(a, "token_type", "type"),
        })
    out.sort(key=lambda h: h["value_usd"], reverse=True)
    return out


def is_junk(h):
    """A flagged token worth almost nothing: usually an airdrop or lookalike. Not native coins."""
    return (bool(h.get("flags")) and h.get("status") in ("WATCH", "WARNING")
            and not h.get("native") and (h.get("value_usd") or 0) < C.JUNK_USD)
