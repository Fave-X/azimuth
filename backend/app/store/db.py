"""SQLite store: investigations, steps, evidence, claims, routing entries.

One file, one writer connection, JSON payloads. The follow-up endpoint reads the
same evidence rows the report was built from, so answers cannot drift from it.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS investigations (
    id TEXT PRIMARY KEY,
    subject TEXT NOT NULL,
    chain TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    result_json TEXT
);
CREATE TABLE IF NOT EXISTS steps (
    inv_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    state TEXT NOT NULL,
    at TEXT NOT NULL,
    detail_json TEXT,
    PRIMARY KEY (inv_id, seq)
);
CREATE TABLE IF NOT EXISTS evidence (
    inv_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (inv_id, evidence_id)
);
CREATE TABLE IF NOT EXISTS claims (
    inv_id TEXT NOT NULL,
    claim_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (inv_id, claim_id)
);
CREATE TABLE IF NOT EXISTS routing (
    inv_id TEXT NOT NULL,
    turn INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (inv_id, turn)
);
CREATE TABLE IF NOT EXISTS watched_wallets (
    id TEXT PRIMARY KEY,
    address TEXT NOT NULL,
    chain TEXT NOT NULL,
    label TEXT,
    webhook_url TEXT,
    last_tx_hash TEXT,
    last_tx_at TEXT,
    last_checked_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS watch_alerts (
    id TEXT PRIMARY KEY,
    watch_id TEXT NOT NULL,
    address TEXT NOT NULL,
    chain TEXT NOT NULL,
    tx_hash TEXT NOT NULL,
    direction TEXT,
    symbol TEXT,
    amount TEXT,
    usd_value TEXT,
    counterparty TEXT,
    timestamp TEXT,
    explorer_url TEXT,
    seen INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_watch_alerts_watch_tx
    ON watch_alerts (watch_id, tx_hash);
"""


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._db: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    async def init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(SCHEMA)
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    async def _exec(self, sql: str, params: tuple[Any, ...]) -> None:
        assert self._db is not None, "store not initialised"
        async with self._lock:
            await self._db.execute(sql, params)
            await self._db.commit()

    async def create_investigation(self, inv_id: str, subject: str, chain: str,
                                   created_at: str) -> None:
        await self._exec(
            "INSERT OR REPLACE INTO investigations (id, subject, chain, status, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?)",
            (inv_id, subject, chain, "running", created_at, created_at),
        )

    async def set_status(self, inv_id: str, status: str, updated_at: str) -> None:
        await self._exec("UPDATE investigations SET status=?, updated_at=? WHERE id=?",
                         (status, updated_at, inv_id))

    async def save_result(self, inv_id: str, result: dict[str, Any], status: str,
                          updated_at: str) -> None:
        """Persist the full result JSON, including normalized transfers and evidence index."""
        await self._exec(
            "UPDATE investigations SET result_json=?, status=?, updated_at=? WHERE id=?",
            (json.dumps(result, default=str), status, updated_at, inv_id),
        )

    async def save_step(self, inv_id: str, seq: int, state: str, at: str,
                        detail: dict[str, Any]) -> None:
        await self._exec(
            "INSERT OR REPLACE INTO steps (inv_id, seq, state, at, detail_json) VALUES (?,?,?,?,?)",
            (inv_id, seq, state, at, json.dumps(detail, default=str)),
        )

    async def save_evidence(self, inv_id: str, evidence_id: str, payload: dict[str, Any]) -> None:
        await self._exec(
            "INSERT OR REPLACE INTO evidence (inv_id, evidence_id, payload_json) VALUES (?,?,?)",
            (inv_id, evidence_id, json.dumps(payload, default=str)),
        )

    async def save_claim(self, inv_id: str, claim_id: str, payload: dict[str, Any]) -> None:
        await self._exec(
            "INSERT OR REPLACE INTO claims (inv_id, claim_id, payload_json) VALUES (?,?,?)",
            (inv_id, claim_id, json.dumps(payload, default=str)),
        )

    async def save_routing(self, inv_id: str, turn: int, payload: dict[str, Any]) -> None:
        await self._exec(
            "INSERT OR REPLACE INTO routing (inv_id, turn, payload_json) VALUES (?,?,?)",
            (inv_id, turn, json.dumps(payload, default=str)),
        )

    async def get_investigation(self, inv_id: str) -> dict[str, Any] | None:
        assert self._db is not None
        async with self._lock:
            cur = await self._db.execute("SELECT * FROM investigations WHERE id=?", (inv_id,))
            row = await cur.fetchone()
        if row is None:
            return None
        data = dict(row)
        data["result"] = json.loads(data["result_json"]) if data.get("result_json") else None
        data.pop("result_json", None)
        return data

    async def get_evidence(self, inv_id: str, evidence_id: str) -> dict[str, Any] | None:
        assert self._db is not None
        async with self._lock:
            cur = await self._db.execute(
                "SELECT payload_json FROM evidence WHERE inv_id=? AND evidence_id=?",
                (inv_id, evidence_id))
            row = await cur.fetchone()
        return json.loads(row["payload_json"]) if row else None

    async def list_evidence(self, inv_id: str) -> list[dict[str, Any]]:
        assert self._db is not None
        async with self._lock:
            cur = await self._db.execute(
                "SELECT payload_json FROM evidence WHERE inv_id=? ORDER BY evidence_id",
                (inv_id,))
            rows = await cur.fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    async def list_steps(self, inv_id: str) -> list[dict[str, Any]]:
        assert self._db is not None
        async with self._lock:
            cur = await self._db.execute(
                "SELECT seq, state, at, detail_json FROM steps WHERE inv_id=? ORDER BY seq",
                (inv_id,))
            rows = await cur.fetchall()
        return [{"seq": r["seq"], "state": r["state"], "at": r["at"],
                 "detail": json.loads(r["detail_json"] or "{}")} for r in rows]

    # ------------------------------------------------------------- watchlist
    async def add_watch(self, watch_id: str, address: str, chain: str,
                        label: str | None, webhook_url: str | None,
                        last_tx_hash: str | None, last_tx_at: str | None,
                        created_at: str) -> dict[str, Any]:
        await self._exec(
            "INSERT INTO watched_wallets"
            " (id, address, chain, label, webhook_url, last_tx_hash, last_tx_at,"
            " last_checked_at, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (watch_id, address, chain, label, webhook_url, last_tx_hash, last_tx_at,
             created_at, created_at),
        )
        row = await self.get_watch(watch_id)
        assert row is not None
        return row

    async def list_watches(self) -> list[dict[str, Any]]:
        assert self._db is not None
        async with self._lock:
            cur = await self._db.execute(
                "SELECT * FROM watched_wallets ORDER BY created_at DESC, rowid DESC")
            rows = await cur.fetchall()
        return [dict(row) for row in rows]

    async def get_watch(self, watch_id: str) -> dict[str, Any] | None:
        assert self._db is not None
        async with self._lock:
            cur = await self._db.execute(
                "SELECT * FROM watched_wallets WHERE id=?", (watch_id,))
            row = await cur.fetchone()
        return dict(row) if row else None

    async def delete_watch(self, watch_id: str) -> bool:
        assert self._db is not None
        async with self._lock:
            cur = await self._db.execute(
                "DELETE FROM watched_wallets WHERE id=?", (watch_id,))
            await self._db.execute(
                "DELETE FROM watch_alerts WHERE watch_id=?", (watch_id,))
            await self._db.commit()
            return cur.rowcount > 0

    async def update_watch_cursor(self, watch_id: str, last_tx_hash: str | None,
                                  last_tx_at: str | None,
                                  last_checked_at: str | None) -> None:
        await self._exec(
            "UPDATE watched_wallets SET last_tx_hash=?, last_tx_at=?, last_checked_at=?"
            " WHERE id=?",
            (last_tx_hash, last_tx_at, last_checked_at, watch_id),
        )

    async def add_watch_alert(self, alert: dict[str, Any]) -> dict[str, Any] | None:
        """Insert an alert once per (watch_id, tx_hash); return None on duplicate."""
        assert self._db is not None
        async with self._lock:
            cur = await self._db.execute(
                "INSERT OR IGNORE INTO watch_alerts"
                " (id, watch_id, address, chain, tx_hash, direction, symbol, amount,"
                " usd_value, counterparty, timestamp, explorer_url, seen, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    alert["id"], alert["watch_id"], alert["address"], alert["chain"],
                    alert["tx_hash"], alert.get("direction"), alert.get("symbol"),
                    alert.get("amount"), alert.get("usd_value"),
                    alert.get("counterparty"), alert.get("timestamp"),
                    alert.get("explorer_url"), int(bool(alert.get("seen", False))),
                    alert["created_at"],
                ),
            )
            await self._db.commit()
            inserted = cur.rowcount > 0
        if not inserted:
            return None
        return await self.get_watch_alert(alert["id"])

    async def get_watch_alert(self, alert_id: str) -> dict[str, Any] | None:
        assert self._db is not None
        async with self._lock:
            cur = await self._db.execute(
                "SELECT * FROM watch_alerts WHERE id=?", (alert_id,))
            row = await cur.fetchone()
        if row is None:
            return None
        data = dict(row)
        data["seen"] = bool(data.get("seen"))
        return data

    async def list_watch_alerts(self, limit: int = 100,
                                watch_id: str | None = None) -> list[dict[str, Any]]:
        assert self._db is not None
        async with self._lock:
            if watch_id:
                cur = await self._db.execute(
                    "SELECT * FROM watch_alerts WHERE watch_id=?"
                    " ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (watch_id, limit))
            else:
                cur = await self._db.execute(
                    "SELECT * FROM watch_alerts ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (limit,))
            rows = await cur.fetchall()
        out = []
        for row in rows:
            data = dict(row)
            data["seen"] = bool(data.get("seen"))
            out.append(data)
        return out

    async def mark_alerts_seen(self) -> int:
        assert self._db is not None
        async with self._lock:
            cur = await self._db.execute(
                "UPDATE watch_alerts SET seen=1 WHERE seen=0")
            await self._db.commit()
            return cur.rowcount

    async def count_unread_alerts(self) -> int:
        assert self._db is not None
        async with self._lock:
            cur = await self._db.execute(
                "SELECT COUNT(*) AS n FROM watch_alerts WHERE seen=0")
            row = await cur.fetchone()
        return int(row["n"]) if row else 0
