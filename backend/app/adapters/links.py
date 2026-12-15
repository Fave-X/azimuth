"""Explorer links per chain, shared by evidence records and the graph."""

from __future__ import annotations

from app.adapters.evm import EXPLORERS
from app.adapters.base import Chain

TRON_TX = "https://tronscan.org/#/transaction/{hash}"
TRON_ADDR = "https://tronscan.org/#/address/{addr}"
BTC_TX = "https://mempool.space/tx/{hash}"
BTC_ADDR = "https://mempool.space/address/{addr}"
SOL_TX = "https://solscan.io/tx/{hash}"
SOL_ADDR = "https://solscan.io/account/{addr}"
THOR_TX = "https://thorchain.net/tx/{hash}"
THOR_ADDR = "https://thorchain.net/address/{addr}"


def tx_url(chain: str, tx_hash: str) -> str:
    try:
        c = Chain(chain)
    except ValueError:
        return ""
    if c == Chain.TRON:
        return TRON_TX.format(hash=tx_hash)
    if c == Chain.BITCOIN:
        return BTC_TX.format(hash=tx_hash)
    if c == Chain.SOLANA:
        return SOL_TX.format(hash=tx_hash)
    if c == Chain.THORCHAIN:
        return THOR_TX.format(hash=tx_hash)
    base = EXPLORERS.get(c)
    return f"{base}/tx/{tx_hash}" if base else ""


def addr_url(chain: str, address: str) -> str:
    try:
        c = Chain(chain)
    except ValueError:
        return ""
    if c == Chain.TRON:
        return TRON_ADDR.format(addr=address)
    if c == Chain.BITCOIN:
        return BTC_ADDR.format(addr=address)
    if c == Chain.SOLANA:
        return SOL_ADDR.format(addr=address)
    if c == Chain.THORCHAIN:
        return THOR_ADDR.format(addr=address)
    base = EXPLORERS.get(c)
    return f"{base}/address/{address}" if base else ""
