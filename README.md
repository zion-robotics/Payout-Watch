# Payout Watch

**Know your Solana payout is safe before you cash out.**

A Telegram agent for people who get paid in USDC on Solana: freelancers, bounty hunters, grant winners.
It watches your public wallet and tells you, in plain words, whether your money is safe to hold and to cash out.
Built for the CoinGecko x Superteam Long Tail hackathon, AI Agents track.

**Try it live:** https://t.me/YOUR_BOT_USERNAME (paste any Solana wallet address, or send /help)

**Read-only by design.** It only reads public wallet addresses. It never asks for a seed phrase,
private key, or wallet connection, and it never moves funds.

## Screenshots

| Check a wallet | Junk and lookalike tokens |
|---|---|
| ![check](docs/check.png) | ![junk](docs/junk.png) |

| Cash-out size warning | Alert (demo threshold) |
|---|---|
| ![sell](docs/sell.png) | ![alert](docs/alert.png) |

## What it does

| # | Feature | Command / trigger |
|---|---------|-------------------|
| 1 | Wallet check from a public Solana address (or just paste the address) | /check |
| 2 | Value in USD and naira (naira is a market estimate, not a P2P rate) | /check |
| 3 | Stablecoin peg check with two price sources that must agree | /check |
| 4 | Cash-out liquidity check that ignores fake pools | /check |
| 5 | Daily brief with a SAFE / WATCH / WARNING label | 8:00 am Lagos time, or /daily |
| 6 | A source on every number, and "no data" when data is missing | all briefs |
| 7 | Alert on change: depeg, liquidity drop, new junk token | every 10 minutes, or /alertcheck |
| 8 | Unknown token warning, including lookalikes that copy names like SOL or USDT | /check |
| 9 | Plain-language mode | /mode plain, /mode detail |
| 10 | Cash-out size check: is a sale of X dollars safe for the pool? | /sell 200 |
| 11 | Weekly summary | Monday 8:30 am, or /weekly |
| 12 | Up to 3 saved wallets | /add, /wallets, /remove |
| 13 | Nigerian Pidgin mode | /mode pidgin |
| 14 | "Why is it flagged?" with the data behind it | /why 1 |

## How Coingecko API is used

The data drives every answer. Endpoints (Pro API, Analyst plan):

- `/onchain/wallets/{address}/balances`: holdings, price, and USD value per token
- `/onchain/networks/solana/tokens/{address}/pools`: pool liquidity, volume, age, and price for the cash-out check
- `/onchain/networks/solana/tokens/{address}/info`: GeckoTerminal score, CoinGecko listing, mint and freeze authority
- `/simple/price`: market price for stablecoins, and the USDC to NGN rate
- `/onchain/simple/networks/solana/token_price/{address}`: fallback pool price

Design choices that come from what the data looks like:

- **Fake pools are ignored.** For USDC, the API returns pools reporting billions in reserves that trade almost nothing
  and were created days ago. The cash-out check ignores pools under 3 days old and uses the pool with the most real
  trading volume, not the largest reported size.
- **A depeg must show in both prices.** The market price and the trusted pool's price must both be away from $1.
  A single pool price can swing by a few tenths of a percent with the SOL price.
- **Lookalike tokens are flagged.** A token that uses a famous symbol but has no CoinGecko listing is marked as an
  impersonator, and is never checked as a stablecoin.
- **Company stablecoins are not alarming.** USDC and USDT can be frozen by their issuers. That is shown as information.

Data by CoinGecko API (shown in every brief).

## How Solana is used

All wallet balances, token pools, prices, and token checks are Solana onchain data (network id `solana`).
Users paste a Solana wallet address. Payouts in USDC on Solana are the use case.

## Grounding rules (why you can trust the output)

- Every figure is printed with a source number like [1]. The Sources list names the CoinGecko endpoint,
  and `/why` gives the GeckoTerminal link for each token.
- Missing data is shown as "no data". The bot never guesses.
- Messages come from templates filled with fetched numbers.
- Optional AI step (Gemini or Anthropic, set in `.env`): it may only reword the one-line headline, and only in plain mode.
  The reword is thrown away if it adds a number, or drops the risk word (SAFE, WATCH, WARNING).
  The bot adds the "naira figures are estimates" note itself if the AI leaves it out.
- Authority flags (mint, freeze) are only shown if the API returns them.

## Setup

1. Python 3.10 or newer.
2. `pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and fill in `CG_KEY` and `TELEGRAM_TOKEN` (create a bot with @BotFather).
   The AI step is optional: set `LLM_PROVIDER`, `LLM_API_KEY`, and `LLM_MODEL`, then run `python llm_check.py`.
4. Try it in the terminal first: `python cli.py <solana_address>`
5. Run the bot: `python run.py`
6. Tests: `python -m pytest`

Never commit `.env`. It is already in `.gitignore`.

## Hosting

The bot runs as a web service on Render's free plan. A small health page answers pings so an uptime monitor can keep
it awake. Set the same variables from `.env` in the host's environment settings.

## Project layout

```
payout_guard/
  cg.py        CoinGecko client (retries, clear errors)
  checks.py    peg, pool choice, sell size, token flags (pure functions)
  service.py   builds one report for one wallet
  explain.py   plain / detail / pidgin text, optional headline reword
  alerts.py    alert only when things get worse
  bot.py       Telegram commands and scheduled jobs
  db.py        SQLite for wallets, modes, snapshots, alert state
  health.py    health page for the host
tests/         37 tests (run offline with sample data)
cli.py         check a wallet in the terminal
explore.py, explore_pools.py, llm_check.py   small tools for inspecting live data
```

## Limits

- The naira figure is CoinGecko's market rate. P2P rates in Nigeria can differ.
- Pool choice by trading volume is much safer than by size, but it is not proof. Trading volume can also be faked.
- Alerts poll every 10 minutes. Webhooks are not part of hackathon access.
- On the free host, saved wallets and alert history reset whenever the service restarts. Run `/add` again.
  `/check <address>` and pasting an address always work.
- The weekly summary needs a snapshot from a week earlier, so it shows nothing in the first week.
- Alerts only fire when something gets worse than the last check. The first check of a wallet saves a baseline.
- **Demo setting:** `PEG_WATCH` in `.env` can lower the depeg line so an alert can be shown on camera. Alerts made this
  way are labeled "[demo threshold]". The data and checks are real. Only the line is lowered.
- Not financial advice. Flags are warning signs, not proof that a token is unsafe.

## Built during the hackathon

All code in this repository was written from 1 Dec 2026 onward.
