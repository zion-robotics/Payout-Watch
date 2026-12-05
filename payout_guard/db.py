import sqlite3
import time

from .config import DB_PATH


def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(chat_id INTEGER PRIMARY KEY, mode TEXT DEFAULT 'plain', alerts INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS wallets(chat_id INTEGER, address TEXT, PRIMARY KEY(chat_id, address));
        CREATE TABLE IF NOT EXISTS snapshots(chat_id INTEGER, address TEXT, ts REAL, total_usd REAL);
        CREATE TABLE IF NOT EXISTS state(chat_id INTEGER, key TEXT, value TEXT, PRIMARY KEY(chat_id, key));
        """)


def user(chat_id):
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO users(chat_id) VALUES(?)", (chat_id,))
        return dict(c.execute("SELECT * FROM users WHERE chat_id=?", (chat_id,)).fetchone())


def set_user(chat_id, **kw):
    user(chat_id)
    with conn() as c:
        for k, v in kw.items():
            if k in ("mode", "alerts"):
                c.execute(f"UPDATE users SET {k}=? WHERE chat_id=?", (v, chat_id))


def all_users():
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM users")]


def wallets(chat_id):
    with conn() as c:
        return [r["address"] for r in c.execute("SELECT address FROM wallets WHERE chat_id=?", (chat_id,))]


def add_wallet(chat_id, address, limit=3):
    user(chat_id)
    if address in wallets(chat_id):
        return "exists"
    if len(wallets(chat_id)) >= limit:
        return "limit"
    with conn() as c:
        c.execute("INSERT INTO wallets VALUES(?,?)", (chat_id, address))
    return "ok"


def remove_wallet(chat_id, address):
    with conn() as c:
        c.execute("DELETE FROM wallets WHERE chat_id=? AND address=?", (chat_id, address))


def save_snapshot(chat_id, address, total):
    with conn() as c:
        c.execute("INSERT INTO snapshots VALUES(?,?,?,?)", (chat_id, address, time.time(), total))


def snapshot_before(chat_id, address, days):
    cutoff = time.time() - days * 86400
    with conn() as c:
        r = c.execute("SELECT total_usd, ts FROM snapshots WHERE chat_id=? AND address=? AND ts<=? ORDER BY ts DESC LIMIT 1",
                      (chat_id, address, cutoff)).fetchone()
        return dict(r) if r else None


def get_state(chat_id, key):
    with conn() as c:
        r = c.execute("SELECT value FROM state WHERE chat_id=? AND key=?", (chat_id, key)).fetchone()
        return r["value"] if r else None


def set_state(chat_id, key, value):
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO state VALUES(?,?,?)", (chat_id, key, value))
