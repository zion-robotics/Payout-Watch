import asyncio
import logging
import os
import re
from datetime import time as dtime
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from . import alerts, config as C, db
from .cg import CG, CGError
from .explain import MODES, build_brief, chunk_text, short, why_text
from .service import build_report

log = logging.getLogger("payout_guard")
cg = CG()
ADDR = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")

WELCOME = (
    "Payout Watch: know your Solana payout is safe before you cash out.\n\n"
    "It watches the wallet where you get paid.\n\n"
    "It only reads PUBLIC addresses. Never send me a seed phrase or private key.\n\n"
    "Or just paste a wallet address and I will check it.\n\n"
    "/add <address>  save a wallet (up to 3)\n"
    "/check [address]  full check now (all saved wallets if no address)\n"
    "/sell <amount> [address]  can the pool handle this cash-out?\n"
    "/why [number] [wallet number]  details for one item\n"
    "/wallets  /remove <address>\n"
    "/mode plain|detail|pidgin\n"
    "/alerts on|off\n"
    "/weekly  what changed this week\n"
    "/daily  send today's brief now\n"
    "/alertcheck  look for alerts now\n\n"
    "Daily brief comes at 8:00 am Lagos time. Data by CoinGecko API."
)


async def run(fn, *a):
    return await asyncio.to_thread(fn, *a)


def _addr_from(args, saved):
    for a in args:
        if ADDR.match(a):
            return a
    return saved[0] if saved else None


async def reply_long(update, text):
    for part in chunk_text(text):
        await update.message.reply_text(part, disable_web_page_preview=True)


async def send_long(bot, chat_id, text):
    for part in chunk_text(text):
        await bot.send_message(chat_id, part, disable_web_page_preview=True)


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    db.user(update.effective_chat.id)
    await update.message.reply_text(WELCOME)


async def add(update, ctx):
    cid = update.effective_chat.id
    if not ctx.args or not ADDR.match(ctx.args[0]):
        return await update.message.reply_text("Send a Solana address: /add <address>")
    res = db.add_wallet(cid, ctx.args[0])
    await update.message.reply_text({"ok": "Saved. Try /check", "exists": "Already saved.",
                                     "limit": "You can save 3 wallets. Use /remove first."}[res])


async def remove(update, ctx):
    if not ctx.args or not ADDR.match(ctx.args[0]):
        return await update.message.reply_text("Usage: /remove <address>  (see /wallets)")
    db.remove_wallet(update.effective_chat.id, ctx.args[0])
    await update.message.reply_text("Removed (if it was saved).")


async def wallets(update, ctx):
    w = db.wallets(update.effective_chat.id)
    await update.message.reply_text("\n".join(w) if w else "No wallets saved. Use /add <address>")


def _targets(args, cid):
    for a in args:
        if ADDR.match(a):
            return [a]
    return db.wallets(cid)


async def _report_for(ctx, addr, sell=None):
    rep = await run(build_report, cg, addr, sell)
    ctx.user_data.setdefault("reports", {})[addr] = rep
    ctx.user_data["last_addr"] = addr
    return rep


async def do_check(update, ctx, targets):
    user = db.user(update.effective_chat.id)
    await update.message.reply_text("Checking...")
    for addr in targets:
        try:
            rep = await _report_for(ctx, addr)
        except CGError as e:
            await update.message.reply_text(f"Could not read {short(addr)} right now: {e}")
            continue
        await reply_long(update, build_brief(rep, user["mode"]))


async def check(update, ctx):
    targets = _targets(ctx.args, update.effective_chat.id)
    if not targets:
        return await update.message.reply_text("Send an address: /check <address> (or /add one first)")
    await do_check(update, ctx, targets)


async def text_address(update, ctx):
    """Paste a wallet address with no command and it gets checked."""
    text = (update.message.text or "").strip()
    if ADDR.match(text):
        return await do_check(update, ctx, [text])
    await update.message.reply_text("Paste a Solana wallet address to check it, or send /help.")


async def unknown(update, ctx):
    await update.message.reply_text("I do not know that command. Send /help for the list.")


async def sell(update, ctx):
    cid = update.effective_chat.id
    user = db.user(cid)
    nums = [a for a in ctx.args if re.match(r"^\d+(\.\d+)?$", a)]
    if not nums:
        return await update.message.reply_text("Usage: /sell 200 (amount in USD)")
    targets = _targets(ctx.args, cid)
    if not targets:
        return await update.message.reply_text("Add a wallet first: /add <address>")
    found = False
    for addr in targets:
        try:
            rep = await _report_for(ctx, addr, float(nums[0]))
        except CGError as e:
            await update.message.reply_text(f"Could not read {short(addr)} right now: {e}")
            continue
        if not rep["stables"]:
            continue
        found = True
        stable_addrs = {x["address"] for x in rep["stables"]}
        shown = dict(rep, holdings=[h for h in rep["holdings"] if h["address"] in stable_addrs])
        await reply_long(update, build_brief(shown, user["mode"], use_llm=False))
    if not found:
        await update.message.reply_text("No stablecoin found in the wallet(s) checked.")


async def why(update, ctx):
    cid = update.effective_chat.id
    saved = db.wallets(cid)
    nums = [int(a) for a in ctx.args if a.isdigit()]
    addr = ctx.user_data.get("last_addr") or (saved[0] if saved else None)
    if len(nums) >= 2 and 1 <= nums[1] <= len(saved):
        addr = saved[nums[1] - 1]
    if not addr:
        return await update.message.reply_text("Add a wallet first: /add <address>")
    rep = ctx.user_data.get("reports", {}).get(addr)
    if rep is None:
        try:
            rep = await _report_for(ctx, addr)
        except CGError as e:
            return await update.message.reply_text(f"Could not read data right now: {e}")
    if not nums:
        items = ", ".join(f"[{h['n']}] {h['symbol']}" for h in rep["holdings"]) or "no tokens found"
        return await update.message.reply_text(
            f"Wallet {short(addr)}: {items}\nSend /why <number>, for example /why 1.\n"
            "With several wallets: /why <number> <wallet number from /wallets>.")
    await reply_long(update, why_text(rep, nums[0]))


