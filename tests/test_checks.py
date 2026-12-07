import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from payout_guard.checks import (best_pool, flags_status, parse_holdings,
                                 peg_check, sell_check, token_flags)
from payout_guard.explain import build_brief, flag_text, why_text
from payout_guard.sources import SourceBook


def test_peg_safe_and_warning():
    assert peg_check({"a": 0.999, "b": 1.0003})["status"] == "SAFE"
    assert peg_check({"a": 0.99})["status"] == "WATCH"
    assert peg_check({"a": 0.95})["status"] == "WARNING"
    assert peg_check({"a": None})["status"] == "UNKNOWN"


def test_sell_check_sizes():
    assert sell_check(200, 1_000_000)["status"] == "SAFE"
    assert sell_check(10_000, 1_000_000)["status"] == "WATCH"
    assert sell_check(50_000, 1_000_000)["status"] == "WARNING"
    assert sell_check(200, None)["status"] == "UNKNOWN"


def test_best_pool_picks_deepest():
    pools = [{"attributes": {"name": "A", "reserve_in_usd": "100"}},
             {"attributes": {"name": "B", "reserve_in_usd": "5000"}},
             {"attributes": {"name": "C"}}]
    assert best_pool(pools)["name"] == "B"
    assert best_pool([]) is None


def test_flags_for_scam_like_token():
    pools = [{"attributes": {"name": "X / SOL", "reserve_in_usd": "800",
                             "price_change_percentage": {"h24": "-60"}}}]
    f = token_flags({"gt_score": 20, "coingecko_coin_id": None, "mint_authority": "abc"}, pools)
    assert {"THIN_LIQUIDITY", "LOW_SCORE", "NOT_LISTED", "MINT_AUTHORITY", "BIG_SWING"} <= set(f)
    assert flags_status(f) == "WARNING"


def test_flags_clean_stablecoin():
    pools = [{"attributes": {"name": "USDC / SOL", "reserve_in_usd": "5000000"}}]
    assert token_flags({"gt_score": 79, "coingecko_coin_id": "usd-coin"}, pools, True) == []


def test_no_pools_flag():
    assert "NO_POOLS" in token_flags({"gt_score": 80, "coingecko_coin_id": "x"}, [])


def test_parse_holdings_empty_and_filled():
    assert parse_holdings({"data": {"attributes": {"balances": []}}}) == []
    resp = {"data": {"attributes": {"balances": [
        {"attributes": {"token_address": "AAA", "symbol": "USDC", "value_usd": "12.5"}},
        {"token_address": "BBB", "symbol": "XYZ", "value_usd": "40"}]}}}
    h = parse_holdings(resp)
    assert h[0]["symbol"] == "XYZ" and h[1]["value_usd"] == 12.5


def _fake_report():
    src = SourceBook()
    a = src.add("CoinGecko API /onchain/wallets/{address}/balances")
    return {
        "wallet": "CFovBBVMyFom76jZenjX7PP4cbQoBhpMUQUp8Br2gSkT", "time": "2026-12-03 12:00 UTC",
        "total_usd": 12.5, "ngn_rate": 1364.42, "bal_src": a, "status": "WATCH", "errors": [],
        "holdings": [{"n": 1, "symbol": "USDC", "address": "AAA", "value_usd": 12.5,
                      "status": "SAFE", "flags": [], "pool": None},
                     {"n": 2, "symbol": "JUNK", "address": "BBB", "value_usd": 0.0,
                      "status": "WATCH", "flags": ["NOT_LISTED"], "pool": None, "gt_score": 30.0}],
        "stables": [{"symbol": "USDC", "amount_usd": 12.5, "srcs": [a],
                     "peg": peg_check({"CoinGecko market price": 0.999074, "Onchain pool price": 1.000344}),
                     "sell": sell_check(12.5, 2_000_000),
                     "pool": {"name": "USDC / SOL", "reserve_usd": 2_000_000}}],
        "sources": src,
    }


def test_brief_all_modes_have_sources_and_attribution():
    for mode in ("plain", "detail", "pidgin"):
        text = build_brief(_fake_report(), mode, use_llm=False)
        assert "Data by CoinGecko API" in text
        assert "Sources:" in text and "[1]" in text
        assert "never asks for keys" in text


def test_pidgin_differs_from_plain():
    assert flag_text("NOT_LISTED", "pidgin") != flag_text("NOT_LISTED", "plain")
    assert "E OK" in build_brief(_fake_report(), "pidgin", use_llm=False) or "WATCH AM" in build_brief(_fake_report(), "pidgin", use_llm=False)


def test_why_text():
    assert "JUNK" in why_text(_fake_report(), 2)
    assert "No item with that number" in why_text(_fake_report(), 9)


def _pool(name, reserve, vol=None, created="2025-01-01T00:00:00Z"):
    a = {"name": name, "reserve_in_usd": str(reserve), "pool_created_at": created}
    if vol is not None:
        a["volume_usd"] = {"h24": str(vol)}
    return {"attributes": a}


def test_best_pool_ignores_fake_young_giant_pool():
    from datetime import datetime, timezone, timedelta
    young = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    pools = [_pool("MONERO / USDC", 8_059_268_384, vol=0, created=young),
             _pool("USDC / SOL", 40_000_000, vol=90_000_000)]
    assert best_pool(pools)["name"] == "USDC / SOL"


