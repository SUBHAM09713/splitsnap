"""SQLite storage. One file, no server; fine for a demo and for small groups."""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager

DB_PATH = os.environ.get("SPLITSNAP_DB", "splitsnap.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS bills (
  id TEXT PRIMARY KEY, title TEXT, created REAL, decimals INTEGER,
  total INTEGER, tip INTEGER DEFAULT 0, payer TEXT, parse JSON, image BLOB
);
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY, bill_id TEXT REFERENCES bills(id) ON DELETE CASCADE,
  pos INTEGER, name TEXT, qty INTEGER, price INTEGER
);
CREATE TABLE IF NOT EXISTS people (
  id TEXT PRIMARY KEY, bill_id TEXT REFERENCES bills(id) ON DELETE CASCADE,
  name TEXT, joined REAL
);
CREATE TABLE IF NOT EXISTS claims (
  item_id TEXT REFERENCES items(id) ON DELETE CASCADE,
  person_id TEXT REFERENCES people(id) ON DELETE CASCADE,
  PRIMARY KEY (item_id, person_id)
);
"""


def new_id(n: int = 6) -> str:
    return secrets.token_urlsafe(n)


@contextmanager
def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init():
    with connect() as con:
        con.executescript(SCHEMA)


def create_bill(title: str, items: list[dict], total: int | None, decimals: int,
                parse: dict | None = None, image: bytes | None = None) -> str:
    bid = new_id()
    with connect() as con:
        con.execute("INSERT INTO bills VALUES (?,?,?,?,?,?,?,?,?)",
                    (bid, title, time.time(), decimals, total, 0, None,
                     json.dumps(parse or {}), image))
        _write_items(con, bid, items)
    return bid


def _write_items(con, bid: str, items: list[dict]):
    keep = {it["id"] for it in items if it.get("id")}
    for row in con.execute("SELECT id FROM items WHERE bill_id=?", (bid,)).fetchall():
        if row["id"] not in keep:
            con.execute("DELETE FROM items WHERE id=?", (row["id"],))
    for pos, it in enumerate(items):
        iid = it.get("id") or new_id()
        con.execute("INSERT INTO items VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                    "pos=excluded.pos, name=excluded.name, qty=excluded.qty, price=excluded.price",
                    (iid, bid, pos, it["name"], int(it.get("qty") or 1), int(it["price"])))


def replace_items(bid: str, items: list[dict]):
    with connect() as con:
        _write_items(con, bid, items)


def update_bill(bid: str, **fields):
    allowed = {k: v for k, v in fields.items() if k in {"title", "total", "tip", "payer"}}
    if not allowed:
        return
    sets = ", ".join(f"{k}=?" for k in allowed)
    with connect() as con:
        con.execute(f"UPDATE bills SET {sets} WHERE id=?", (*allowed.values(), bid))


def add_person(bid: str, name: str) -> str:
    pid = new_id(4)
    with connect() as con:
        con.execute("INSERT INTO people VALUES (?,?,?,?)", (pid, bid, name, time.time()))
        if con.execute("SELECT payer FROM bills WHERE id=?", (bid,)).fetchone()["payer"] is None:
            con.execute("UPDATE bills SET payer=? WHERE id=?", (pid, bid))  # first person paid, by default
    return pid


def set_claims(bid: str, pid: str, item_ids: list[str]):
    with connect() as con:
        valid = {r["id"] for r in con.execute("SELECT id FROM items WHERE bill_id=?", (bid,))}
        con.execute("DELETE FROM claims WHERE person_id=?", (pid,))
        con.executemany("INSERT INTO claims VALUES (?,?)", [(i, pid) for i in item_ids if i in valid])


def get_bill(bid: str) -> dict | None:
    with connect() as con:
        b = con.execute("SELECT id,title,created,decimals,total,tip,payer,parse,image IS NOT NULL AS has_image "
                        "FROM bills WHERE id=?", (bid,)).fetchone()
        if b is None:
            return None
        items = [dict(r) for r in con.execute(
            "SELECT id,name,qty,price FROM items WHERE bill_id=? ORDER BY pos", (bid,))]
        people = [dict(r) for r in con.execute(
            "SELECT id,name FROM people WHERE bill_id=? ORDER BY joined", (bid,))]
        claims = con.execute("SELECT c.item_id, c.person_id FROM claims c JOIN items i ON i.id=c.item_id "
                             "WHERE i.bill_id=?", (bid,)).fetchall()
    by_item: dict[str, list[str]] = {}
    for c in claims:
        by_item.setdefault(c["item_id"], []).append(c["person_id"])
    for it in items:
        it["claimed_by"] = by_item.get(it["id"], [])
    d = dict(b)
    d["parse"] = json.loads(d["parse"] or "{}")
    d["has_image"] = bool(d["has_image"])
    d["items"] = items
    d["people"] = people
    return d


def get_image(bid: str) -> bytes | None:
    with connect() as con:
        r = con.execute("SELECT image FROM bills WHERE id=?", (bid,)).fetchone()
    return r["image"] if r else None
