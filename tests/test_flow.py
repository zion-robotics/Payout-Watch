import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from payout_guard import db, alerts
from payout_guard.cg import Result
from payout_guard.explain import build_brief
from payout_guard.service import build_report

USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
JUNK = "JunkMint1111111111111111111111111111111111"
W = "CFovBBVMyFom76jZenjX7PP4cbQoBhpMUQUp8Br2gSkT"


class FakeCG:
    def __init__(self, usdc_price=1.0003):
        self.p = usdc_price

    def wallet_balances(self, w, network="solana"):
        return Result({"data": {"attributes": {"balances": [
            {"token_address": USDC, "symbol": "USDC", "value_usd": "250"},
            {"token_address": JUNK, "symbol": "JUNK", "value_usd": "3"}]}}}, "/onchain/wallets/{address}/balances")

    def simple_price(self, ids, vs="usd,ngn"):
        return Result({"usd-coin": {"usd": self.p, "ngn": 1364.42}}, "/simple/price")

    def onchain_price(self, a, network="solana"):
        return Result({"data": {"attributes": {"token_prices": {a: str(self.p)}}}}, "/onchain/simple/token_price")

    def token_info(self, a, network="solana"):
        if a == USDC:
            return Result({"data": {"attributes": {"gt_score": 79, "coingecko_coin_id": "usd-coin"}}}, "/info")
        return Result({"data": {"attributes": {"gt_score": 10, "coingecko_coin_id": None}}}, "/info")

    def token_pools(self, a, network="solana"):
        r = "5000000" if a == USDC else "400"
        return Result({"data": [{"attributes": {"name": "X / SOL", "address": "P", "reserve_in_usd": r}}]}, "/pools")


def test_full_report_and_alerts():
    db.init()
    clean = build_report(RealUsdcCG(), W)                 # real USDC + SOL
    assert alerts.detect(1, clean) == []                  # first sight: baseline only, silent
    rep = build_report(FakeCG(), W)                       # now a junk token shows up
    assert rep["status"] == "WARNING"
    junk = [h for h in rep["holdings"] if h["symbol"] == "JUNK"][0]
    assert {"THIN_LIQUIDITY", "LOW_SCORE", "NOT_LISTED"} <= set(junk["flags"])
    text = build_brief(rep, "pidgin", use_llm=False)
    assert "DANGER" in text and "Data by CoinGecko API" in text
    assert any("JUNK" in m for m in alerts.detect(1, rep))   # new warning fires once
    assert alerts.detect(1, rep) == []                       # no repeat spam
    depeg = build_report(FakeCG(usdc_price=0.95), W)
    assert any("away from $1" in m for m in alerts.detect(1, depeg))  # depeg alert


def test_info_flags_never_alert():
    db.init()
    clean = build_report(RealUsdcCG(), W)
    clean["holdings"][0]["flags"] = []
    assert alerts.detect(3, clean) == []                  # baseline
    clean["holdings"][0]["flags"] = ["ISSUER_CONTROLS"]
    assert alerts.detect(3, clean) == []                  # information only, no alert


def test_sell_amount_override():
    rep = build_report(FakeCG(), W, sell_usd=200000)
    s = rep["stables"][0]["sell"]
    assert s["status"] in ("WATCH", "WARNING")


def test_db_wallet_limit():
    db.init()
    for i in range(3):
        assert db.add_wallet(9, f"A{i}") == "ok"
    assert db.add_wallet(9, "A9") == "limit"


class RealShapeCG(FakeCG):
    """Mimics what the live API returned for a wallet with native SOL, real USDC, and fake USDT."""
    FAKE_USDT = "FakeUsdt11111111111111111111111111111111111"

    def wallet_balances(self, w, network="solana"):
        return Result({"data": {"attributes": {"balances": [
            {"network": "solana", "address": "11111111111111111111111111111111", "token_type": "native",
             "name": "Solana", "symbol": "SOL", "coingecko_coin_id": "solana", "balance": "0.002",
             "value_usd": "0.13", "h24_price_change_percentage": "-10.5", "total_reserve_in_usd": "16065522000.0"},
            {"network": "solana", "address": USDC, "token_type": "spl", "symbol": "USDC",
             "coingecko_coin_id": "usd-coin", "value_usd": "250", "total_reserve_in_usd": "5000000"},
            {"network": "solana", "address": self.FAKE_USDT, "token_type": "spl", "symbol": "USDT",
             "coingecko_coin_id": None, "value_usd": "0.00"}]}}}, "/onchain/wallets/{address}/balances")

    def token_info(self, a, network="solana"):
        if a == USDC:
            return Result({"data": {"attributes": {"gt_score": 79, "coingecko_coin_id": "usd-coin"}}}, "/info")
        if a == self.FAKE_USDT:
            return Result({"data": {"attributes": {"gt_score": 12, "coingecko_coin_id": None}}}, "/info")
        raise AssertionError("native SOL must never be looked up as a token")

    def token_pools(self, a, network="solana"):
        if a not in (USDC, self.FAKE_USDT):
            raise AssertionError("native SOL must never be looked up as a token")
        r = "5000000" if a == USDC else "1"
        return Result({"data": [{"attributes": {"name": "P", "address": "P", "reserve_in_usd": r}}]}, "/pools")


