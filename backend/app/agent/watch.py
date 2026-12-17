"""Wallet watchlist: baseline new transfers, save alerts, and send webhook pings.

Watch checks make zero LLM calls. They only read public chain adapters, price the
new transfers, persist alerts, and optionally POST a webhook.
"""

from __future__ import annotations

import ipaddress
import logging
import secrets
import socket
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

import httpx

from app.adapters.base import Chain, Transfer
from app.adapters.links import addr_url, tx_url
from app.adapters.registry import registry
from app.agent import intake
from app.agent.states import utcnow
from app.enrich import prices
from app.store.db import Store

log = logging.getLogger(__name__)

MAX_ALERTS_PER_CHECK = 10
WEBHOOK_TIMEOUT_S = 8.0


class WatchError(ValueError):
    """User-facing watchlist error with an HTTP status hint."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _fmt_decimal(value: Decimal | None) -> str | None:
    if value is None:
        return None
    try:
        return format(value, "f")
    except (ValueError, TypeError):
        return str(value)


def validate_webhook_url(url: str | None) -> str | None:
    """Allow only public HTTPS webhook URLs; reject localhost/private targets."""
    if url is None:
        return None
    cleaned = url.strip()
    if not cleaned:
        return None
    if len(cleaned) > 500:
        raise WatchError("webhook_url is too long")
    try:
        parsed = urlparse(cleaned)
    except ValueError as exc:
        raise WatchError("invalid webhook_url") from exc
    if parsed.scheme.lower() != "https":
        raise WatchError("webhook_url must use https://")
    if not parsed.hostname:
        raise WatchError("webhook_url must include a host")
    host = parsed.hostname.lower().rstrip(".")
    if (
        host in {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}
        or host.endswith(".localhost")
        or host.endswith(".local")
        or host.endswith(".internal")
    ):
        raise WatchError("webhook_url cannot target localhost or private hosts")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and not ip.is_global:
        raise WatchError("webhook_url cannot target private, loopback, or reserved IPs")
    return cleaned


def _assert_public_host(host: str) -> None:
    """Resolve the hostname and reject any non-public address (DNS rebinding guard)."""
    host = host.lower().rstrip(".")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if not ip.is_global:
            raise WatchError("webhook_url cannot target private, loopback, or reserved IPs")
        return
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WatchError(f"webhook host could not be resolved: {host}") from exc
    for info in infos:
        raw = str(info[4][0]).split("%", 1)[0]
        try:
            resolved = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if not resolved.is_global:
            raise WatchError("webhook_url resolves to a private or local address")


def _sorted_transfers(data: Any) -> list[Transfer]:
    transfers = list(getattr(data, "transfers", []) or [])
    transfers.sort(
        key=lambda t: (
            t.timestamp,
            t.amount,
            t.usd_value if t.usd_value is not None else Decimal(0),
            t.tx_hash,
        ),
        reverse=True,
    )
    return transfers


def _newest_unique(transfers: list[Transfer]) -> list[Transfer]:
    seen: set[str] = set()
    out: list[Transfer] = []
    for transfer in transfers:
        if not transfer.tx_hash or transfer.tx_hash in seen:
            continue
        seen.add(transfer.tx_hash)
        out.append(transfer)
    return out


def _newer_than_cursor(transfers: list[Transfer], last_tx_hash: str | None,
                       last_tx_at: str | None) -> list[Transfer]:
    if not transfers:
        return []
    if not last_tx_hash:
        return transfers[:MAX_ALERTS_PER_CHECK]
    for index, transfer in enumerate(transfers):
        if transfer.tx_hash == last_tx_hash:
            return transfers[:index][:MAX_ALERTS_PER_CHECK]
    cutoff = _parse_iso(last_tx_at)
    if cutoff is not None:
        return [
            transfer for transfer in transfers
            if transfer.timestamp.astimezone(UTC) > cutoff
        ][:MAX_ALERTS_PER_CHECK]
    return []


def _counterparty(transfer: Transfer) -> str:
    direction = transfer.direction.value
    if direction == "out":
        return transfer.to_addr
    if direction == "in":
        return transfer.from_addr
    return transfer.to_addr or transfer.from_addr


def _short(value: str | None, head: int = 8, tail: int = 6) -> str:
    text = value or ""
    if len(text) <= head + tail + 1:
        return text
    return f"{text[:head]}…{text[-tail:]}"


def _alert_from_transfer(watch: dict[str, Any], transfer: Transfer) -> dict[str, Any]:
    return {
        "id": "walt_" + secrets.token_hex(8),
        "watch_id": watch["id"],
        "address": watch["address"],
        "chain": watch["chain"],
        "tx_hash": transfer.tx_hash,
        "direction": transfer.direction.value,
        "symbol": transfer.asset.symbol,
        "amount": _fmt_decimal(transfer.amount),
        "usd_value": _fmt_decimal(transfer.usd_value),
        "counterparty": _counterparty(transfer),
        "timestamp": _iso(transfer.timestamp),
        "explorer_url": tx_url(watch["chain"], transfer.tx_hash),
        "seen": False,
        "created_at": utcnow(),
    }


def _watch_label(watch: dict[str, Any]) -> str:
    label = str(watch.get("label") or "").strip()
    return label or _short(watch.get("address"), 8, 6)


def _format_alert_content(watch: dict[str, Any], alerts: list[dict[str, Any]],
                          test: bool = False) -> str:
    title = "[TEST ALERT]" if test else "Azimuth wallet alert"
    lines = [f"{title} {_watch_label(watch)} ({watch.get('chain')})"]
    for alert in alerts[:10]:
        direction = str(alert.get("direction") or "TX").upper()
        amount = " ".join(
            part for part in [str(alert.get("amount") or ""), str(alert.get("symbol") or "")]
            if part
        ).strip()
        usd = alert.get("usd_value")
        usd_text = f" (${usd})" if usd not in (None, "") else ""
        counterparty = _short(str(alert.get("counterparty") or ""), 8, 6)
        tx_hash = _short(str(alert.get("tx_hash") or ""), 10, 6)
        when = str(alert.get("timestamp") or "")
        lines.append(
            f"- {direction} {amount}{usd_text} with {counterparty} · tx {tx_hash} · {when}"
        )
        explorer = alert.get("explorer_url")
        if explorer:
            lines.append(f"  {explorer}")
    if test:
        lines.append("This is a test ping from Azimuth Wallet Watch.")
    return "\n".join(lines)[:1900]


def _is_discord_webhook(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in {"discord.com", "discordapp.com"} or host.endswith(
        (".discord.com", ".discordapp.com")
    )


def build_webhook_payload(watch: dict[str, Any], alerts: list[dict[str, Any]],
                          test: bool = False) -> dict[str, Any]:
    content = _format_alert_content(watch, alerts, test=test)
    url = str(watch.get("webhook_url") or "")
    if _is_discord_webhook(url):
        return {
            "content": content,
            "embeds": [
                {
                    "title": "[TEST ALERT] Azimuth Wallet Watch" if test
                    else "Azimuth Wallet Watch",
                    "description": content[:4000],
                    "color": 0x4F46E5,
                }
            ],
        }
    return {
        "content": content,
        "event": "watch_test" if test else "watch_alert",
        "test": test,
        "watch": {
            "id": watch.get("id"),
            "address": watch.get("address"),
            "chain": watch.get("chain"),
            "label": watch.get("label"),
        },
        "alerts": alerts,
    }


async def _post_webhook(url: str, payload: dict[str, Any]) -> bool:
    validate_webhook_url(url)
    parsed = urlparse(url)
    _assert_public_host(parsed.hostname or "")
    async with httpx.AsyncClient(timeout=WEBHOOK_TIMEOUT_S, follow_redirects=False) as client:
        response = await client.post(url, json=payload)
        response.raise_for_status()
    return True


async def _deliver_webhook(watch: dict[str, Any], alerts: list[dict[str, Any]],
                           test: bool = False) -> bool:
    url = watch.get("webhook_url")
    if not url:
        return False
    try:
        payload = build_webhook_payload(watch, alerts, test=test)
        return await _post_webhook(str(url), payload)
    except Exception as exc:  # noqa: BLE001
        log.warning("watch webhook failed for %s: %s", watch.get("id"), exc)
        return False


async def register_watch(store: Store, address: str, label: str | None = None,
                         webhook_url: str | None = None) -> dict[str, Any]:
    try:
        subject = intake.detect(address)
    except intake.InputError as exc:
        raise WatchError(str(exc)) from exc
    if subject.kind != "address":
        raise WatchError("watchlist accepts wallet addresses only, not transaction hashes")
    try:
        chain = Chain(subject.chain)
    except ValueError as exc:
        raise WatchError(f"chain {subject.chain} is not supported for watching") from exc
    adapter = registry.get(chain)
    if adapter is None:
        raise WatchError(f"chain {subject.chain} is not supported for watching")
    webhook = validate_webhook_url(webhook_url)
    cleaned_label = (label or "").strip()[:80] or None

    try:
        result = await adapter.transfers(subject.address, limit=MAX_ALERTS_PER_CHECK)
    except Exception as exc:  # noqa: BLE001
        raise WatchError(f"could not fetch latest transfers: {exc}", 502) from exc
    if not result.ok:
        detail = result.error.detail if result.error else "adapter error"
        raise WatchError(f"could not fetch latest transfers: {detail}", 502)

    transfers = _newest_unique(_sorted_transfers(result.data))
    baseline = transfers[0] if transfers else None
    watch_id = "watch_" + secrets.token_hex(8)
    created_at = utcnow()
    return await store.add_watch(
        watch_id,
        subject.address,
        subject.chain,
        cleaned_label,
        webhook,
        baseline.tx_hash if baseline else None,
        _iso(baseline.timestamp) if baseline else None,
        created_at,
    )


async def _check_one(store: Store, watch: dict[str, Any]) -> list[dict[str, Any]]:
    watch_id = watch["id"]
    checked_at = utcnow()
    try:
        chain = Chain(watch["chain"])
    except ValueError:
        log.warning("watch %s has unknown chain %s", watch_id, watch.get("chain"))
        return []
    adapter = registry.get(chain)
    if adapter is None:
        log.warning("watch %s chain adapter missing for %s", watch_id, watch.get("chain"))
        await store.update_watch_cursor(
            watch_id, watch.get("last_tx_hash"), watch.get("last_tx_at"), checked_at)
        return []

    try:
        result = await adapter.transfers(
            watch["address"], limit=MAX_ALERTS_PER_CHECK)
    except Exception as exc:  # noqa: BLE001
        log.warning("watch check failed for %s: %s", watch_id, exc)
        await store.update_watch_cursor(
            watch_id, watch.get("last_tx_hash"), watch.get("last_tx_at"), checked_at)
        return []
    if not result.ok:
        detail = result.error.detail if result.error else "adapter error"
        log.warning("watch check failed for %s: %s", watch_id, detail)
        await store.update_watch_cursor(
            watch_id, watch.get("last_tx_hash"), watch.get("last_tx_at"), checked_at)
        return []

    transfers = _newest_unique(_sorted_transfers(result.data))
    new_transfers = _newer_than_cursor(
        transfers, watch.get("last_tx_hash"), watch.get("last_tx_at"))
    if new_transfers:
        await prices.annotate(new_transfers)

    saved_alerts: list[dict[str, Any]] = []
    for transfer in new_transfers:
        alert = _alert_from_transfer(watch, transfer)
        saved = await store.add_watch_alert(alert)
        if saved is not None:
            saved_alerts.append(saved)

    newest = transfers[0] if transfers else None
    next_hash = newest.tx_hash if newest else watch.get("last_tx_hash")
    next_at = _iso(newest.timestamp) if newest else watch.get("last_tx_at")
    await store.update_watch_cursor(watch_id, next_hash, next_at, checked_at)

    if saved_alerts and watch.get("webhook_url"):
        await _deliver_webhook(watch, saved_alerts, test=False)
    return saved_alerts


async def check_watches(store: Store, watch_id: str | None = None) -> dict[str, Any]:
    if watch_id:
        watch = await store.get_watch(watch_id)
        if watch is None:
            raise WatchError("unknown watch", 404)
        watches = [watch]
    else:
        watches = await store.list_watches()
    checked = 0
    new_alerts: list[dict[str, Any]] = []
    for watch in watches:
        checked += 1
        new_alerts.extend(await _check_one(store, watch))
    return {"checked": checked, "new_alerts": new_alerts}


async def send_test_ping(store: Store, watch_id: str) -> dict[str, Any]:
    watch = await store.get_watch(watch_id)
    if watch is None:
        raise WatchError("unknown watch", 404)
    now = utcnow()
    alert = {
        "id": "walt_" + secrets.token_hex(8),
        "watch_id": watch["id"],
        "address": watch["address"],
        "chain": watch["chain"],
        "tx_hash": "test-" + secrets.token_hex(6),
        "direction": "test",
        "symbol": "TEST",
        "amount": "[TEST ALERT]",
        "usd_value": None,
        "counterparty": "Azimuth test ping",
        "timestamp": now,
        "explorer_url": addr_url(watch["chain"], watch["address"]),
        "seen": False,
        "created_at": now,
    }
    saved = await store.add_watch_alert(alert)
    if saved is None:
        raise WatchError("could not create test alert", 500)
    webhook_sent = False
    if watch.get("webhook_url"):
        webhook_sent = await _deliver_webhook(watch, [saved], test=True)
    return {"ok": True, "webhook_sent": webhook_sent, "alert": saved}
