"""Input parsing: which chain is this, and is it an address or a transaction."""

from __future__ import annotations

import re

from app.adapters.evm import EVM_PRIORITY
from app.adapters.tron import _b58decode  # noqa: PLC2701  (internal codec)
from app.agent.context import Subject

TRON_RE = re.compile(r"^T[1-9A-HJ-NP-Za-km-z]{33}$")
EVM_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")
BTC_RE = re.compile(r"^(bc1[a-z0-9]{25,62}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})$")
TX_EVM_RE = re.compile(r"^0x[a-fA-F0-9]{64}$")
TX_HEX_RE = re.compile(r"^[a-fA-F0-9]{64}$")
BASE58_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")

EVM_CHAINS = [c.value for c in EVM_PRIORITY]


class InputError(ValueError):
    pass


def detect(subject_raw: str) -> Subject:
    raw = (subject_raw or "").strip()
    if not raw:
        raise InputError("empty subject")

    if TX_EVM_RE.match(raw):
        return Subject(raw=raw, address=raw.lower(), chain="ethereum", kind="tx",
                       family="evm", evm_chains=EVM_CHAINS)

    if TX_HEX_RE.match(raw):
        # Bare 64-hex is ambiguous: TRON first, then Bitcoin, then THORChain.
        return Subject(raw=raw, address=raw.lower(), chain="unknown", kind="tx",
                       family="tx")

    if EVM_RE.match(raw):
        # Lowercase is the canonical form for querying; mixed-case EIP-55
        # checksums are not verified here (no keccak dependency).
        return Subject(raw=raw, address=raw.lower(), chain="ethereum", family="evm",
                       evm_chains=EVM_CHAINS)

    if TRON_RE.match(raw):
        try:
            decoded = _b58decode(raw)
        except ValueError as exc:
            raise InputError("invalid TRON base58 address") from exc
        if len(decoded) != 25 or decoded[:1] != b"\x41":
            raise InputError("invalid TRON address checksum or prefix")
        return Subject(raw=raw, address=raw, chain="tron", family="tron")

    if BTC_RE.match(raw):
        if raw.startswith("bc1"):
            return Subject(raw=raw, address=raw, chain="bitcoin", family="bitcoin")
        try:
            decoded = _b58decode(raw)
        except ValueError as exc:
            raise InputError("invalid Bitcoin base58 address") from exc
        if len(decoded) != 25:
            raise InputError("invalid Bitcoin address length")
        return Subject(raw=raw, address=raw, chain="bitcoin", family="bitcoin")

    if BASE58_RE.match(raw):
        try:
            decoded = _b58decode(raw)
        except ValueError as exc:
            raise InputError("invalid base58 address") from exc
        if len(decoded) == 32:
            return Subject(raw=raw, address=raw, chain="solana", family="solana")

    raise InputError(
        "unrecognised input; expected an address (TRON T…, EVM 0x…, Bitcoin bc1…/1…/3…, "
        "Solana base58) or a 64-hex transaction hash")
