import { ArrowLeftRight, ArrowRight, ArrowUpRight, ExternalLink } from "lucide-react";
import type { Pivot, TxInfo } from "../api/types";
import { explorerTx, fmtAmount, fmtTime, shortAddr } from "../lib/format";
import CopyButton from "./CopyButton";

type Props = {
  tx: TxInfo;
  pivots: Pivot[];
  onInvestigate: (address: string) => void;
};

const roleLabel: Record<Pivot["role"], string> = {
  sender: "Investigate sender",
  recipient: "Investigate recipient",
};

export default function TxCard({ tx, pivots, onInvestigate }: Props) {
  const explorerUrl = tx.explorer_url || explorerTx(tx.chain, tx.hash);

  return (
    <section className="rounded-xl border border-az-hairline bg-az-subtle p-4 sm:p-5" aria-label="Transaction details">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="inline-flex items-center gap-2 text-sm font-semibold text-az-ink">
          <ArrowLeftRight size={16} strokeWidth={1.5} className="text-az-indigo" />
          Transaction
        </h3>
        <div className="flex items-center gap-2">
          <span className="rounded-md border border-az-hairline bg-white px-2 py-0.5 font-mono text-[11px] uppercase tracking-wide text-az-body">
            {tx.chain}
          </span>
          <a
            href={explorerUrl}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/30 hover:bg-az-indigo-soft"
          >
            Explorer
            <ExternalLink size={13} strokeWidth={1.5} />
          </a>
        </div>
      </header>

      <div className="mt-4 rounded-xl border border-az-hairline bg-white px-3.5 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-az-muted">Hash</span>
          <a
            href={explorerUrl}
            target="_blank"
            rel="noreferrer"
            className="min-w-0 flex-1 break-all font-mono text-xs text-az-indigo-tint hover:underline"
          >
            {tx.hash}
          </a>
          <CopyButton value={tx.hash} label="Copy" />
        </div>
      </div>

      <div className="mt-3 grid items-stretch gap-2 md:grid-cols-[1fr_auto_1fr]">
        <div className="min-w-0 rounded-xl border border-az-hairline bg-white p-3.5">
          <p className="text-xs font-medium text-az-muted">From</p>
          <p className="mt-1 break-all font-mono text-xs text-az-ink">{tx.from ?? "Unknown"}</p>
          {tx.from && (
            <div className="mt-2">
              <CopyButton value={tx.from} label="Copy" iconOnly />
            </div>
          )}
        </div>

        <div className="hidden items-center justify-center md:flex">
          <span className="grid h-9 w-9 place-items-center rounded-full border border-az-hairline bg-az-subtle text-az-indigo">
            <ArrowRight size={16} strokeWidth={1.5} />
          </span>
        </div>

        <div className="min-w-0 rounded-xl border border-az-hairline bg-white p-3.5">
          <p className="text-xs font-medium text-az-muted">To</p>
          <p className="mt-1 break-all font-mono text-xs text-az-ink">{tx.to ?? "Unknown"}</p>
          {tx.to && (
            <div className="mt-2">
              <CopyButton value={tx.to} label="Copy" iconOnly />
            </div>
          )}
        </div>
      </div>

      <dl className="mt-3 grid gap-3 rounded-xl border border-az-hairline bg-white p-3.5 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <dt className="text-xs font-medium text-az-muted">Block</dt>
          <dd className="mt-0.5 font-mono text-xs text-az-ink tabular-nums">{tx.block ?? "Unknown"}</dd>
        </div>
        <div>
          <dt className="text-xs font-medium text-az-muted">Time</dt>
          <dd className="mt-0.5 font-mono text-xs text-az-ink tabular-nums">
            {tx.timestamp ? fmtTime(tx.timestamp) : "Unknown"}
          </dd>
        </div>
        <div>
          <dt className="text-xs font-medium text-az-muted">Value</dt>
          <dd className="mt-0.5 font-mono text-xs text-az-ink tabular-nums">
            {tx.value !== null && tx.value !== undefined
              ? `${fmtAmount(tx.value)} ${tx.symbol ?? ""}`
              : "No native value"}
          </dd>
        </div>
        <div>
          <dt className="text-xs font-medium text-az-muted">Method</dt>
          <dd className="mt-0.5 break-all font-mono text-xs text-az-ink">{tx.method ?? "Unknown"}</dd>
        </div>
      </dl>

      {pivots.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          {pivots.map((pivot) => (
            <button
              key={`${pivot.role}-${pivot.address}`}
              type="button"
              onClick={() => onInvestigate(pivot.address)}
              title={pivot.address}
              className="inline-flex items-center gap-1.5 rounded-xl border border-az-indigo/15 bg-az-indigo-soft px-3 py-2 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40"
            >
              {roleLabel[pivot.role]}
              <span className="font-mono font-medium opacity-80">({shortAddr(pivot.address, 6, 4)})</span>
              <ArrowUpRight size={14} strokeWidth={1.5} />
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