def test_best_pool_old_zero_volume_giant_loses_to_traded_pool():
    pools = [_pool("FAKE / USDC", 9_000_000_000, vol=0), _pool("USDC / SOL", 5_000_000, vol=2_000_000)]
    assert best_pool(pools)["name"] == "USDC / SOL"


def test_issuer_controls_are_info_for_stablecoins_but_warnings_for_others():
    pools = [_pool("USDC / SOL", 5_000_000, vol=1_000_000)]
    info = {"gt_score": 79, "mint_authority": "circle", "freeze_authority": "circle"}
    f = token_flags(info, pools, is_stable=True, coin_id="usd-coin")
    assert f == ["ISSUER_CONTROLS"] and flags_status(f) == "SAFE"
    g = token_flags(info, pools, is_stable=False, coin_id="some-coin")
    assert "MINT_AUTHORITY" in g and "FREEZE_AUTHORITY" in g and flags_status(g) == "WATCH"


def test_llm_polish_rejects_invented_numbers(monkeypatch):
    from payout_guard import explain, config
    monkeypatch.setattr(config, "LLM_API_KEY", "x")
    facts = "Wallet holds $12.48 and is SAFE."
    monkeypatch.setattr(explain, "_ask_llm", lambda f: "You have $99.00, all fine.")
    assert explain.llm_polish(facts) == facts            # invented number rejected
    monkeypatch.setattr(explain, "_ask_llm", lambda f: "You hold $12.48 and things look fine.")
    assert explain.llm_polish(facts) == "You hold $12.48 and things look fine."
    monkeypatch.setattr(explain, "_ask_llm", lambda f: (_ for _ in ()).throw(RuntimeError("down")))
    assert explain.llm_polish(facts) == facts            # failure falls back to template


def test_peg_needs_all_sources_to_agree():
    assert peg_check({"market": 0.9995, "pool": 0.985})["status"] == "SAFE"      # one noisy source
    assert peg_check({"market": 0.985, "pool": 0.984})["status"] == "WATCH"      # both agree
    assert peg_check({"market": 0.95, "pool": 0.96})["status"] == "WARNING"
    assert peg_check({"market": 0.99})["status"] == "WATCH"                       # single source still works


def test_llm_number_check_ignores_trailing_full_stop(monkeypatch):
    from payout_guard import explain, config
    monkeypatch.setattr(config, "LLM_API_KEY", "x")
    facts = "Wallet holds $12.26 (about N16,630 at N1,357 per USDC). Overall: SAFE."
    monkeypatch.setattr(explain, "_ask_llm", lambda f: "You hold $12.26.")
    assert explain.llm_polish(facts) == "You hold $12.26."
    monkeypatch.setattr(explain, "_ask_llm", lambda f: "About N16,630, which is $12.26. All good.")
    assert explain.llm_polish(facts).startswith("About N16,630")
    monkeypatch.setattr(explain, "_ask_llm", lambda f: "You hold $12.26 and N20,000.")
    assert explain.llm_polish(facts) == facts


def test_headline_rewrite_only_in_plain_mode(monkeypatch):
    from payout_guard import explain
    calls = []
    monkeypatch.setattr(explain, "llm_polish", lambda f, keep=(): calls.append(f) or f)
    explain.build_brief(_fake_report(), "pidgin")
    explain.build_brief(_fake_report(), "detail")
    assert calls == []
    explain.build_brief(_fake_report(), "plain")
    assert len(calls) == 1


def test_llm_cannot_drop_the_risk_label_or_the_estimate_note(monkeypatch):
    from payout_guard import explain, config
    monkeypatch.setattr(config, "LLM_API_KEY", "x")
    facts = "Wallet holds $12.50. Overall: SAFE."
    monkeypatch.setattr(explain, "_ask_llm", lambda f: "You hold $12.50 and it is fine.")
    assert explain.llm_polish(facts, keep=["SAFE"]) == facts              # label missing, rejected
    monkeypatch.setattr(explain, "_ask_llm", lambda f: "You hold $12.50. Status: safe.")
    assert explain.llm_polish(facts, keep=["SAFE"]) == "You hold $12.50. Status: safe."
    monkeypatch.setattr(explain, "llm_polish", lambda f, keep=(): "You hold $12.50, about N17,000.")
    text = explain.build_brief(_fake_report(), "plain")
    assert "Naira figures are estimates." in text


def test_sell_line_marks_what_if_and_peg_line_names_the_agreed_gap():
    from payout_guard.explain import peg_line, sell_line
    st = {"symbol": "USDC", "amount_usd": 500000.0, "held_usd": 11.02,
          "peg": peg_check({"market": 0.9996, "pool": 0.9974}),
          "sell": sell_check(500000, 14_000_000), "pool": {"name": "SOL / USDC", "reserve_usd": 14_000_000}}
    assert "what-if" in sell_line(st, "plain") and "pass wetin" in sell_line(st, "pidgin")
    st["amount_usd"] = 5.0
    assert "what-if" not in sell_line(st, "plain")
    assert "that both prices show" in peg_line(st, "plain")
    assert "Gap from $1:" in peg_line(dict(st, peg=peg_check({"market": 0.9996})), "plain")


def test_brief_has_no_triple_blank_lines():
    text = build_brief(dict(_fake_report(), holdings=[], stables=[]), "plain", use_llm=False)
    assert "\n\n\n" not in text
