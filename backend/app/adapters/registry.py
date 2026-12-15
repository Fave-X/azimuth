"""Adapter registry: chain -> adapter instance, capability lookup, health."""

from __future__ import annotations

from app.adapters.base import Capability, Chain, ChainAdapter
from app.adapters.tron import TronAdapter


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[Chain, ChainAdapter] = {Chain.TRON: TronAdapter()}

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

    async def health(self) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []
        for chain, adapter in self._adapters.items():
            ok, detail = await adapter.health()
            rows.append({"chain": chain.value, "ok": ok, "detail": detail,
                         "capabilities": sorted(c.value for c in adapter.capabilities)})
        return rows

    async def aclose(self) -> None:
        for adapter in self._adapters.values():
            closer = getattr(getattr(adapter, "http", None), "aclose", None)
            if closer:
                await closer()


registry = AdapterRegistry()
