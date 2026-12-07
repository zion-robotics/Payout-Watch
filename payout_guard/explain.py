"""Turns a report into text. Three modes: plain, detail, pidgin.
Everything is template-based, so every number comes from the report.
An optional LLM may only rewrite the one-line summary, and is rejected
if it introduces any number that was not in the facts."""
import logging
import re

import requests

from . import config as C
from .checks import FLAG_SEVERITY, is_junk

log = logging.getLogger("payout_guard")
MODES = ("plain", "detail", "pidgin")

FLAGS = {
    "NO_POOLS": {
        "plain": "Nobody can easily buy or sell this token. Do not rely on it.",
        "detail": "No trading pools found for this token, so no market price or exit route.",
        "pidgin": "Dis token no get place wey person fit sell am. No trust am.",
    },
    "NO_LIQUIDITY_DATA": {
        "plain": "We could not read how much money is in this token's pools.",
        "detail": "Pools exist but reserve data is missing. Treat liquidity as unknown.",
        "pidgin": "We no fit see how much money dey inside di pool for dis token.",
    },
    "THIN_LIQUIDITY": {
        "plain": "Very little money sits in this token's pools. Selling could be hard.",
        "detail": "Deepest pool is below the thin-liquidity threshold, so exits can move the price.",
        "pidgin": "Small money dey inside dis token pool. E fit hard to sell am.",
    },
    "LOW_SCORE": {
        "plain": "GeckoTerminal gives this token a low safety score.",
        "detail": "GeckoTerminal score is below the safety threshold. Check holders and age.",
        "pidgin": "GeckoTerminal give dis token low safety score. Be careful.",
    },
    "NOT_LISTED": {
        "plain": "CoinGecko does not list this token. It may be an unknown airdrop.",
        "detail": "No CoinGecko coin ID is attached to this token address.",
        "pidgin": "CoinGecko no know dis token. E fit be airdrop wey you no ask for.",
    },
    "IMPERSONATOR": {
        "plain": "This token copies the name of a well-known coin but is not the real one. Do not trust it.",
        "detail": "Symbol matches a well-known token, but this address has no CoinGecko listing. A common lookalike scam pattern.",
        "pidgin": "Dis token dey use name of popular coin but no be di real one. No trust am.",
    },
    "ISSUER_CONTROLS": {
        "plain": "The company behind this stablecoin can freeze or create tokens. This is normal for USDC and USDT.",
        "detail": "Mint or freeze authority is set, which is expected for company-issued stablecoins.",
        "pidgin": "Di company wey dey run dis stablecoin fit freeze am or make more. E normal for USDC and USDT.",
    },
    "MINT_AUTHORITY": {
        "plain": "The creator can still make more of this token.",
        "detail": "A mint authority is set, so supply can be increased.",
        "pidgin": "Di person wey create dis token fit still make more.",
    },
    "FREEZE_AUTHORITY": {
        "plain": "The creator can freeze this token in your wallet.",
        "detail": "A freeze authority is set, so balances can be frozen.",
        "pidgin": "Di creator fit freeze dis token inside your wallet.",
    },
    "BIG_SWING": {
        "plain": "The price moved a lot in the last 24 hours.",
        "detail": "24h price change in the deepest pool exceeds the swing threshold.",
        "pidgin": "Di price jump up or down well well for 24 hours.",
    },
    "NO_DATA": {
        "plain": "We could not read this token's address, so it was not checked.",
        "detail": "Balance entry had no token address. No checks were run.",
        "pidgin": "We no see di address for dis token, so we no check am.",
    },
}

LABEL = {
    "plain": {"SAFE": "SAFE", "WATCH": "WATCH", "WARNING": "WARNING", "UNKNOWN": "NO DATA"},
    "detail": {"SAFE": "SAFE", "WATCH": "WATCH", "WARNING": "WARNING", "UNKNOWN": "NO DATA"},
    "pidgin": {"SAFE": "E OK", "WATCH": "WATCH AM", "WARNING": "DANGER", "UNKNOWN": "NO DATA"},
}


def flag_text(code, mode="plain"):
    return FLAGS.get(code, {}).get(mode, code)


def money(x):
    return "no data" if x is None else f"${x:,.2f}"


def naira(usd, rate):
    return None if usd is None or not rate else f"N{usd * rate:,.0f}"


