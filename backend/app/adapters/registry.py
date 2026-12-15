"""Adapter registry: chain -> adapter instance, capability lookup, health."""

from __future__ import annotations

from app.adapters.base import Capability, Chain, ChainAdapter
from app.adapters.bitcoin import BitcoinAdapter
from app.adapters.evm import (
    DISPLAY,
    EVM_CHAIN_IDS,
    EVM_PRIORITY,
    ROUTESCAN_CHAINS,
    EvmAdapter,
    EvmBackend,
)
from app.adapters.http import HttpSource
from app.adapters.solana import SolanaAdapter
from app.adapters.thorchain import ThorchainAdapter
from app.adapters.tron import TronAdapter
from app.config import settings

ROUTESCAN_BASE = "https://api.routescan.io/v2/network/mainnet/evm/{chain_id}/etherscan/api"


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[Chain, ChainAdapter] = {}
        self._sources: list[HttpSource] = []

        self._adapters[Chain.TRON] = TronAdapter()

        etherscan = HttpSource(
            name="etherscan",
            base_url="https://api.etherscan.io/v2/api",
            cache_ttl_s=settings.cache_ttl_transfers_s,
            rate_per_s=2.5,  # global budget, under Etherscan's 3 req/s free tier
        )
        self._sources.append(etherscan)

        for chain in EVM_PRIORITY:
            primary = EvmBackend(etherscan, f"Etherscan V2 ({DISPLAY[chain]})", keyed=True)
            fallbacks: list[EvmBackend] = []
            if chain in ROUTESCAN_CHAINS:
                routescan = HttpSource(
                    name=f"routescan-{chain.value}",
                    base_url=ROUTESCAN_BASE.format(chain_id=EVM_CHAIN_IDS[chain]),
                    cache_ttl_s=settings.cache_ttl_transfers_s,
                    rate_per_s=2.0,
                )
                self._sources.append(routescan)
                fallbacks.append(EvmBackend(routescan, f"Routescan ({DISPLAY[chain]})", keyed=False))
            if chain == Chain.OPTIMISM:
                # Routescan reports Optimism as unsupported; Blockscout answers it.
                blockscout = HttpSource(
                    name="blockscout-optimism",
                    base_url="https://optimism.blockscout.com/api",
                    cache_ttl_s=settings.cache_ttl_transfers_s,
                    rate_per_s=1.5,
                )
                self._sources.append(blockscout)
                fallbacks.append(EvmBackend(blockscout, "Blockscout (Optimism)", keyed=False))
            self._adapters[chain] = EvmAdapter(chain, primary, fallbacks)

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
        for adapter in self._adapters.values():
            closer = getattr(adapter, "aclose", None)
            if closer is not None:
                await closer()
        for source in self._sources:
            await source.aclose()


registry = AdapterRegistry()
