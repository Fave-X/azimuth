"""Labels: curated entities, OFAC SDN address matching, and a volume heuristic.

Rules:
- OFAC matching is exact-address only, and always carries
  "address match, not a compliance determination".
- Curated entries carry their source.
- Heuristics are labelled as heuristics, never as named entities.
- If the SDN list cannot be loaded, screening is reported unavailable; the tool
  never claims an address is not sanctioned.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from app.adapters.base import Transfer
from app.config import settings

OFAC_URL = "https://www.treasury.gov/ofac/downloads/sdn.csv"
OFAC_TTL_S = 24 * 3600
OFAC_NOTE = "address match, not a compliance determination"

OFAC_CHAIN_MAP = {
    "XBT": "bitcoin",
    "ETH": "ethereum",
    "TRX": "tron",
    "SOL": "solana",
    "LTC": "litecoin",
    "BCH": "bitcoin-cash",
    "DOGE": "doge",
    "DASH": "dash",
    "ZEC": "zcash",
    "XMR": "monero",
}


@dataclass(frozen=True, slots=True)
class Label:
    address: str
    chain: str
    label: str
    cls: str  # exchange | bridge | mixer | sanctioned | service
    source: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"address": self.address, "chain": self.chain, "label": self.label,
                "class": self.cls, "source": self.source, "note": self.note}


CURATED: dict[tuple[str, str], Label] = {}


def _curate(chain: str, address: str, label: str, cls: str, source: str) -> None:
    key = (chain, address.lower() if chain == "ethereum" else address)
    CURATED[key] = Label(address=address, chain=chain, label=label, cls=cls, source=source)


_curate("ethereum", "0x28c6c06298d514db089934071355e5743bf21d60", "Binance 14", "exchange",
        "Etherscan public nametag")
_curate("ethereum", "0x21a31ee1afc51d94c2efccaa2092ad1028285549", "Binance 15", "exchange",
        "Etherscan public nametag")
_curate("ethereum", "0x503828976d22510aad0201ac7ec88293211d0b", "Coinbase 10", "exchange",
        "Etherscan public nametag")
_curate("tron", "TU4vEruvZwLLkSfV9bNw12EJTPvNr7Pvaa", "Bybit hot wallet", "exchange",
        "Bitquery label")
_curate("tron", "TJtEySoVuAkk3xwXghLgrUFVKSMq9JkE18", "HitBTC hot wallet", "exchange",
        "Bitquery label")
_curate("tron", "TMXawuHt4RoYUQ9pynNsyzqpTxxxLKZHsY", "CCE Cash hot wallet", "exchange",
        "Bitquery label")
_curate("ethereum", "0xd37bbe5744d730a1d98d8dc97c42f0ca46ad7146", "THORChain router", "bridge",
        "THORChain documentation")
_curate("ethereum", "0xd90e2f925da726b50c4ed8d0fb90ad053324f31b", "Tornado Cash router", "mixer",
        "OFAC SDN / public record")
_curate("ethereum", "0x722122df12d4e14e13ac3b6895a86e84145b6967", "Tornado Cash 2", "mixer",
        "OFAC SDN / public record")

_ofac: dict[str, set[str]] = {}
_state: dict[str, Any] = {"loaded": False, "available": False, "fetched_at": None, "error": None}
_lock = asyncio.Lock()


def _norm(chain: str, address: str) -> str:
    return address.lower() if chain in {"ethereum", "bsc", "base", "arbitrum", "optimism",
                                        "polygon", "avalanche"} else address


def _cache_file():
    return settings.cache_dir / "ofac" / "addresses.json"


def _parse(text: str) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for code, address in re.findall(r"Digital Currency Address - ([A-Z0-9]+) ([A-Za-z0-9]+)", text):
        chain = OFAC_CHAIN_MAP.get(code)
        if not chain:
            continue
        out.setdefault(chain, set()).add(_norm(chain, address))
    return out


def load(force: bool = False) -> bool:
    """Load the SDN list from cache or download it. Blocking; call in a thread."""
    if _state["loaded"] and not force:
        return bool(_state["available"])
    cache = _cache_file()
    if cache.exists():
        try:
            blob = json.loads(cache.read_text(encoding="utf-8"))
            age = time.time() - float(blob.get("fetched_at") or 0)
            if age <= OFAC_TTL_S and not force:
                _ofac.update({k: set(v) for k, v in blob["addresses"].items()})
                _state.update(loaded=True, available=True,
                              fetched_at=blob.get("fetched_at"))
                return True
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            pass

    try:
        response = httpx.get(OFAC_URL, timeout=45, follow_redirects=True)
        response.raise_for_status()
        parsed = _parse(response.text)
        if not parsed:
            raise ValueError("no digital currency addresses parsed")
    except Exception as exc:  # noqa: BLE001
        _state.update(loaded=True, available=bool(_ofac), error=str(exc)[:200])
        return bool(_ofac)

    _ofac.clear()
    _ofac.update(parsed)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({
        "fetched_at": time.time(),
        "source": OFAC_URL,
        "addresses": {k: sorted(v) for k, v in parsed.items()},
    }), encoding="utf-8")
    _state.update(loaded=True, available=True, error=None,
                  fetched_at=datetime.now(UTC).isoformat())
    return True


async def ensure_loaded() -> bool:
    async with _lock:
        if _state["loaded"]:
            return bool(_state["available"])
        return await asyncio.to_thread(load)


def available() -> bool:
    return bool(_state["available"])


def status() -> dict[str, Any]:
    return {"available": bool(_state["available"]), "loaded": bool(_state["loaded"]),
            "fetched_at": _state["fetched_at"], "error": _state["error"],
            "counts": {k: len(v) for k, v in _ofac.items()}}


def lookup(chain: str, address: str) -> Label | None:
    if not address:
        return None
    norm = _norm(chain, address)
    if norm in _ofac.get(chain, set()):
        return Label(address=address, chain=chain, label="OFAC SDN match", cls="sanctioned",
                     source="OFAC SDN", note=OFAC_NOTE)
    return CURATED.get((chain, norm))


def annotate(ctx: Any, transfers: list[Transfer], address: str) -> None:
    """Attach labels for the subject and its counterparties (local, no network)."""
    subject_label = lookup(ctx.subject.chain if ctx.subject else "", address)
    if subject_label:
        ctx.labels[(subject_label.chain, _norm(subject_label.chain, address))] = subject_label
    seen: set[tuple[str, str]] = set()
    for t in transfers:
        other = t.to_addr if t.direction.value == "out" else t.from_addr
        key = (t.chain.value, _norm(t.chain.value, other))
        if key in seen:
            continue
        seen.add(key)
        label = lookup(t.chain.value, other)
        if label:
            ctx.labels[key] = label
        if len(seen) >= 80:
            break


def heuristic_label(unique_counterparties: int, transfers: int) -> Label | None:
    """Volume alone is not evidence of anything; this is a display heuristic.

    The threshold is deliberately high so a busy victim wallet is not described
    as a service. Named labels always take precedence over this.
    """
    if unique_counterparties >= 200 and transfers >= 300:
        return Label(address="", chain="", label="high-volume service (heuristic)",
                     cls="service", source="heuristic", note="volume heuristic, not a finding")
    return None
