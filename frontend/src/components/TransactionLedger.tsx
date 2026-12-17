import { ArrowLeftRight, ArrowUpRight, Download, ExternalLink, FileText, Search, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { Flow, TransferRow } from "../api/types";
import { downloadTransfersCsv } from "../lib/csv";
import {
  chainDisplay,
  explorerName,
  explorerTx,
  fmtAmount,
  fmtDateTimeParts,
  fmtUsd,
  shortAddr,
} from "../lib/format";
import { counterpartyAddress, type CounterpartyLabel } from "../lib/reportMeta";
import CopyButton from "./CopyButton";
import type { SelectedFlow } from "./TokenSummaryTable";

type Props = {
  transfers?: TransferRow[];
  fallbackFlows: Flow[];
  subjectAddress: string;
  selectedFlow: SelectedFlow | null;
  onClearFlow: () => void;
  onEvidence: (evidenceId: string) => void;
  onInvestigate: (address: string) => void;
  labels: Record<string, CounterpartyLabel>;
  onFilteredRowsChange?: (rows: TransferRow[]) => void;
};

type SortMode = "newest" | "oldest" | "largest";
type DirectionFilter = "all" | "in" | "out";

const SORT_OPTIONS: { id: SortMode; label: string }[] = [
  { id: "newest", label: "Newest first" },
  { id: "oldest", label: "Oldest first" },
  { id: "largest", label: "Largest amount" },
];

const DIRECTION_OPTIONS: { id: DirectionFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "in", label: "In" },
  { id: "out", label: "Out" },
];

function timestampMs(value: string | null | undefined): number {
  if (!value) return 0;
  const parsed = new Date(value).getTime();
  return Number.isNaN(parsed) ? 0 : parsed;
}

function methodLabel(method: string | null): string | null {
  if (!method) return null;
  const cleaned = method.replace(/[_-]+/g, " ").trim();
  if (!cleaned) return null;
  return cleaned.length > 30 ? `${cleaned.slice(0, 29)}…` : cleaned;
}

