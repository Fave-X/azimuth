"""Input parsing: which chain is this, and is it an address we can investigate."""

from __future__ import annotations

import re

from app.adapters.tron import _b58decode  # noqa: PLC2701  (internal codec)
from app.agent.context import Subject

TRON_RE = re.compile(r"^T[1-9A-HJ-NP-Za-km-z]{33}$")
EVM_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")
BTC_RE = re.compile(r"^(bc1[a-z0-9]{25,62}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})$")
TX_HEX_RE = re.compile(r"^(0x)?[a-fA-F0-9]{64}$")


class InputError(ValueError):
    pass


def detect(subject_raw: str) -> Subject:
    raw = (subject_raw or "").strip()
    if not raw:
        raise InputError("empty subject")
    if TX_HEX_RE.match(raw):
        raise InputError(
            "transaction hashes are not supported in this build; provide a wallet address"
        )
    if EVM_RE.match(raw):
        raise InputError(
            "EVM addresses arrive in Phase 2b (Etherscan V2 adapter); this build supports TRON"
        )
    if BTC_RE.match(raw):
        raise InputError("Bitcoin addresses arrive in Phase 2b; this build supports TRON")
    if TRON_RE.match(raw):
        try:
            decoded = _b58decode(raw)
        except ValueError as exc:
            raise InputError("invalid TRON base58 address") from exc
        if len(decoded) != 25 or decoded[:1] != b"\x41":
            raise InputError("invalid TRON address checksum or prefix")
        return Subject(raw=raw, address=raw, chain="tron", kind="address")
    raise InputError("unrecognised address format; expected a TRON address (T...)")
