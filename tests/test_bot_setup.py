import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from payout_guard import bot


class StubApp:
    def __init__(self):
        self.handlers = []

    def add_handler(self, h):
        self.handlers.append(h)


def test_every_command_is_registered_without_errors():
    app = StubApp()
    bot.register_handlers(app)          # would raise if a name were shadowed or missing
    names = {c for h in app.handlers if hasattr(h, 'commands') for c in h.commands}
    assert {"start", "help", "add", "remove", "wallets", "check", "brief",
            "sell", "why", "mode", "alerts", "weekly", "daily", "alertcheck"} <= names


def test_main_has_no_name_that_hides_a_handler():
    # Importing a module-level handler name inside main() makes it local and crashes at startup.
    import inspect
    src = inspect.getsource(bot.main)
    assert "import start\n" not in src and "import start " not in src.replace("start as start_health", "")


def test_main_stops_cleanly_without_a_token(monkeypatch):
    import pytest
    monkeypatch.setattr(bot.C, "TELEGRAM_TOKEN", "")
    with pytest.raises(SystemExit):
        bot.main()


def _patch_reports(monkeypatch):
    sys.path.insert(0, os.path.dirname(__file__))
    from test_flow import RealUsdcCG, W
    from payout_guard.service import build_report as real_build
    monkeypatch.setattr(bot, "build_report", lambda cg_, addr, sell=None: real_build(RealUsdcCG(), addr, sell))
    return W


def test_send_daily_sends_brief_and_saves_snapshot(monkeypatch):
    import asyncio
    from payout_guard import db
    W = _patch_reports(monkeypatch)
    db.init(); db.add_wallet(501, W)

    class FakeBot:
        sent = []
        async def send_message(self, chat_id, text, **kw):
            self.sent.append((chat_id, text))

    fb = FakeBot()
    asyncio.run(bot.send_daily(fb, db.user(501)))
    assert fb.sent and "Payout Watch brief" in fb.sent[0][1] and fb.sent[0][0] == 501
    assert db.snapshot_before(501, W, 0) is not None


def test_alertcheck_baseline_then_demo_threshold_alert(monkeypatch):
    import asyncio
    from payout_guard import db, config
    W = _patch_reports(monkeypatch)
    db.init(); db.add_wallet(502, W)
    assert asyncio.run(bot.find_alerts(db.user(502))) == []          # first look: baseline only
    monkeypatch.setattr(config, "PEG_WATCH", 0.0002)                  # demo threshold, labelled
    found = asyncio.run(bot.find_alerts(db.user(502)))
    assert found and "away from $1" in found[0] and "[demo threshold" in found[0]
    assert asyncio.run(bot.find_alerts(db.user(502))) == []          # no repeat


def test_unknown_commands_and_pasted_addresses_are_handled():
    from telegram.ext import MessageHandler
    app = StubApp()
    bot.register_handlers(app)
    kinds = [h for h in app.handlers if isinstance(h, MessageHandler)]
    assert len(kinds) == 2 and app.handlers[-1] is kinds[-1]       # unknown-command catcher is last


def test_pasted_address_runs_a_check_and_other_text_gets_a_hint(monkeypatch):
    import asyncio
    sent, called = [], []

    class Msg:
        def __init__(self, text): self.text = text
        async def reply_text(self, t, **k): sent.append(t)

    class Upd:
        def __init__(self, text): self.message = Msg(text)

    async def fake_check(update, ctx, targets): called.append(targets)
    monkeypatch.setattr(bot, "do_check", fake_check)
    addr = "FUc4NrNsK4WCFxfB2LvkQCnPva3fabjdp32Lfm2gPJbA"
    asyncio.run(bot.text_address(Upd(addr), None))
    asyncio.run(bot.text_address(Upd("hello"), None))
    assert called == [[addr]] and "Paste a Solana wallet address" in sent[0]
