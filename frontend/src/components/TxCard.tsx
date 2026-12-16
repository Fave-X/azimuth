import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  ExternalLink,
} from "lucide-react";
import type { Pivot, TxInfo } from "../api/types";
import {
  chainDisplay,
  explorerName,
  explorerTx,
  fmtAmount,
  fmtDateTimeParts,
} from "../lib/format";
import CopyButton from "./CopyButton";

type Props = {
  tx: TxInfo;
  pivots: Pivot[];
  onInvestigate: (address: string) => void;
};

export default function TxCard({ tx, pivots, onInvestigate }: Props) {
  const explorerUrl = tx.explorer_url || explorerTx(tx.chain, tx.hash);
  const when = fmtDateTimeParts(tx.timestamp);
  const sender = tx.from ?? pivots.find((pivot) => pivot.role === "sender")?.address ?? null;
  const recipient = tx.to ?? pivots.find((pivot) => pivot.role === "recipient")?.address ?? null;
  const status =
    tx.success === true
      ? { label: "Success", tone: "border-az-safe-border bg-az-safe-soft text-az-safe", icon: CheckCircle2 }
      : tx.success === false
        ? { label: "Failed", tone: "border-az-coral-border bg-az-coral-soft text-az-coral", icon: AlertTriangle }
        : { label: "Unknown", tone: "border-az-hairline bg-white text-az-muted", icon: AlertTriangle };
  const StatusIcon = status.icon;

  return (
    <section className="rounded-xl border border-az-hairline bg-az-subtle p-4 sm:p-5" aria-label="Transaction details">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="inline-flex items-center gap-2 text-sm font-semibold text-az-ink">
          <ArrowLeftRight size={16} strokeWidth={1.5} className="text-az-indigo" />
          Transaction
        </h3>
        <span className="rounded-md border border-az-hairline bg-white px-2 py-0.5 font-mono text-[11px] font-medium uppercase tracking-wide text-az-body">
          {chainDisplay(tx.chain)}
        </span>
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

      <dl className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-az-hairline bg-white p-3.5">
          <dt className="text-xs font-medium text-az-muted">Date</dt>
          <dd className="mt-1 font-mono text-xs font-medium text-az-ink tabular-nums">{when.date}</dd>
        </div>
        <div className="rounded-xl border border-az-hairline bg-white p-3.5">
          <dt className="text-xs font-medium text-az-muted">Time (UTC)</dt>
          <dd className="mt-1 font-mono text-xs font-medium text-az-ink tabular-nums">{when.time}</dd>
        </div>
        <div className="rounded-xl border border-az-hairline bg-white p-3.5">
          <dt className="text-xs font-medium text-az-muted">Network</dt>
          <dd className="mt-1 text-xs font-medium text-az-ink">{chainDisplay(tx.chain)}</dd>
        </div>
        <div className="rounded-xl border border-az-hairline bg-white p-3.5">
          <dt className="text-xs font-medium text-az-muted">Block</dt>
          <dd className="mt-1 font-mono text-xs font-medium text-az-ink tabular-nums">
            {tx.block ?? "Unknown"}
          </dd>
        </div>
        <div className="rounded-xl border border-az-hairline bg-white p-3.5">
          <dt className="text-xs font-medium text-az-muted">Status</dt>
          <dd className="mt-1">
            <span className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-semibold ${status.tone}`}>
              <StatusIcon size={13} strokeWidth={1.5} />
              {status.label}
            </span>
          </dd>
        </div>
        <div className="rounded-xl border border-az-hairline bg-white p-3.5">
          <dt className="text-xs font-medium text-az-muted">Amount</dt>
          <dd className="mt-1 font-mono text-xs font-medium text-az-ink tabular-nums">
            {tx.value !== null && tx.value !== undefined
              ? `${fmtAmount(tx.value)} ${tx.symbol ?? ""}`
              : "No native value"}
          </dd>
        </div>
        <div className="rounded-xl border border-az-hairline bg-white p-3.5">
          <dt className="text-xs font-medium text-az-muted">Method / Action</dt>
          <dd className="mt-1 break-all font-mono text-xs text-az-ink">{tx.method ?? "Unknown"}</dd>
        </div>
        <div className="rounded-xl border border-az-hairline bg-white p-3.5">
          <dt className="text-xs font-medium text-az-muted">Verify on Explorer</dt>
          <dd className="mt-1">
            <a
              href={explorerUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-lg border border-az-indigo/15 bg-az-indigo-soft px-2.5 py-1.5 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40"
            >
              {explorerName(tx.chain)}
              <ExternalLink size={13} strokeWidth={1.5} />
            </a>
          </dd>
        </div>
      </dl>

      <div className="mt-3 grid items-stretch gap-2 md:grid-cols-[1fr_auto_1fr]">
        <div className="min-w-0 rounded-xl border border-az-hairline bg-white p-3.5">
          <p className="text-xs font-medium text-az-muted">From</p>
          <p className="mt-1 break-all font-mono text-xs text-az-ink">{sender ?? "Unknown"}</p>
          {sender && (
            <div className="mt-2.5 flex flex-wrap items-center gap-2">
              <CopyButton value={sender} label="Copy" />
              <button
                type="button"
                onClick={() => onInvestigate(sender)}
                className="inline-flex items-center gap-1 rounded-lg border border-az-indigo/15 bg-az-indigo-soft px-2.5 py-1.5 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40"
              >
                Investigate
                <ArrowUpRight size={13} strokeWidth={1.5} />
              </button>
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
          <p className="mt-1 break-all font-mono text-xs text-az-ink">{recipient ?? "Unknown"}</p>
          {recipient && (
            <div className="mt-2.5 flex flex-wrap items-center gap-2">
              <CopyButton value={recipient} label="Copy" />
              <button
                type="button"
                onClick={() => onInvestigate(recipient)}
                className="inline-flex items-center gap-1 rounded-lg border border-az-indigo/15 bg-az-indigo-soft px-2.5 py-1.5 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40"
              >
                Investigate
                <ArrowUpRight size={13} strokeWidth={1.5} />
              </button>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