def test_native_sol_is_not_flagged_and_not_looked_up():
    rep = build_report(RealShapeCG(), W)
    sol = [h for h in rep["holdings"] if h["symbol"] == "SOL"][0]
    assert sol["native"] and sol["flags"] == [] and sol["status"] == "SAFE"
    assert not rep["errors"]


def test_fake_usdt_is_impersonator_and_not_peg_checked_as_stable():
    rep = build_report(RealShapeCG(), W)
    fake = [h for h in rep["holdings"] if h["address"] == RealShapeCG.FAKE_USDT][0]
    assert "IMPERSONATOR" in fake["flags"] and fake["status"] == "WARNING"
    assert [s["symbol"] for s in rep["stables"]] == ["USDC"]   # fake USDT excluded
    assert "lookalike" in build_brief(rep, "detail", use_llm=False).lower()


class ManyJunkCG(RealShapeCG):
    """A wallet like the live one: native SOL plus six worthless airdrops and lookalikes."""
    def wallet_balances(self, w, network="solana"):
        items = [{"address": "11111111111111111111111111111111", "token_type": "native", "symbol": "SOL",
                  "coingecko_coin_id": "solana", "value_usd": "0.13"}]
        for i in range(6):
            items.append({"address": f"Junk{i}" + "1" * 38, "token_type": "spl", "symbol": ["FBZ", "FUM", "CHILL", "SOL", "Hawk", "USDT"][i],
                          "coingecko_coin_id": None, "value_usd": "0.00"})
        return Result({"data": {"attributes": {"balances": items}}}, "/onchain/wallets/{address}/balances")

    def token_info(self, a, network="solana"):
        return Result({"data": {"attributes": {"gt_score": 10, "coingecko_coin_id": None,
                                               "mint_authority": "x", "freeze_authority": "y"}}}, "/info")

    def token_pools(self, a, network="solana"):
        return Result({"data": [{"attributes": {"name": "P", "address": "P", "reserve_in_usd": "3"}}]}, "/pools")


def test_junk_is_grouped_overall_ignores_junk_and_fits_telegram():
    from payout_guard.explain import chunk_text
    rep = build_report(ManyJunkCG(), W)
    assert rep["junk_count"] == 6 and rep["status"] == "SAFE"
    for mode in ("plain", "pidgin"):
        text = build_brief(rep, mode, use_llm=False)
        assert len(text) < 3800, len(text)
        assert "lookalike" in text and "/why" in text
    assert len(build_brief(rep, "detail", use_llm=False)) > 3800   # detail shows everything
    assert all(len(c) <= 3800 for c in chunk_text(build_brief(rep, "detail", use_llm=False)))


def test_chunk_text_splits_and_keeps_everything():
    from payout_guard.explain import chunk_text
    text = "\n".join(f"line {i} " + "x" * 50 for i in range(300))
    parts = chunk_text(text, 1000)
    assert len(parts) > 1 and all(len(p) <= 1000 for p in parts)
    assert "\n".join(parts).count("line ") == 300
    assert chunk_text("short") == ["short"]


class RealUsdcCG(FakeCG):
    """A wallet like the live one: real USDC with issuer controls, plus a young fake giant pool."""
    def wallet_balances(self, w, network="solana"):
        return Result({"data": {"attributes": {"balances": [
            {"address": USDC, "token_type": "spl", "symbol": "USDC", "coingecko_coin_id": "usd-coin", "value_usd": "11.02"},
            {"address": "11111111111111111111111111111111", "token_type": "native", "symbol": "SOL",
             "coingecko_coin_id": "solana", "value_usd": "1.46"}]}}}, "/onchain/wallets/{address}/balances")

    def token_info(self, a, network="solana"):
        return Result({"data": {"attributes": {"gt_score": 79, "coingecko_coin_id": "usd-coin",
                                               "mint_authority": "circle", "freeze_authority": "circle"}}}, "/info")

    def token_pools(self, a, network="solana"):
        from datetime import datetime, timezone, timedelta
        young = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return Result({"data": [
            {"attributes": {"name": "MONERO / USDC", "address": "F", "reserve_in_usd": "8059268384",
                            "volume_usd": {"h24": "0"}, "pool_created_at": young}},
            {"attributes": {"name": "USDC / SOL", "address": "R", "reserve_in_usd": "40000000", "token_price_usd": "0.9996",
                            "volume_usd": {"h24": "90000000"}, "pool_created_at": "2025-01-01T00:00:00Z"}}]}, "/pools")


def test_real_usdc_wallet_is_safe_uses_real_pool_and_numbers_sources_cleanly():
    import re
    rep = build_report(RealUsdcCG(), W)
    assert rep["status"] == "SAFE"
    assert rep["stables"][0]["pool"]["name"] == "USDC / SOL"
    peg_prices = rep["stables"][0]["peg"]["prices"]
    assert peg_prices["Pool price (USDC / SOL)"] == 0.9996      # trusted pool price, not the all-pool average
    text = build_brief(rep, "plain", use_llm=False)
    assert "company behind this stablecoin" in text and "WATCH" not in text
    nums = sorted(int(n) for n in re.findall(r"^\[(\d+)\] CoinGecko", text, re.M))
    assert nums == list(range(1, len(nums) + 1))      # no gaps in source numbers
    cited = {int(n) for grp in re.findall(r"\[src ([\d,]+)\]", text) for n in grp.split(",")}
    assert cited <= set(nums)                          # every cited source is listed
