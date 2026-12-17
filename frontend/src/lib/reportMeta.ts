import type { InvestigationResult, TransferRow } from "../api/types";
import { explorerTx } from "./format";

export type EvidenceTxMeta = {
  tx_hash?: string;
  chain?: string;
  timestamp?: string | null;
  explorer_url?: string;
};

export type CounterpartyLabel = {
  label: string;
  cls?: string;
  source?: string;
};

export function buildEvidenceTxMeta(result: InvestigationResult): Record<string, EvidenceTxMeta> {
  const meta: Record<string, EvidenceTxMeta> = {};

  const put = (evidenceId: string | undefined, value: EvidenceTxMeta) => {
    if (!evidenceId) return;
    const existing = meta[evidenceId] ?? {};
    meta[evidenceId] = {
      ...existing,
      ...value,
      timestamp: value.timestamp ?? existing.timestamp,
      explorer_url: value.explorer_url ?? existing.explorer_url,
    };
  };

  for (const transfer of result.transfers ?? []) {
    put(transfer.evidence_id, {
      tx_hash: transfer.tx_hash,
      chain: transfer.chain,
      timestamp: transfer.timestamp,
      explorer_url: transfer.explorer_url || explorerTx(transfer.chain, transfer.tx_hash),
    });
  }

  for (const flow of result.flows ?? []) {
    put(flow.evidence_id, {
      tx_hash: flow.tx_hash,
      chain: flow.chain,
      timestamp: flow.at,
      explorer_url: explorerTx(flow.chain, flow.tx_hash),
    });
  }

  if (result.tx) {
    put(result.tx.evidence_id, {
      tx_hash: result.tx.hash,
      chain: result.tx.chain,
      timestamp: result.tx.timestamp,
      explorer_url: result.tx.explorer_url || explorerTx(result.tx.chain, result.tx.hash),
    });
  }

  for (const [id, entry] of Object.entries(result.evidence_index ?? {})) {
    if (!entry.tx_hash) continue;
    put(id, {
      tx_hash: entry.tx_hash,
      chain: entry.chain,
      explorer_url: explorerTx(entry.chain, entry.tx_hash),
    });
  }

  return meta;
}

export function buildLabelMap(result: InvestigationResult): Record<string, CounterpartyLabel> {
  const labels: Record<string, CounterpartyLabel> = {};
  const add = (address: string | undefined, chain: string | undefined, value: CounterpartyLabel) => {
    if (!address || !value.label) return;
    const addr = address.toLowerCase();
    if (chain) labels[`${chain.toLowerCase()}:${addr}`] = value;
    labels[addr] = value;
  };

  for (const node of result.graph?.nodes ?? []) {
    if (node.label && node.label !== "counterparty" && node.label !== "subject") {
      add(node.address, node.chain, { label: node.label, cls: node.label_class, source: node.label_source });
    }
  }
  for (const label of result.fact_sheet?.labels ?? []) {
    if (label.address && label.label) {
      add(label.address, label.chain, {
        label: label.label,
        cls: label.class,
        source: label.source,
      });
    }
  }
  return labels;
}

export function counterpartyAddress(transfer: Pick<TransferRow, "direction" | "from_addr" | "to_addr">): string {
  if (transfer.direction === "out") return transfer.to_addr || transfer.from_addr;
  if (transfer.direction === "in") return transfer.from_addr || transfer.to_addr;
  return transfer.to_addr || transfer.from_addr;
}

export function summaryBullets(summary: string): string[] {
  const trimmed = summary.trim();
  if (!trimmed) return [];
  let parts = trimmed
    .split(/(?<=[.!?])\s+(?=[A-Z0-9$])/)
    .map((part) => part.trim())
    .filter(Boolean);
  if (parts.length > 4) {
    parts = [...parts.slice(0, 3), parts.slice(3).join(" ")];
  }
  if (parts.length < 3) {
    const clauses = trimmed
      .split(/;\s+/)
      .map((part) => part.trim())
      .filter(Boolean);
    if (clauses.length >= 3) parts = clauses.slice(0, 4);
  }
  return parts;
}
