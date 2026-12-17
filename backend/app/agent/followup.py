"""Evidence-scoped follow-up Q&A.

The answer is generated from the stored investigation only: the fact sheet, the
claims that already passed validation, stored transfers, and the evidence rows
in SQLite. A deterministic question-scoped context builder computes token
totals and running balances before the model is called, so follow-up answers can
be specific without ever inventing a number. The model still goes through the
same V1-V6 checks as the report.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace
from typing import Any

from app.agent import validate
from app.agent.observe import fmt_amount
from app.agent.prompts import FOLLOWUP_INSTRUCTION, SYSTEM_PROMPT
from app.agent.states import utcnow
from app.agent.tools import TOOL_SCHEMAS
from app.nexus.client import NexusError
from app.nexus.telemetry import fingerprint
from app.store.db import Store

PROMPT_FINGERPRINT = fingerprint(SYSTEM_PROMPT, TOOL_SCHEMAS)

REFUSAL = ("The stored evidence for this investigation does not contain enough to answer "
           "that question.")

MAX_EVIDENCE_ROWS = 160
MAX_FLOW_ROWS = 100
MAX_LEDGER_ROWS = 120

CHAIN_NAMES = {
    "ethereum": "Ethereum",
    "arbitrum": "Arbitrum",
    "polygon": "Polygon",
    "avalanche": "Avalanche",
    "optimism": "Optimism",
    "base": "Base",
    "bsc": "BSC",
    "doge": "DOGE",
    "litecoin": "LTC",
    "bitcoin-cash": "BCH",
    "xrp": "XRP",
    "tron": "TRON",
    "bitcoin": "Bitcoin",
    "solana": "Solana",
    "thorchain": "THORChain",
}

TOKEN_STOPWORDS = {
    "A", "ABOUT", "ADDRESS", "ALL", "AMOUNT", "AN", "AND", "ANY", "API", "ARE", "AS", "AT",
    "AVALANCHE", "BASE", "BE", "BITCOIN", "BLOCK", "BSC", "BUY", "BOUGHT", "BY", "CAN", "CHAIN",
    "CHAINS", "COULD", "CSV", "DATE", "DID", "DO", "DOES", "ETHEREUM", "EVM", "EXPLORER",
    "EXPLORER", "ETHERSCAN", "FIND", "FOR", "FROM", "GO", "GONE", "HACK", "HACKED", "HAS",
    "HAVE", "HASH", "HOW", "I", "ID", "IN", "INTO", "IP", "IS", "IT", "JSON", "LEFT", "LIST",
    "ME", "MY", "OF", "ON", "OPTIMISM", "OR", "OUR", "OUT", "PLEASE", "POLYGON", "PROOF",
    "RECEIVED", "SENT", "SELL", "SHOW", "SOLD", "SOLANA", "STOLEN", "SWAP", "SWAPPED", "TELL",
    "THAT", "THE", "THIS", "THORCHAIN", "TIME", "TO", "TOKEN", "TOKENS", "TRANSFER",
    "TRANSFERS", "TRON", "TRONSCAN", "TX", "URL", "USD", "UTC", "WALLET", "WAS", "WE", "WERE",
    "WHAT", "WHEN", "WHERE", "WHICH", "WHO", "WHY", "WITH", "WOULD", "YOU", "YOUR",
}

SYMBOL_TOKEN_RE = re.compile(r"\$([A-Za-z][A-Za-z0-9._-]{0,19})")
BARE_UPPER_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,14})\b")
QUESTION_ADDRESS_RE = re.compile(
    r"\b(0x[a-fA-F0-9]{40}|T[1-9A-HJ-NP-Za-km-z]{33}|bc1[a-z0-9]{25,62})\b"
)
QUESTION_TX_RE = re.compile(r"\b(?:0x)?[a-fA-F0-9]{64}\b")


def _unique(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        key = item.lower()
        if key and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _dec(value: Any) -> Decimal:
    if value is None or isinstance(value, bool):
        return Decimal(0)
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal(0)


def _fmt_num(value: Any) -> str:
    return fmt_amount(_dec(value))


def _date_time(value: Any) -> tuple[str, str]:
    if not value:
        return "unknown", "unknown"
    text = str(value)
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        dt = dt.astimezone(UTC)
        return dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M:%S UTC")
    except ValueError:
        date = text[:10] if len(text) >= 10 else "unknown"
        time = f"{text[11:19]} UTC" if len(text) >= 19 else "unknown"
        return date, time


def _counterparty(transfer: dict[str, Any]) -> str:
    direction = str(transfer.get("direction") or "")
    if direction == "out":
        return str(transfer.get("to_addr") or transfer.get("from_addr") or "")
    if direction == "in":
        return str(transfer.get("from_addr") or transfer.get("to_addr") or "")
    return str(transfer.get("to_addr") or transfer.get("from_addr") or "")


def _symbol_in_text(symbol: str, text: str) -> bool:
    if not symbol or not text:
        return False
    pattern = r"(?<![A-Za-z0-9])" + re.escape(symbol) + r"(?![A-Za-z0-9])"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _known_symbols(result: dict[str, Any], transfers: list[dict[str, Any]],
                   flows: list[dict[str, Any]]) -> set[str]:
    symbols: set[str] = set()
    for transfer in transfers:
        symbol = str(transfer.get("symbol") or "").strip().upper()
        if symbol:
            symbols.add(symbol)
    for flow in flows:
        symbol = str(flow.get("symbol") or "").strip().upper()
        if symbol:
            symbols.add(symbol)
    for flow in result.get("flows") or []:
        if isinstance(flow, dict):
            symbol = str(flow.get("symbol") or "").strip().upper()
            if symbol:
                symbols.add(symbol)
    graph = result.get("graph") or {}
    for edge in graph.get("edges") or []:
        if isinstance(edge, dict):
            symbol = str(edge.get("symbol") or "").strip().upper()
            if symbol:
                symbols.add(symbol)
    return symbols


def _parse_question(question: str, known_symbols: set[str]
                    ) -> tuple[list[str], list[str], list[str]]:
    text = question or ""
    tx_hashes = _unique([m.group(0) for m in QUESTION_TX_RE.finditer(text)])
    cleaned = QUESTION_TX_RE.sub(" ", text)
    addresses = _unique([m.group(1) for m in QUESTION_ADDRESS_RE.finditer(cleaned)])
    cleaned = QUESTION_ADDRESS_RE.sub(" ", cleaned)

    symbols: list[str] = []
    for match in SYMBOL_TOKEN_RE.finditer(cleaned):
        symbol = match.group(1).strip("._-").upper()
        if symbol and symbol not in symbols:
            symbols.append(symbol)

    for symbol in sorted(known_symbols, key=len, reverse=True):
        if len(symbol) < 2 or symbol in symbols:
            continue
        pattern = r"(?<![A-Za-z0-9])\$?" + re.escape(symbol) + r"(?![A-Za-z0-9])"
        if re.search(pattern, cleaned, re.IGNORECASE):
            symbols.append(symbol)

    for match in BARE_UPPER_RE.finditer(cleaned):
        symbol = match.group(1).upper()
        if symbol in TOKEN_STOPWORDS or len(symbol) < 2 or len(symbol) > 15:
            continue
        if symbol not in symbols:
            symbols.append(symbol)

    return symbols, addresses, tx_hashes


def _matches_any_transfer(transfer: dict[str, Any], symbols: set[str],
                          addresses: set[str], tx_hashes: set[str]) -> bool:
    symbol = str(transfer.get("symbol") or "").upper()
    if symbol and symbol in symbols:
        return True
    tx_hash = str(transfer.get("tx_hash") or "").lower()
    if tx_hash and tx_hash in tx_hashes:
        return True
    if addresses:
        from_addr = str(transfer.get("from_addr") or "").lower()
        to_addr = str(transfer.get("to_addr") or "").lower()
        if from_addr in addresses or to_addr in addresses:
            return True
    return False


def _flow_matches(flow: dict[str, Any], symbols: set[str],
                  addresses: set[str], tx_hashes: set[str]) -> bool:
    symbol = str(flow.get("symbol") or "").upper()
    if symbol and symbol in symbols:
        return True
    tx_hash = str(flow.get("tx_hash") or "").lower()
    if tx_hash and tx_hash in tx_hashes:
        return True
    if addresses:
        counterparty = str(flow.get("counterparty") or "").lower()
        if counterparty in addresses:
            return True
    return False


def _evidence_matches(evidence: dict[str, Any], symbols: list[str],
                      addresses: set[str], tx_hashes: set[str],
                      matched_tx_hashes: set[str], matched_addresses: set[str]) -> bool:
    summary = str(evidence.get("summary") or "")
    if any(_symbol_in_text(symbol, summary) for symbol in symbols):
        return True
    ev_tx = str(evidence.get("tx_hash") or "").lower()
    summary_lower = summary.lower()
    if tx_hashes and (ev_tx in tx_hashes or any(tx in summary_lower for tx in tx_hashes)):
        return True
    subject = str(evidence.get("subject") or "").lower()
    if addresses and (subject in addresses or any(addr in summary_lower for addr in addresses)):
        return True
    if ev_tx and ev_tx in matched_tx_hashes:
        return True
    if subject and subject in matched_addresses:
        return True
    if any(addr in summary_lower for addr in matched_addresses):
        return True
    return False


def _token_ledger_section(symbol: str, transfers: list[dict[str, Any]],
                          flows: list[dict[str, Any]]) -> tuple[str, list[str]]:
    matched = [
        t for t in transfers
        if str(t.get("symbol") or "").upper() == symbol.upper()
    ]
    flow_rows = [
        f for f in flows
        if str(f.get("symbol") or "").upper() == symbol.upper()
    ]
    if not matched and not flow_rows:
        return f"[{symbol}]\nnot_found_in_fetched_transfers_or_flows=true", []

    evidence_ids: list[str] = []
    for transfer in sorted(matched, key=lambda t: (
            str(t.get("timestamp") or ""), str(t.get("tx_hash") or ""),
            str(t.get("evidence_id") or ""))):
        eid = str(transfer.get("evidence_id") or "")
        if eid and eid not in evidence_ids:
            evidence_ids.append(eid)

    lines = [f"[{symbol}]"]
    if not matched:
        total_in = sum((_dec(f.get("in")) for f in flow_rows), Decimal(0))
        total_out = sum((_dec(f.get("out")) for f in flow_rows), Decimal(0))
        chains = sorted({str(f.get("chain") or "unknown") for f in flow_rows})
        balances = []
        for flow in flow_rows:
            balance = flow.get("balance_now")
            balances.append(
                f"{flow.get('chain') or 'unknown'}="
                f"{'unknown' if balance is None else _fmt_num(balance) + ' ' + symbol}"
            )
        lines.extend([
            f"chains_appeared={','.join(chains)}",
            "transfers_matched=0 (individual transfer rows were not stored; summary from fact_sheet.flows)",
            f"total_in={_fmt_num(total_in)} {symbol}",
            f"total_out={_fmt_num(total_out)} {symbol}",
            f"net_flow={_fmt_num(total_in - total_out)} {symbol}",
            f"remaining_balance={'; '.join(balances) or 'unknown'}",
            "OUTFLOWS (chronological; running balance before and after): none stored",
            "ALL MATCHED TRANSFERS: none stored",
        ])
        return "\n".join(lines), evidence_ids

    by_chain: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for transfer in matched:
        by_chain[str(transfer.get("chain") or "unknown")].append(transfer)

    total_in = Decimal(0)
    total_out = Decimal(0)
    count_in = 0
    count_out = 0
    all_lines: list[str] = []
    outflow_lines: list[str] = []
    for chain in sorted(by_chain):
        rows = sorted(by_chain[chain], key=lambda t: (
            str(t.get("timestamp") or ""), str(t.get("tx_hash") or ""),
            str(t.get("evidence_id") or "")))
        running = Decimal(0)
        for transfer in rows:
            amount = _dec(
                transfer.get("amount_exact")
                if transfer.get("amount_exact") is not None
                else transfer.get("amount")
            )
            direction = str(transfer.get("direction") or "unknown")
            before = running
            if direction == "in":
                running += amount
                total_in += amount
                count_in += 1
            elif direction == "out":
                running -= amount
                total_out += amount
                count_out += 1
            after = running
            date, time_utc = _date_time(transfer.get("timestamp"))
            counterparty = _counterparty(transfer)
            method = str(transfer.get("method") or "unknown")
            usd = (
                f" usd_spot={_fmt_num(transfer.get('usd_value'))}"
                if transfer.get("usd_value") is not None
                else ""
            )
            line = (
                f"- chain={chain} date={date} time_utc={time_utc} direction={direction} "
                f"amount={_fmt_num(amount)} {symbol} counterparty={counterparty} "
                f"method={method} tx_hash={transfer.get('tx_hash') or 'unknown'} "
                f"evidence_id={transfer.get('evidence_id') or 'unknown'} "
                f"balance_before={_fmt_num(before)} {symbol} "
                f"balance_after={_fmt_num(after)} {symbol}{usd}"
            )
            all_lines.append(line)
            if direction == "out":
                outflow_lines.append(line)

    balances = []
    for flow in flow_rows:
        balance = flow.get("balance_now")
        balances.append(
            f"{flow.get('chain') or 'unknown'}="
            f"{'unknown' if balance is None else _fmt_num(balance) + ' ' + symbol}"
        )
    lines.extend([
        f"chains_appeared={','.join(sorted(by_chain))}",
        f"transfers_matched={len(matched)} (in={count_in}, out={count_out})",
        f"total_in={_fmt_num(total_in)} {symbol}",
        f"total_out={_fmt_num(total_out)} {symbol}",
        f"net_flow={_fmt_num(total_in - total_out)} {symbol}",
        f"remaining_balance={'; '.join(balances) or 'unknown'}",
        "running_balance_basis=cumulative per chain across fetched token transfers, starting at 0 at the first fetched transfer",
        "OUTFLOWS (chronological; running balance before and after):",
    ])
    if outflow_lines:
        lines.extend(outflow_lines[:MAX_LEDGER_ROWS])
        if len(outflow_lines) > MAX_LEDGER_ROWS:
            lines.append(f"- ... {len(outflow_lines) - MAX_LEDGER_ROWS} more outflows omitted")
    else:
        lines.append("- none")
    lines.append("ALL MATCHED TRANSFERS (chronological):")
    lines.extend(all_lines[:MAX_LEDGER_ROWS])
    if len(all_lines) > MAX_LEDGER_ROWS:
        lines.append(f"- ... {len(all_lines) - MAX_LEDGER_ROWS} more transfers omitted")
    return "\n".join(lines), evidence_ids


def _address_tx_ledger_section(addresses: list[str], tx_hashes: list[str],
                               transfers: list[dict[str, Any]]) -> tuple[str, list[str]]:
    address_set = {a.lower() for a in addresses}
    tx_set = {t.lower() for t in tx_hashes}
    matched = [
        t for t in transfers
        if (str(t.get("tx_hash") or "").lower() in tx_set)
        or (address_set and (
            str(t.get("from_addr") or "").lower() in address_set
            or str(t.get("to_addr") or "").lower() in address_set
        ))
    ]
    matched.sort(key=lambda t: (
        str(t.get("timestamp") or ""), str(t.get("tx_hash") or ""),
        str(t.get("evidence_id") or "")))
    lines = ["MATCHED ADDRESS / TRANSACTION TRANSFERS"]
    if addresses:
        lines.append(f"requested_addresses={','.join(addresses)}")
    if tx_hashes:
        lines.append(f"requested_tx_hashes={','.join(tx_hashes)}")
    lines.append(f"matching_transfers={len(matched)}")
    evidence_ids: list[str] = []
    for transfer in matched[:MAX_LEDGER_ROWS]:
        eid = str(transfer.get("evidence_id") or "")
        if eid and eid not in evidence_ids:
            evidence_ids.append(eid)
        date, time_utc = _date_time(transfer.get("timestamp"))
        lines.append(
            f"- chain={transfer.get('chain') or 'unknown'} date={date} time_utc={time_utc} "
            f"direction={transfer.get('direction') or 'unknown'} "
            f"amount={_fmt_num(transfer.get('amount_exact') if transfer.get('amount_exact') is not None else transfer.get('amount'))} "
            f"{transfer.get('symbol') or ''} counterparty={_counterparty(transfer)} "
            f"method={transfer.get('method') or 'unknown'} "
            f"tx_hash={transfer.get('tx_hash') or 'unknown'} "
            f"evidence_id={transfer.get('evidence_id') or 'unknown'}"
        )
    if len(matched) > MAX_LEDGER_ROWS:
        lines.append(f"- ... {len(matched) - MAX_LEDGER_ROWS} more transfers omitted")
    return "\n".join(lines), evidence_ids


def _flow_summary_block(flows: list[dict[str, Any]], symbols: list[str]) -> str:
    lines = ["TOKEN FLOW SUMMARY (fact_sheet.flows; token units unless USD noted)"]
    if not flows:
        lines.append("- no token flows recorded in fact_sheet.flows")
        return "\n".join(lines)
    requested = {symbol.upper() for symbol in symbols}
    ordered = sorted(
        flows,
        key=lambda f: (
            0 if str(f.get("symbol") or "").upper() in requested else 1,
            -float(_dec(f.get("out"))),
            -float(_dec(f.get("in"))),
            str(f.get("symbol") or ""),
        ),
    )
    for flow in ordered[:MAX_FLOW_ROWS]:
        usd = ""
        if flow.get("usd_in") is not None or flow.get("usd_out") is not None:
            usd = f" usd_in={_fmt_num(flow.get('usd_in'))} usd_out={_fmt_num(flow.get('usd_out'))}"
        balance = flow.get("balance_now")
        lines.append(
            f"- chain={flow.get('chain') or 'unknown'} token={flow.get('symbol') or '?'} "
            f"contract={flow.get('contract') or 'native'} "
            f"in={_fmt_num(flow.get('in'))} out={_fmt_num(flow.get('out'))} "
            f"net={_fmt_num(flow.get('net'))} count_in={flow.get('count_in')} "
            f"count_out={flow.get('count_out')} "
            f"balance_now={'unknown' if balance is None else _fmt_num(balance)}{usd}"
        )
    if len(ordered) > MAX_FLOW_ROWS:
        lines.append(f"- ... {len(ordered) - MAX_FLOW_ROWS} lower-ranked flows omitted")
    return "\n".join(lines)


def _specific_refusal(symbols: list[str], addresses: list[str], tx_hashes: list[str],
                      result: dict[str, Any], transfers: list[dict[str, Any]],
                      flows: list[dict[str, Any]]) -> str:
    found_tokens: list[str] = []
    for flow in flows:
        symbol = str(flow.get("symbol") or "").strip()
        if symbol and symbol not in found_tokens:
            found_tokens.append(symbol)
    for transfer in transfers:
        symbol = str(transfer.get("symbol") or "").strip()
        if symbol and symbol not in found_tokens:
            found_tokens.append(symbol)
    token_text = ", ".join(found_tokens[:15]) if found_tokens else "none returned"
    if len(found_tokens) > 15:
        token_text += f" (+{len(found_tokens) - 15} more)"

    coverage = result.get("coverage") or {}
    checked = [
        CHAIN_NAMES.get(str(chain), str(chain))
        for chain in (coverage.get("chains_checked") or [])
    ]
    checked_text = ", ".join(checked) or "none"
    unavailable_rows = coverage.get("chains_unavailable") or []
    unavailable_parts = []
    for row in unavailable_rows:
        chain = CHAIN_NAMES.get(str(row.get("chain")), str(row.get("chain")))
        reason = str(row.get("reason") or "unavailable").replace("_", " ")
        unavailable_parts.append(f"{chain} ({reason})")
    unavailable_text = ", ".join(unavailable_parts) or "none"

    if symbols:
        label = ", ".join(symbols)
        intro = (
            f"No transfers or token summaries matching {label} were found in the fetched data "
            "for this wallet."
        )
        tail = (
            f"If {label} is on one of the unavailable chains, it could not be checked in this run."
        )
    elif addresses:
        label = ", ".join(addresses)
        intro = f"No fetched transfers involve address {label}."
        tail = (
            "If that address is active on one of the unavailable chains, it could not be checked "
            "in this run."
        )
    else:
        label = ", ".join(tx_hashes)
        intro = f"No fetched transfer or evidence row matches transaction {label}."
        tail = (
            "If that transaction is on one of the unavailable chains, it could not be checked "
            "in this run."
        )

    return (
        f"{intro} Tokens found in the fetched data: {token_text}. "
        f"Chains checked: {checked_text}. Chains unavailable: {unavailable_text}. {tail}"
    )


def _build_context(result: dict[str, Any], evidence: list[dict[str, Any]],
                   question: str) -> dict[str, Any]:
    transfers = [t for t in (result.get("transfers") or []) if isinstance(t, dict)]
    facts = result.get("fact_sheet") or {}
    flows = [f for f in (facts.get("flows") or []) if isinstance(f, dict)]
    known = _known_symbols(result, transfers, flows)
    symbols, addresses, tx_hashes = _parse_question(question, known)
    symbol_set = {symbol.upper() for symbol in symbols}
    address_set = {address.lower() for address in addresses}
    tx_set = {tx.lower() for tx in tx_hashes}

    matched_transfers = [
        t for t in transfers
        if _matches_any_transfer(t, symbol_set, address_set, tx_set)
    ]
    matched_flows = [
        f for f in flows
        if _flow_matches(f, symbol_set, address_set, tx_set)
    ]
    matched_tx_hashes = {str(t.get("tx_hash") or "").lower() for t in matched_transfers}
    matched_addresses = {
        str(t.get("from_addr") or "").lower() for t in matched_transfers
    } | {
        str(t.get("to_addr") or "").lower() for t in matched_transfers
    }
    matched_evidence: list[dict[str, Any]] = []
    for row in evidence:
        if _evidence_matches(row, symbols, address_set, tx_set,
                             matched_tx_hashes, matched_addresses):
            matched_evidence.append(row)

    matched_evidence_ids: list[str] = []
    for transfer in sorted(matched_transfers, key=lambda t: (
            str(t.get("timestamp") or ""), str(t.get("tx_hash") or ""))):
        eid = str(transfer.get("evidence_id") or "")
        if eid and eid not in matched_evidence_ids:
            matched_evidence_ids.append(eid)
    for row in matched_evidence:
        eid = str(row.get("evidence_id") or "")
        if eid and eid not in matched_evidence_ids:
            matched_evidence_ids.append(eid)

    matched_any = bool(matched_transfers or matched_flows or matched_evidence)
    refusal = None
    refusal_reason = None
    if (symbols or addresses or tx_hashes) and not matched_any:
        refusal = _specific_refusal(symbols, addresses, tx_hashes, result, transfers, flows)
        if symbols:
            refusal_reason = "token_not_in_fetched_data"
        elif addresses:
            refusal_reason = "address_not_in_fetched_data"
        else:
            refusal_reason = "transaction_not_in_fetched_data"

    ledger_parts = ["MATCHED TOKEN & TRANSFER LEDGER"]
    if symbols:
        for symbol in symbols:
            section, section_ids = _token_ledger_section(symbol, transfers, flows)
            ledger_parts.append(section)
            for eid in section_ids:
                if eid not in matched_evidence_ids:
                    matched_evidence_ids.append(eid)
    if addresses or tx_hashes:
        section, section_ids = _address_tx_ledger_section(addresses, tx_hashes, transfers)
        ledger_parts.append(section)
        for eid in section_ids:
            if eid not in matched_evidence_ids:
                matched_evidence_ids.append(eid)
    if not symbols and not addresses and not tx_hashes:
        ledger_parts.append(
            "No specific token, address, or transaction hash was requested; "
            "use TOKEN FLOW SUMMARY and the evidence rows."
        )
    ledger_block = "\n".join(ledger_parts)
    flow_summary_block = _flow_summary_block(flows, symbols)

    return {
        "symbols": symbols,
        "addresses": addresses,
        "tx_hashes": tx_hashes,
        "matched_transfers": matched_transfers,
        "matched_flows": matched_flows,
        "matched_evidence_ids": matched_evidence_ids,
        "ledger_block": ledger_block,
        "flow_summary_block": flow_summary_block,
        "refusal": refusal,
        "refusal_reason": refusal_reason,
    }


def _prioritized_evidence_digest(result: dict[str, Any], evidence: list[dict[str, Any]],
                                 context: dict[str, Any], limit: int = MAX_EVIDENCE_ROWS) -> str:
    by_id = {
        str(row.get("evidence_id")): row
        for row in evidence
        if row.get("evidence_id")
    }
    ordered_ids: list[str] = []

    def add(eid: Any) -> None:
        text = str(eid or "")
        if text and text not in ordered_ids:
            ordered_ids.append(text)

    for eid in context.get("matched_evidence_ids") or []:
        add(eid)
    for flow in result.get("flows") or []:
        if isinstance(flow, dict):
            add(flow.get("evidence_id"))
    facts = result.get("fact_sheet") or {}
    largest = facts.get("largest_outflow") or {}
    add(largest.get("evidence_id"))
    for inflow in facts.get("top_inflows") or []:
        if isinstance(inflow, dict):
            add(inflow.get("evidence_id"))
    for claim in result.get("claims") or []:
        if isinstance(claim, dict):
            for eid in claim.get("evidence_ids") or []:
                add(eid)
    for row in evidence:
        add(row.get("evidence_id"))

    selected: list[str] = []
    for eid in ordered_ids:
        row = by_id.get(eid)
        if row is None:
            continue
        selected.append(
            f"{eid} | {row.get('kind')} | {row.get('summary')}"
        )
        if len(selected) >= limit:
            break
    return "\n".join(selected)


def _normalise_claims(raw: Any, valid_ids: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    for index, item in enumerate(raw[:6]):
        if not isinstance(item, dict):
            continue
        text = validate.strip_emoji(str(item.get("text") or ""))
        if not text:
            continue
        ctype = str(item.get("claim_type") or "fact").lower()
        if ctype not in {"fact", "inference", "assessment"}:
            ctype = "fact"
        confidence = str(item.get("confidence") or "probable").lower()
        if confidence not in {"confirmed", "probable", "unverified", "unable_to_assess"}:
            confidence = "probable"
        out.append({
            "claim_id": f"q{index + 1}",
            "text": text[:700],
            "claim_type": ctype,
            "evidence_ids": [str(e) for e in (item.get("evidence_ids") or []) if str(e) in valid_ids],
            "derived_from": [],
            "confidence": confidence,
            "rubric_refs": [],
        })
    return out


def _ctx(result: dict[str, Any], evidence: list[dict[str, Any]]) -> SimpleNamespace:
    return SimpleNamespace(
        facts=result.get("fact_sheet") or {},
        evidence={e.get("evidence_id"): e for e in evidence},
        coverage=result.get("coverage") or {},
    )


def _allowed(ctx: SimpleNamespace, evidence: list[dict[str, Any]],
             extra_blocks: list[str]) -> set[Any]:
    allowed = validate.numbers_from(ctx.facts)
    for row in evidence:
        allowed |= validate.numbers_from_text(str(row.get("summary") or ""))
    for block in extra_blocks:
        allowed |= validate.numbers_from_text(block)
    return allowed


def _append_followup(result: dict[str, Any], question: str, answer: str,
                     refused: bool, routing_turn: int | None,
                     dropped: list[str]) -> None:
    result.setdefault("followups", []).append({
        "question": question,
        "answer": answer,
        "refused": refused,
        "at": utcnow(),
        "routing_turn": routing_turn,
        "dropped_claims": dropped,
    })


async def rehydrate(store: Store, inv_id: str, snapshot: Any) -> None:
    """Restore an investigation and its evidence from a frontend result snapshot.

    Used when a Render restart wiped the ephemeral SQLite database while a
    browser still holds the report in memory.
    """
    if not isinstance(snapshot, dict):
        raise ValueError("result_snapshot must be an object")
    subject = snapshot.get("subject")
    if not isinstance(subject, dict) or not subject.get("address"):
        raise ValueError("result_snapshot is missing subject.address")
    result = dict(snapshot)
    result["investigation_id"] = inv_id
    created_at = str(result.get("created_at") or utcnow())
    status = str(result.get("status") or "done")
    address = str(subject["address"])
    chain = str(subject.get("chain") or "unknown")

    await store.create_investigation(inv_id, address, chain, created_at)

    evidence_index = result.get("evidence_index") or {}
    if isinstance(evidence_index, dict):
        for key, entry in evidence_index.items():
            if not isinstance(entry, dict):
                continue
            payload = dict(entry)
            evidence_id = str(payload.get("evidence_id") or key or "")
            if not evidence_id:
                continue
            payload["evidence_id"] = evidence_id
            payload.setdefault("kind", "unknown")
            payload.setdefault("chain", chain)
            payload.setdefault("subject", address)
            payload.setdefault("tx_hash", None)
            payload.setdefault("block", None)
            payload.setdefault("observed_at", created_at)
            payload.setdefault("source_name", "result_snapshot")
            payload.setdefault("source_url", "")
            payload.setdefault("query", {})
            payload.setdefault("payload_sha256", "")
            payload.setdefault("summary", "")
            await store.save_evidence(inv_id, evidence_id, payload)

    for claim in result.get("claims") or []:
        if isinstance(claim, dict) and claim.get("claim_id"):
            await store.save_claim(inv_id, str(claim["claim_id"]), claim)
    for entry in result.get("routing_log") or []:
        if not isinstance(entry, dict):
            continue
        try:
            turn = int(entry.get("turn") or 0)
        except (TypeError, ValueError):
            turn = 0
        await store.save_routing(inv_id, turn, entry)

    await store.save_result(inv_id, result, status, utcnow())


async def answer(store: Store, inv_id: str, question: str, nexus: Any) -> dict[str, Any]:
    row = await store.get_investigation(inv_id)
    if row is None or row.get("result") is None:
        raise KeyError("unknown investigation")
    result: dict[str, Any] = row["result"]
    evidence = await store.list_evidence(inv_id)
    ctx = _ctx(result, evidence)
    valid_ids = set(ctx.evidence)

    if not nexus.enabled:
        return {
            "investigation_id": inv_id,
            "answer": "Follow-up questions need live inference; this run has no model configured.",
            "claims": [], "evidence_ids": [], "refused": True,
            "refusal_reason": "inference_unavailable", "routing": None,
        }

    context = _build_context(result, evidence, question)
    if context["refusal"]:
        refusal = str(context["refusal"])
        _append_followup(result, question, refusal, True, None, [])
        await store.save_result(inv_id, result, row.get("status") or "done", utcnow())
        return {
            "investigation_id": inv_id,
            "answer": refusal,
            "claims": [],
            "evidence_ids": [],
            "refused": True,
            "refusal_reason": context["refusal_reason"],
            "routing": None,
        }

    extra_blocks = [context["ledger_block"], context["flow_summary_block"]]
    allowed = _allowed(ctx, evidence, extra_blocks)
    claims_text = "\n".join(f"- {claim.get('text')}" for claim in result.get("claims", [])[:14])
    evidence_digest = _prioritized_evidence_digest(result, evidence, context)
    body = (
        f"QUESTION\n{question}\n\n"
        f"SUBJECT\n{result.get('subject')}\n\n"
        f"VERDICT\n{result.get('verdict')}\n\n"
        f"COVERAGE\n{result.get('coverage')}\n\n"
        f"{context['ledger_block']}\n\n"
        f"{context['flow_summary_block']}\n\n"
        f"EXISTING CLAIMS\n{claims_text}\n\n"
        f"EVIDENCE (id | kind | summary; matched rows first)\n{evidence_digest}\n\n"
        f"VALID EVIDENCE IDS\n{', '.join(sorted(valid_ids))}\n\n"
        "ANSWER GUIDANCE: When the question asks about a token, address, or transaction in the "
        "deterministic blocks above, use those values verbatim and cite the matching evidence_id. "
        "Do not claim a chain was checked if it appears under COVERAGE unavailable. "
        "If the requested item is absent from the ledger and flow summary, say so specifically."
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"{FOLLOWUP_INSTRUCTION}\n\n{body}"},
    ]

    entries: list[Any] = []

    async def hook(entry: Any) -> None:
        entries.append(entry)

    try:
        payload, entry = await nexus.complete_json(
            task="followup", messages=messages, max_tokens=1400,
            prompt_fingerprint=PROMPT_FINGERPRINT, on_entry=hook, stream=True,
        )
    except NexusError as exc:
        return {
            "investigation_id": inv_id,
            "answer": "The follow-up model call failed; no answer was produced.",
            "claims": [], "evidence_ids": [], "refused": True,
            "refusal_reason": f"model_error: {str(exc)[:120]}", "routing": None,
        }

    text = validate.strip_emoji(str(payload.get("answer") or ""))
    raw_claims = _normalise_claims(payload.get("claims"), valid_ids)
    kept: list[dict[str, Any]] = []
    dropped: list[str] = []
    for claim in raw_claims:
        reason = validate.check_claim(claim, ctx, allowed)
        if reason is None:
            kept.append(claim)
        else:
            dropped.append(reason)

    text_reason = validate.check_text(ctx, text, allowed) if text else "empty_answer"
    refused = bool(payload.get("refused")) or text_reason is not None
    refusal_reason: str | None = None
    if refused:
        refusal_reason = text_reason or ("model_refused" if payload.get("refused") else "validation")
        text = REFUSAL
        kept = []
    evidence_ids = sorted({eid for claim in kept for eid in claim["evidence_ids"]})

    entry.turn = len(result.get("routing_log") or []) + 1
    routing = entry.to_dict()
    result.setdefault("routing_log", []).append(routing)
    _append_followup(result, question, text, refused, entry.turn, dropped)
    await store.save_routing(inv_id, entry.turn, routing)
    await store.save_result(inv_id, result, row.get("status") or "done", utcnow())

    return {
        "investigation_id": inv_id,
        "answer": text,
        "claims": kept,
        "evidence_ids": evidence_ids,
        "refused": refused,
        "refusal_reason": refusal_reason,
        "routing": routing,
    }
