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
    names = {c for h in app.handlers for c in h.commands}
    assert {"start", "help", "add", "remove", "wallets", "check", "brief",
            "sell", "why", "mode", "alerts", "weekly"} <= names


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