async def mode(update, ctx):
    if ctx.args and ctx.args[0] in MODES:
        db.set_user(update.effective_chat.id, mode=ctx.args[0])
        return await update.message.reply_text(f"Mode set to {ctx.args[0]}.")
    await update.message.reply_text("Use: /mode plain, /mode detail, or /mode pidgin")


async def alerts_cmd(update, ctx):
    if ctx.args and ctx.args[0] in ("on", "off"):
        db.set_user(update.effective_chat.id, alerts=1 if ctx.args[0] == "on" else 0)
        return await update.message.reply_text(f"Alerts {ctx.args[0]}.")
    await update.message.reply_text("Use: /alerts on or /alerts off")


async def weekly(update, ctx):
    await update.message.reply_text(await _weekly_text(update.effective_chat.id))


async def _weekly_text(cid):
    out = []
    for addr in db.wallets(cid):
        try:
            rep = await run(build_report, cg, addr)
        except CGError as e:
            out.append(f"{addr[:4]}...: no data ({e})")
            continue
        old = db.snapshot_before(cid, addr, 6)
        now = rep["total_usd"]
        if old:
            diff = now - old["total_usd"]
            out.append(f"{addr[:4]}...{addr[-4:]}: ${now:,.2f} now, ${old['total_usd']:,.2f} a week ago ({diff:+,.2f}). Data by CoinGecko API.")
        else:
            out.append(f"{addr[:4]}...{addr[-4:]}: ${now:,.2f} now. No snapshot from a week ago yet.")
    return "Weekly summary\n" + ("\n".join(out) if out else "No wallets saved.")


# ---- scheduled jobs (the agent works on its own) ----
async def send_daily(bot, u):
    """The same work as the 8:00 am brief. Used by the job and by /daily."""
    for addr in db.wallets(u["chat_id"]):
        try:
            rep = await run(build_report, cg, addr)
            db.save_snapshot(u["chat_id"], addr, rep["total_usd"])
            await send_long(bot, u["chat_id"], build_brief(rep, u["mode"]))
        except Exception as e:
            log.warning("daily brief failed: %s", e)


async def find_alerts(u):
    """The same work as the 10-minute alert job. Used by the job and by /alertcheck."""
    found = []
    for addr in db.wallets(u["chat_id"]):
        try:
            rep = await run(build_report, cg, addr)
            found += alerts.detect(u["chat_id"], rep, u["mode"])
        except Exception as e:
            log.warning("alert check failed: %s", e)
    return found


async def job_daily(ctx: ContextTypes.DEFAULT_TYPE):
    for u in db.all_users():
        await send_daily(ctx.bot, u)


async def job_weekly(ctx: ContextTypes.DEFAULT_TYPE):
    for u in db.all_users():
        if db.wallets(u["chat_id"]):
            try:
                await ctx.bot.send_message(u["chat_id"], await _weekly_text(u["chat_id"]))
            except Exception as e:
                log.warning("weekly failed: %s", e)


async def job_alerts(ctx: ContextTypes.DEFAULT_TYPE):
    for u in db.all_users():
        if u["alerts"]:
            for m in await find_alerts(u):
                await ctx.bot.send_message(u["chat_id"], m)


async def daily_cmd(update, ctx):
    cid = update.effective_chat.id
    if not db.wallets(cid):
        return await update.message.reply_text("Add a wallet first: /add <address>")
    await update.message.reply_text("Sending today's brief now (same as the 8:00 am one)...")
    await send_daily(ctx.bot, db.user(cid))


async def alertcheck_cmd(update, ctx):
    cid = update.effective_chat.id
    if not db.wallets(cid):
        return await update.message.reply_text("Add a wallet first: /add <address>")
    found = await find_alerts(db.user(cid))
    if not found:
        return await update.message.reply_text(
            "Checked now: no new alerts.\nThe first check of a wallet only saves a baseline. "
            "After that, an alert fires when something gets worse.")
    for m in found:
        await update.message.reply_text(m)


HANDLERS = [("start", start), ("help", start), ("add", add), ("remove", remove),
            ("wallets", wallets), ("check", check), ("brief", check), ("sell", sell),
            ("why", why), ("mode", mode), ("alerts", alerts_cmd), ("weekly", weekly),
            ("daily", daily_cmd), ("alertcheck", alertcheck_cmd)]


def register_handlers(app):
    for name, fn in HANDLERS:
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_address))
    app.add_handler(MessageHandler(filters.COMMAND, unknown))     # keep last: catches unknown commands


def main():
    logging.basicConfig(level=logging.INFO)
    if not C.TELEGRAM_TOKEN:
        raise SystemExit("TELEGRAM_TOKEN missing in .env")
    db.init()
    app = Application.builder().token(C.TELEGRAM_TOKEN).build()
    register_handlers(app)
    tz = ZoneInfo(C.TIMEZONE)
    app.job_queue.run_daily(job_daily, time=dtime(8, 0, tzinfo=tz))
    app.job_queue.run_daily(job_weekly, time=dtime(8, 30, tzinfo=tz), days=(0,))
    app.job_queue.run_repeating(job_alerts, interval=600, first=60)
    port = os.getenv("PORT")          # set by hosts like Render; local runs skip this
    if port:
        from .health import start as start_health   # own name, so it never hides the /start handler
        start_health(int(port))
    app.run_polling()