def short(addr):
    return addr if not addr or len(addr) < 12 else f"{addr[:4]}...{addr[-4:]}"


def peg_line(s, mode):
    peg = s["peg"]
    lab = LABEL[mode][peg["status"]]
    if peg["status"] == "UNKNOWN":
        return f"{s['symbol']}: no price data right now. Peg not checked."
    parts = ", ".join(f"${v:.4f} ({k})" for k, v in peg["prices"].items())
    dev = peg["deviation_pct"]
    both = len(peg["prices"]) >= 2        # with two prices, the gap shown is the one both agree on
    if mode == "pidgin":
        word = "Gap from $1 wey both prices show na" if both else "Gap from $1 na"
        return f"{s['symbol']}: {parts}. {word} {dev:.2f}%. {lab}."
    word = "Gap from $1 that both prices show:" if both else "Gap from $1:"
    return f"{s['symbol']}: {parts}. {word} {dev:.2f}%. {lab}."


def sell_line(s, mode):
    sell, pool = s["sell"], s["pool"]
    if sell["status"] == "UNKNOWN" or not pool:
        return f"Cash-out {s['symbol']}: no liquidity data, so size could not be checked."
    lab = LABEL[mode][sell["status"]]
    txt = (f"Cash-out {s['symbol']}: selling {money(s['amount_usd'])} is "
           f"{sell['share_pct']:.3f}% of the deepest pool ({pool['name']}, "
           f"{money(pool['reserve_usd'])} liquidity). {lab}.")
    held = s.get("held_usd")
    if held is not None and s["amount_usd"] is not None and s["amount_usd"] > held * 1.0001:
        if mode == "pidgin":
            txt += f" Dis amount pass wetin dey di wallet ({money(held)}), so na just 'what if'."
        else:
            txt += f" This is more than the {money(held)} this wallet holds, so treat it as a what-if."
    return txt


JUNK = {
    "plain": "Junk tokens worth under $0.05 (ignore them): {names}. Do not trade, swap, or approve anything with them. Use /why <number> for details.",
    "detail": "Junk tokens worth under $0.05: {names}. Use /why <number> for details.",
    "pidgin": "Junk tokens wey no reach $0.05: {names}. No trade, no swap, no approve anything wit dem. Use /why <number> to see why.",
}


def chunk_text(text, limit=None):
    """Split long text on line breaks so each piece fits in one Telegram message."""
    limit = limit or C.TELEGRAM_CHUNK
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(line[:limit])
            line = line[limit:]
        if len(cur) + len(line) + 1 > limit and cur:
            parts.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        parts.append(cur)
    return [p.rstrip("\n") for p in parts]


def headline_facts(r, mode):
    rate = r.get("ngn_rate")
    total_ng = naira(r["total_usd"], rate)
    lab = LABEL[mode][r["status"]]
    f = f"Wallet {short(r['wallet'])} holds {money(r['total_usd'])}"
    if total_ng:
        f += f" (about {total_ng} at N{rate:,.0f} per USDC, an estimate)"
    f += f". Overall: {lab}."
    if r.get("junk_count"):
        f += f" Plus {r['junk_count']} junk token(s) to ignore."
    return f


def _ask_llm(facts):
    system = ("Rewrite the user's text in one or two simple sentences. "
              "Keep every number exactly as given. Add no new facts or numbers.")
    if C.LLM_PROVIDER == "gemini":
        resp = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{C.LLM_MODEL}:generateContent",
            headers={"x-goog-api-key": C.LLM_API_KEY, "content-type": "application/json"},
            json={"systemInstruction": {"parts": [{"text": system}]},
                  "contents": [{"parts": [{"text": facts}]}]},
            timeout=25,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    resp = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": C.LLM_API_KEY, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": C.LLM_MODEL, "max_tokens": 200, "system": system,
              "messages": [{"role": "user", "content": facts}]},
        timeout=25,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Anthropic HTTP {resp.status_code}: {resp.text[:200]}")
    return resp.json()["content"][0]["text"].strip()


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")   # a number never includes a trailing full stop


def numbers_in(text):
    return {n.rstrip(",") for n in _NUM.findall(text)}