export default function TransactionLedger({
  transfers,
  fallbackFlows,
  subjectAddress,
  selectedFlow,
  onClearFlow,
  onEvidence,
  onInvestigate,
  labels,
  onFilteredRowsChange,
}: Props) {
  const [query, setQuery] = useState("");
  const [visibleCount, setVisibleCount] = useState(25);
  const [sortMode, setSortMode] = useState<SortMode>("newest");
  const [directionFilter, setDirectionFilter] = useState<DirectionFilter>("all");
  const [chainFilter, setChainFilter] = useState("all");

  const usingFallback = !(transfers && transfers.length > 0) && fallbackFlows.length > 0;

  const rows = useMemo<TransferRow[]>(() => {
    if (transfers && transfers.length > 0) return transfers;
    return fallbackFlows.map((flow) => ({
      chain: flow.chain || "unknown",
      tx_hash: flow.tx_hash,
      timestamp: flow.at,
      direction: flow.direction,
      symbol: flow.symbol,
      contract: null,
      amount: flow.amount,
      usd_value: flow.usd_value,
      from_addr: flow.direction === "out" ? subjectAddress : flow.counterparty,
      to_addr: flow.direction === "out" ? flow.counterparty : subjectAddress,
      method: null,
      explorer_url: explorerTx(flow.chain || "ethereum", flow.tx_hash),
      evidence_id: flow.evidence_id,
    }));
  }, [transfers, fallbackFlows, subjectAddress]);

  const sortedRows = useMemo(() => {
    const copy = [...rows];
    if (sortMode === "largest") {
      copy.sort((a, b) => b.amount - a.amount || timestampMs(b.timestamp) - timestampMs(a.timestamp));
    } else if (sortMode === "oldest") {
      copy.sort((a, b) => timestampMs(a.timestamp) - timestampMs(b.timestamp));
    } else {
      copy.sort((a, b) => timestampMs(b.timestamp) - timestampMs(a.timestamp));
    }
    return copy;
  }, [rows, sortMode]);

  const normalizedQuery = query.trim().toLowerCase();
  const chains = useMemo(
    () => Array.from(new Set(rows.map((row) => row.chain).filter(Boolean))).sort(),
    [rows],
  );

  const filtered = useMemo(() => {
    return sortedRows.filter((row) => {
      if (directionFilter !== "all" && row.direction !== directionFilter) {
        return false;
      }
      if (chainFilter !== "all" && row.chain.toLowerCase() !== chainFilter.toLowerCase()) {
        return false;
      }
      if (
        selectedFlow &&
        (row.chain.toLowerCase() !== selectedFlow.chain.toLowerCase() ||
          row.symbol.toUpperCase() !== selectedFlow.symbol.toUpperCase())
      ) {
        return false;
      }
      if (!normalizedQuery) return true;
      const cp = counterpartyAddress(row);
      const label =
        labels[`${row.chain.toLowerCase()}:${cp.toLowerCase()}`]?.label ??
        labels[cp.toLowerCase()]?.label ??
        "";
      const haystack = [
        row.symbol,
        row.chain,
        row.from_addr,
        row.to_addr,
        row.tx_hash,
        row.method ?? "",
        cp,
        label,
        row.evidence_id,
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(normalizedQuery);
    });
  }, [sortedRows, directionFilter, chainFilter, selectedFlow, normalizedQuery, labels]);

  useEffect(() => {
    setVisibleCount(25);
  }, [normalizedQuery, selectedFlow?.chain, selectedFlow?.symbol, sortMode, directionFilter, chainFilter]);

  useEffect(() => {
    onFilteredRowsChange?.(filtered);
  }, [filtered, onFilteredRowsChange]);

  const visibleRows = filtered.slice(0, visibleCount);
  const remaining = filtered.length - visibleRows.length;

  return (
    <section
      id="transaction-ledger"
      className="scroll-mt-24 rounded-xl border border-az-hairline bg-white"
      aria-label="Transaction and transfer ledger"
    >
      <div className="border-b border-az-hairline px-4 py-4 sm:px-5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h3 className="inline-flex items-center gap-2 text-base font-semibold text-az-ink">
              <ArrowLeftRight size={17} strokeWidth={1.5} className="text-az-indigo" />
              Transaction &amp; Transfer Ledger
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-az-muted">
              {usingFallback
                ? "Showing the largest flows recorded in this replay bundle. Full normalized transfer rows are stored for new live investigations."
                : "Fetched transfers with UTC timestamps, counterparties, explorer links, and proof buttons."}
            </p>
          </div>
          <span className="rounded-full border border-az-hairline bg-az-subtle px-2.5 py-1 font-mono text-[11px] text-az-body tabular-nums">
            {filtered.length} of {rows.length} transfer{rows.length === 1 ? "" : "s"}
          </span>
        </div>

        <div className="mt-3 flex flex-col gap-2 lg:flex-row lg:items-center">
          <div className="relative min-w-0 flex-1">
            <Search
              size={15}
              strokeWidth={1.5}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-az-muted"
            />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Filter by token, address, or tx (e.g. ADI, USDT)..."
              aria-label="Filter transactions by token, address, or transaction hash"
              className="h-10 w-full rounded-xl border border-az-hairline-strong bg-white pl-9 pr-9 text-sm text-az-ink placeholder:text-az-muted focus:border-az-indigo focus:outline-none focus:ring-2 focus:ring-az-indigo/20"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery("")}
                aria-label="Clear ledger search"
                className="absolute right-2.5 top-1/2 grid h-7 w-7 -translate-y-1/2 place-items-center rounded-lg text-az-muted hover:bg-az-subtle hover:text-az-ink"
              >
                <X size={14} strokeWidth={1.5} />
              </button>
            )}
          </div>

          <div
            className="inline-flex shrink-0 rounded-xl border border-az-hairline bg-az-subtle p-1"
            role="group"
            aria-label="Sort transactions"
          >
            {SORT_OPTIONS.map((option) => {
              const active = sortMode === option.id;
              return (
                <button
                  key={option.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setSortMode(option.id)}
                  className={[
                    "rounded-lg px-2.5 py-1.5 text-[11px] font-medium transition-colors",
                    active
                      ? "border border-az-hairline bg-white text-az-indigo-tint shadow-sm"
                      : "border border-transparent text-az-muted hover:text-az-ink",
                  ].join(" ")}
                >
                  {option.label}
                </button>
              );
            })}
          </div>

          {selectedFlow && (
            <button
              type="button"
              onClick={onClearFlow}
              className="inline-flex h-10 shrink-0 items-center gap-1.5 rounded-xl border border-az-indigo/20 bg-az-indigo-soft px-3 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40"
            >
              Token filter: {selectedFlow.symbol} on {selectedFlow.chain}
              <X size={13} strokeWidth={1.5} />
            </button>
          )}
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-2">
          <div
            className="inline-flex rounded-xl border border-az-hairline bg-az-subtle p-1"
            role="group"
            aria-label="Filter transactions by direction"
          >
            {DIRECTION_OPTIONS.map((option) => {
              const active = directionFilter === option.id;
              return (
                <button
                  key={option.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setDirectionFilter(option.id)}
                  className={[
                    "rounded-lg px-2.5 py-1.5 text-[11px] font-medium transition-colors",
                    active
                      ? "border border-az-hairline bg-white text-az-indigo-tint shadow-sm"
                      : "border border-transparent text-az-muted hover:text-az-ink",
                  ].join(" ")}
                >
                  {option.label}
                </button>
              );
            })}
          </div>

          {chains.length > 1 && (
            <select
              value={chainFilter}
              onChange={(event) => setChainFilter(event.target.value)}
              aria-label="Filter transactions by chain"
              className="h-9 rounded-xl border border-az-hairline-strong bg-white px-3 text-xs font-medium text-az-body focus:border-az-indigo focus:outline-none focus:ring-2 focus:ring-az-indigo/20"
            >
              <option value="all">All chains</option>
              {chains.map((chain) => (
                <option key={chain} value={chain}>
                  {chainDisplay(chain)}
                </option>
              ))}
            </select>
          )}

          <button
            type="button"
            onClick={() => downloadTransfersCsv(filtered, subjectAddress)}
            disabled={filtered.length === 0}
            className="ml-auto inline-flex h-9 items-center gap-1.5 rounded-xl border border-az-indigo/15 bg-az-indigo-soft px-3 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40 disabled:opacity-40"
          >
            <Download size={14} strokeWidth={1.5} />
            Export CSV
          </button>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="px-5 py-8 text-center text-sm text-az-muted">
          {rows.length === 0
            ? "No normalized transfer rows were stored for this investigation."
            : "No transfers match this filter."}
        </div>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] border-collapse text-left text-xs">
              <thead className="bg-az-subtle text-[11px] text-az-muted">
                <tr>
                  <th className="whitespace-nowrap border-b border-az-hairline px-4 py-3 font-semibold">
                    Date &amp; Time (UTC)
                  </th>
                  <th className="whitespace-nowrap border-b border-az-hairline px-4 py-3 font-semibold">
                    Action
                  </th>
                  <th className="whitespace-nowrap border-b border-az-hairline px-4 py-3 font-semibold">
                    Amount &amp; Token
                  </th>
                  <th className="whitespace-nowrap border-b border-az-hairline px-4 py-3 font-semibold">
                    Counterparty
                  </th>
                  <th className="whitespace-nowrap border-b border-az-hairline px-4 py-3 font-semibold">
                    Verify
                  </th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.map((row, index) => {
                  const when = fmtDateTimeParts(row.timestamp);
                  const cp = counterpartyAddress(row);
                  const labelEntry =
                    labels[`${row.chain.toLowerCase()}:${cp.toLowerCase()}`] ??
                    labels[cp.toLowerCase()];
                  const isIn = row.direction === "in";
                  const isOut = row.direction === "out";
                  const actionLabel = isIn ? "IN" : isOut ? "OUT" : "SELF";
                  const actionTone = isIn
                    ? "border-az-safe-border bg-az-safe-soft text-az-safe"
                    : isOut
                      ? "border-az-coral-border bg-az-coral-soft text-az-coral"
                      : "border-az-hairline bg-white text-az-muted";
                  const method = methodLabel(row.method);
                  const explorerUrl = row.explorer_url || explorerTx(row.chain, row.tx_hash);

                  return (
                    <tr
                      key={`${row.chain}-${row.tx_hash}-${row.evidence_id}-${index}`}
                      className="border-b border-az-hairline/70 bg-white align-top transition-colors last:border-b-0 hover:bg-az-subtle"
                    >
                      <td className="whitespace-nowrap px-4 py-3">
                        <div className="font-mono text-xs text-az-ink tabular-nums">{when.date}</div>
                        <div className="mt-0.5 font-mono text-[11px] text-az-muted tabular-nums">
                          {when.time}
                        </div>
                      </td>

                      <td className="whitespace-nowrap px-4 py-3">
                        <span
                          className={`inline-flex rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold ${actionTone}`}
                        >
                          {actionLabel}
                        </span>
                        {method && (
                          <div
                            className="mt-1 max-w-[140px] truncate text-[11px] text-az-muted"
                            title={row.method ?? undefined}
                          >
                            {method}
                          </div>
                        )}
                      </td>

                      <td className="whitespace-nowrap px-4 py-3">
                        <div className="flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5 font-mono text-xs tabular-nums">
                          <span className="font-semibold text-az-ink">
                            {fmtAmount(row.amount)}{" "}
                            <span className="font-medium text-az-body">{row.symbol}</span>
                          </span>
                          {row.usd_value !== null && (
                            <span
                              className="text-[11px] text-az-muted"
                              title="Current spot USD value"
                            >
                              · {fmtUsd(row.usd_value)}
                            </span>
                          )}
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className="font-mono text-xs text-az-ink"
                            title={cp}
                          >
                            {shortAddr(cp, 8, 6)}
                          </span>
                          <CopyButton value={cp} label="Copy" iconOnly />
                          <button
                            type="button"
                            onClick={() => onInvestigate(cp)}
                            title={`Investigate ${cp}`}
                            aria-label={`Investigate ${cp}`}
                            className="grid h-8 w-8 place-items-center rounded-lg border border-az-indigo/15 bg-az-indigo-soft text-az-indigo-tint transition-colors hover:border-az-indigo/40"
                          >
                            <ArrowUpRight size={14} strokeWidth={1.5} />
                          </button>
                        </div>
                        {labelEntry && (
                          <div className="mt-1 text-[11px] text-az-muted">{labelEntry.label}</div>
                        )}
                      </td>

                      <td className="whitespace-nowrap px-4 py-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <a
                            href={explorerUrl}
                            target="_blank"
                            rel="noreferrer"
                            title={row.tx_hash}
                            className="inline-flex items-center gap-1 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/30 hover:bg-az-indigo-soft"
                          >
                            {explorerName(row.chain)}
                            <ExternalLink size={13} strokeWidth={1.5} />
                          </a>
                          <button
                            type="button"
                            disabled={!row.evidence_id}
                            onClick={() => onEvidence(row.evidence_id)}
                            className="inline-flex items-center gap-1 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-semibold text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink disabled:opacity-40"
                          >
                            <FileText size={13} strokeWidth={1.5} />
                            Proof
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-az-hairline px-4 py-3 text-xs text-az-muted sm:px-5">
            <span className="font-mono tabular-nums">
              Showing {visibleRows.length} of {filtered.length}
            </span>
            {remaining > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setVisibleCount((count) => count + 25)}
                  className="rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-semibold text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink"
                >
                  Show 25 more
                </button>
                <button
                  type="button"
                  onClick={() => setVisibleCount(filtered.length)}
                  className="rounded-lg border border-az-indigo/15 bg-az-indigo-soft px-2.5 py-1.5 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40"
                >
                  Show all
                </button>
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}
