# Payout Watch

**Know your Solana payout is safe before you cash out.**

A Telegram agent for people who get paid in USDC on Solana (freelancers, bounty hunters, grant winners).
It watches your public wallet and tells you, in plain words, whether your money is safe to hold and
to cash out. Built for the CoinGecko x Superteam Long Tail hackathon, AI Agents track.

**Read-only by design.** It only reads public wallet addresses. It never asks for a seed phrase,
private key, or wallet connection, and it never moves funds.

## What it does

| # | Feature | Command / trigger |
|---|---------|-------------------|
| 1 | Wallet check from a public Solana address | /check |
| 2 | Value in USD and naira (naira is a market estimate, not a P2P rate) | /check |
| 3 | Stablecoin peg check (two price sources) | /check |
| 4 | Cash-out liquidity check | /check |
| 5 | Daily brief with SAFE / WATCH / WARNING label | 8:00 am Lagos time |
| 6 | A source on every number, "no data" when data is missing | all briefs |
| 7 | Alert on change (depeg, liquidity drop, new warning) | every 10 minutes |
| 8 | Unknown token warning, including lookalike tokens that copy names like SOL or USDT | /check |
| 9 | Plain-language mode | /mode plain, detail |
| 10 | Cash-out size check | /sell 200 |
| 11 | Weekly summary | Monday 8:30 am, or /weekly |
| 12 | Up to 3 saved wallets | /add, /wallets, /remove |
| 13 | Nigerian Pidgin mode | /mode pidgin |
| 14 | "Why is it flagged?" | /why 1 |

## How CoinGecko API is used

The data drives every answer. Endpoints (Pro API, Analyst plan):

- `/onchain/wallets/{address}/balances` : holdings and USD value per token
- `/onchain/networks/solana/tokens/{address}/pools` : pool liquidity for the cash-out check and thin-liquidity flag
- `/onchain/networks/solana/tokens/{address}/info` : GeckoTerminal score and CoinGecko listing status
- `/onchain/simple/networks/solana/token_price/{address}` : onchain stablecoin price
- `/simple/price` : market price and USDC to NGN rate

The bot compares the market price with the onchain pool price for the peg check, and uses pool
reserves to say how big a sale is compared with available liquidity. It does not simulate price
impact, because that would not be traceable to data.

Data by CoinGecko API (shown in every brief).

## How Solana is used

All wallet balances, token pools, prices, and token checks are Solana onchain data (network id `solana`).
Users paste a Solana wallet address. Payouts in USDC on Solana are the use case.

## Grounding rules (why you can trust the output)

- Every figure is printed with a source number like [1]. The Sources list names the CoinGecko endpoint.
- Missing data is shown as "no data". The bot never guesses.
- Messages come from templates filled with fetched numbers.
- Optional LLM step: it may only rewrite the one-line headline in simpler words. The output is rejected
  if it contains any number that was not in the facts.
- A token counts as a stablecoin only when CoinGecko lists it as one. A fake "USDT" is flagged as a lookalike and never peg-checked.
- Authority flags (mint, freeze) are only shown if the API returns them.

## Setup

1. Python 3.10 or newer.
2. `pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and fill in `CG_KEY` and `TELEGRAM_TOKEN` (create a bot with @BotFather).
4. Try it in the terminal first: `python cli.py <solana_address>`
5. Run the bot: `python run.py`
6. Tests: `python -m pytest`

Never commit `.env`. It is already in `.gitignore`.

## Project layout

```
payout_guard/
  cg.py        CoinGecko client (retries, clear errors)
  checks.py    peg, liquidity, sell-size and token flags (pure functions)
  service.py   builds one report for one wallet
  explain.py   plain / detail / pidgin text, optional headline rewrite
  alerts.py    alert only when things get worse
  bot.py       Telegram commands and scheduled jobs
  db.py        SQLite for wallets, modes, snapshots, alert state
tests/         13 tests
```

## Limits (honest list)

- The naira figure is CoinGecko's market rate. P2P rates in Nigeria can differ.
- Alerts poll every 10 minutes. Webhooks are not part of hackathon access.
- Not financial advice. Flags are warning signs, not proof that a token is unsafe.

## Built during the hackathon

All code in this repository was written from 1 Dec 2026 onward.