def llm_polish(facts, keep=()):
    """Optional. Rewrites the headline in simple words.
    Rejected if it adds a number or drops any word in `keep` (the risk label must survive)."""
    if not C.LLM_API_KEY:
        return facts
    try:
        out = _ask_llm(facts)
    except Exception as e:
        log.warning("LLM headline skipped: %s", e)
        return facts
    if not numbers_in(out) <= numbers_in(facts):
        log.warning("LLM headline rejected: it added numbers that were not in the data")
        return facts
    missing = [w for w in keep if w.lower() not in out.lower()]
    if missing:
        log.warning("LLM headline rejected: it dropped %s", missing)
        return facts
    return out


def build_brief(r, mode="plain", use_llm=True):
    mode = mode if mode in MODES else "plain"
    facts = headline_facts(r, mode)
    src = r["sources"]
    # Which sources does this brief cite? In detail mode all of them; otherwise only the ones shown.
    if mode == "detail":
        only, mapping = None, None
    else:
        only = {r["bal_src"]} | ({r["ngn_src"]} if r.get("ngn_src") else set())
        for s_ in r["stables"]:
            only |= set(s_["srcs"])
        mapping = {old: i + 1 for i, old in enumerate(sorted(only))}
    m = (lambda i: mapping.get(i, i)) if mapping else (lambda i: i)

    headline = facts
    if use_llm and mode == "plain":
        headline = llm_polish(facts, keep=[LABEL["plain"][r["status"]]])
        if r.get("ngn_rate") and "estimate" not in headline.lower():
            headline += " Naira figures are estimates."
    lines = ["Payout Watch brief", headline, ""]
    junk = [h for h in r["holdings"] if is_junk(h)] if mode != "detail" else []
    shown = [h for h in r["holdings"] if h not in junk]
    if shown:
        lines.append("Holdings:")
        for h in shown:
            lab = LABEL[mode][h["status"]]
            ng = naira(h["value_usd"], r.get("ngn_rate"))
            tag = f"[{h['n']}] {h['symbol']}: {money(h['value_usd'])}" + (f" / {ng}" if ng else "")
            lines.append(f"{tag} - {lab} [src {m(r['bal_src'])}]")
            for code in h["flags"]:
                mark = "i" if FLAG_SEVERITY.get(code, "WATCH") == "SAFE" else "!"
                lines.append(f"    {mark} {flag_text(code, mode)}")
    elif not junk:
        lines.append("No tokens found in this wallet.")
    if junk:
        names = ", ".join(
            f"[{h['n']}] {h['symbol']}" + (" (lookalike)" if "IMPERSONATOR" in h["flags"] else "")
            for h in junk)
        lines += ["", JUNK[mode].format(names=names)]
    if r["stables"]:
        lines += ["", "Stablecoin checks:"]
        for s_ in r["stables"]:
            refs = ",".join(str(n) for n in sorted(m(i) for i in s_["srcs"]))
            lines.append(f"- {peg_line(s_, mode)} [src {refs}]")
            lines.append(f"- {sell_line(s_, mode)} [src {refs}]")
    if r["errors"]:
        lines += ["", "Some data could not be loaded (shown as no data):"]
        lines += [f"- {e}" for e in r["errors"][:4]]
    lines += ["", "Sources:", src.render(only, mapping)]
    if only is not None:
        lines.append("Token-level data links: /why <number>")
    lines += ["", f"As of {r['time']}. Data by CoinGecko API.",
              "Not financial advice. This bot only reads public data and never asks for keys."]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines))


def why_text(r, n, mode="detail"):
    src = r["sources"]
    for h in r["holdings"]:
        if h["n"] == n:
            lines = [f"{h['symbol']} ({short(h['address'])})", f"Value: {money(h['value_usd'])}"]
            if h.get("native"):
                lines.append("This is the native coin of the network. It has no token page, so token checks do not apply.")
            if h.get("gt_score") is not None:
                lines.append(f"GeckoTerminal score: {h['gt_score']:.0f}/100")
            if h.get("pool"):
                lines.append(f"Deepest pool: {h['pool']['name']} with {money(h['pool']['reserve_usd'])} liquidity")
            if h["flags"]:
                lines += [f"- {c}: {flag_text(c, mode)}" for c in h["flags"]]
            elif not h.get("native"):
                lines.append("No warning signs found in the data we read.")
            for key in ("info_src", "pool_src"):
                idx = h.get(key)
                if idx:
                    label, url = src.items[idx - 1]
                    lines.append(f"Data: {label}" + (f" - {url}" if url else ""))
            return "\n".join(lines)
    return "No item with that number in this wallet. Send /why to see the list."
