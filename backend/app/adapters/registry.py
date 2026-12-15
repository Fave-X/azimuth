"""Adapter registry: chain -> adapter instance, capability lookup, health."""

from __future__ import annotations

from app.adapters.base import Capability, Chain, ChainAdapter
from app.adapters.bitcoin import BitcoinAdapter
from app.adapters.evm import EVM_PRIORITY, EvmAdapter
from app.adapters.http import HttpSource
from app.adapters.solana import SolanaAdapter
from app.adapters.thorchain import ThorchainAdapter
from app.adapters.tron import TronAdapter
from app.config import settings


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[Chain, ChainAdapter] = {}
        self._shared_http: dict[str, HttpSource] = {}

        self._adapters[Chain.TRON] = TronAdapter()

        etherscan = HttpSource(
            name="etherscan",
            base_url="https://api.etherscan.io/v2/api",
            cache_ttl_s=settings.cache_ttl_transfers_s,
            rate_per_s=2.5,  # global budget, under Etherscan's 3 req/s free tier
            headers={},
        )
        self._shared_http["etherscan"] = etherscan
        for chain in EVM_PRIORITY:
            self._adapters[chain] = EvmAdapter(chain, etherscan)

        self._adapters[Chain.THORCHAIN] = ThorchainAdapter()
        self._adapters[Chain.BITCOIN] = BitcoinAdapter()
        self._adapters[Chain.SOLANA] = SolanaAdapter()

    def get(self, chain: Chain) -> ChainAdapter | None:
        return self._adapters.get(chain)

    def require(self, chain: Chain) -> ChainAdapter:
        adapter = self._adapters.get(chain)
        if adapter is None:
            raise KeyError(f"no adapter registered for {chain}")
        return adapter

    def supports(self, chain: Chain, capability: Capability) -> bool:
        adapter = self._adapters.get(chain)
        return bool(adapter and capability in adapter.capabilities)

    def chains(self) -> list[Chain]:
        return sorted(self._adapters, key=lambda c: c.value)

    def evm_chains(self) -> list[Chain]:
        return [c for c in EVM_PRIORITY if c in self._adapters]

    async def health(self) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []
        for chain, adapter in self._adapters.items():
            ok, detail = await adapter.health()
            rows.append({"chain": chain.value, "ok": ok, "detail": detail,
                         "capabilities": sorted(c.value for c in adapter.capabilities)})
        return rows

    async def aclose(self) -> None:
        closed: set[int] = set()
        for adapter in self._adapters.values():
            closer = getattr(adapter, "aclose", None)
            if closer is not None and id(adapter) not in closed:
                await closer()
                closed.add(id(adapter))
                continue
            http = getattr(adapter, "http", None)
            if http is not None and id(http) not in closed:
                await http.aclose()
                closed.add(id(http))


registry = AdapterRegistry()
