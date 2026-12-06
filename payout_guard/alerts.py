"""Compares a fresh report with the last one seen and returns alert messages.
Rules: the first look at a wallet only records a baseline (no alerts), alerts fire only
when something gets WORSE, and information-only flags never alert."""
from . import config as C, db
from .checks import FLAG_SEVERITY, ORDER
from .explain import flag_text, short


def _rank(s):
    return ORDER.get(s, 0)


def detect(chat_id, report, mode="plain"):
    msgs = []
    wallet = report["wallet"]
    w = short(wallet)
    first = db.get_state(chat_id, f"{wallet}:init") is None

    for s in report["stables"]:
        key = f"{wallet}:peg:{s['symbol']}"
        old = db.get_state(chat_id, key) or "SAFE"
        new = s["peg"]["status"]
        if new != "UNKNOWN":
            if not first and _rank(new) > _rank(old):
                dev = s["peg"]["deviation_pct"]
                demo = f" [demo threshold {C.PEG_WATCH * 100:.3f}%]" if C.PEG_WATCH != C.DEFAULT_PEG_WATCH else ""
                msgs.append(f"ALERT ({w}): {s['symbol']} is {dev:.2f}% away from $1. Status now {new}.{demo}")
            db.set_state(chat_id, key, new)
        key = f"{wallet}:sell:{s['symbol']}"
        old = db.get_state(chat_id, key) or "SAFE"
        new = s["sell"]["status"]
        if new != "UNKNOWN":
            if not first and _rank(new) > _rank(old) and s["pool"]:
                msgs.append(f"ALERT ({w}): pool liquidity for {s['symbol']} dropped. Your balance is now "
                            f"{s['sell']['share_pct']:.2f}% of the deepest pool. Status {new}.")
            db.set_state(chat_id, key, new)

    for h in report["holdings"]:
        if not h["address"]:
            continue
        key = f"{wallet}:flags:{h['address']}"
        old = set((db.get_state(chat_id, key) or "").split(",")) - {""}
        new = {c for c in h["flags"] if FLAG_SEVERITY.get(c, "WATCH") != "SAFE"}   # info flags never alert
        fresh = new - old
        if fresh and not first:
            why = " ".join(flag_text(c, mode) for c in sorted(fresh))
            msgs.append(f"ALERT ({w}): new warning on {h['symbol']}. {why}")
        db.set_state(chat_id, key, ",".join(sorted(new)))

    db.set_state(chat_id, f"{wallet}:init", "1")
    return msgs
