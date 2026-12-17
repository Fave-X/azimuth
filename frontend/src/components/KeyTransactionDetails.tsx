import { ArrowUpRight, ExternalLink, KeyRound } from "lucide-react";
import type { Flow, InvestigationResult, TransferRow } from "../api/types";
import {
  explorerAddr,
  explorerName,
  explorerTx,
  fmtAmount,
  fmtDateTimeParts,
  fmtUsd,
  shortAddr,
} from "../lib/format";
import CopyButton from "./CopyButton";

type Props = {
  result: InvestigationResult;
  onInvestigate: (address: string) => void;
};

type KeyTransfer = {
  chain: string;
  tx_hash: string;
  timestamp: string | null;
  direction: "in" | "out" | "self";
  symbol: string;
  amount: number;
  usd_value: number | null;
  from_addr: string;
  to_addr: string;
  explorer_url: string;
};

function fromTransfer(transfer: TransferRow): KeyTransfer {
  return {
    chain: transfer.chain,
    tx_hash: transfer.tx_hash,
    timestamp: transfer.timestamp,
    direction: transfer.direction,
    symbol: transfer.symbol,
    amount: transfer.amount,
    usd_value: transfer.usd_value,
    from_addr: transfer.from_addr,
    to_addr: transfer.to_addr,
    explorer_url: transfer.explorer_url || explorerTx(transfer.chain, transfer.tx_hash),
  };
}

function fromFlow(flow: Flow, subject: string): KeyTransfer {
  const chain = flow.chain || "unknown";
  return {
    chain,
    tx_hash: flow.tx_hash,
    timestamp: flow.at,
    direction: flow.direction,
    symbol: flow.symbol,
    amount: flow.amount,
    usd_value: flow.usd_value,
    from_addr: flow.direction === "out" ? subject : flow.counterparty,
    to_addr: flow.direction === "out" ? flow.counterparty : subject,
    explorer_url: explorerTx(chain, flow.tx_hash),
  };
}

function timeValue(value: string | null): number {
  if (!value) return 0;
  const parsed = new Date(value).getTime();
  return Number.isNaN(parsed) ? 0 : parsed;
}

function pickKeyTransfers(result: InvestigationResult): { label: string; transfer: KeyTransfer }[] {
  const source = result.transfers?.length
    ? result.transfers.map(fromTransfer)
    : (result.flows ?? []).map((flow) => fromFlow(flow, result.subject.address));
  if (source.length === 0) return [];

  const latest = [...source].sort((a, b) => timeValue(b.timestamp) - timeValue(a.timestamp))[0];
  const outflows = source.filter((item) => item.direction === "out");
  const largestOut = [...outflows].sort(
    (a, b) => (b.usd_value ?? 0) - (a.usd_value ?? 0) || b.amount - a.amount,
  )[0];
  const same =
    largestOut &&
    largestOut.tx_hash === latest.tx_hash &&
    largestOut.from_addr === latest.from_addr &&
    largestOut.to_addr === latest.to_addr &&
    largestOut.symbol === latest.symbol;

  const cards: { label: string; transfer: KeyTransfer }[] = [
    { label: "Latest transfer", transfer: latest },
  ];
  if (largestOut && !same) cards.push({ label: "Largest outflow", transfer: largestOut });
  return cards;
}

function AddressRow({
  label,
  address,
  chain,
  onInvestigate,
}: {
  label: string;
  address: string;
  chain: string;
  onInvestigate: (address: string) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="w-16 shrink-0 text-[11px] font-medium text-az-muted">{label}</span>
      <span className="min-w-0 font-mono text-[11px] text-az-ink" title={address}>
        {shortAddr(address, 8, 6)}
      </span>
      <CopyButton value={address} label={`Copy ${label}`} iconOnly />
      <a
        href={explorerAddr(chain, address)}
        target="_blank"
        rel="noreferrer"
        aria-label={`Open ${label} on explorer`}
        title={`Open ${label} on explorer`}
        className="grid h-7 w-7 place-items-center rounded-lg border border-az-hairline bg-white text-az-muted transition-colors hover:border-az-indigo/30 hover:text-az-indigo-tint"
      >
        <ExternalLink size={13} strokeWidth={1.5} />
      </a>
      <button
        type="button"
        onClick={() => onInvestigate(address)}
        aria-label={`Investigate ${label}`}
        title={`Investigate ${label}`}
        className="grid h-7 w-7 place-items-center rounded-lg border border-az-indigo/15 bg-az-indigo-soft text-az-indigo-tint transition-colors hover:border-az-indigo/40"
      >
        <ArrowUpRight size={13} strokeWidth={1.5} />
      </button>
    </div>
  );
}

export default function KeyTransactionDetails({ result, onInvestigate }: Props) {
  const cards = pickKeyTransfers(result);
  if (cards.length === 0) return null;

  return (
    <section className="mt-5" aria-label="Key transaction details">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h3 className="inline-flex items-center gap-1.5 text-sm font-semibold text-az-ink">
          <KeyRound size={15} strokeWidth={1.5} className="text-az-indigo" />
          Key transaction details
        </h3>
        <span className="text-xs text-az-muted">Primary transfer facts with verification links.</span>
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        {cards.map(({ label, transfer }) => {
          const when = fmtDateTimeParts(transfer.timestamp);
          const outbound = transfer.direction === "out";
          const tone = outbound
            ? "border-az-coral-border bg-az-coral-soft text-az-coral"
            : "border-az-safe-border bg-az-safe-soft text-az-safe";
          const verifyUrl = transfer.explorer_url || explorerTx(transfer.chain, transfer.tx_hash);
          return (
            <article key={`${label}-${transfer.tx_hash}`} className="rounded-xl border border-az-hairline bg-az-subtle p-4">
              <header className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold text-az-ink">{label}</span>
                <span className={`rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold ${tone}`}>
                  {outbound ? "OUT" : transfer.direction === "in" ? "IN" : "SELF"}
                </span>
              </header>

              <div className="mt-3 space-y-2">
                <AddressRow label="Sender" address={transfer.from_addr} chain={transfer.chain} onInvestigate={onInvestigate} />
                <AddressRow label="Receiver" address={transfer.to_addr} chain={transfer.chain} onInvestigate={onInvestigate} />
              </div>

              <dl className="mt-3 grid gap-2 rounded-lg border border-az-hairline bg-white p-3 text-xs sm:grid-cols-2">
                <div>
                  <dt className="text-[11px] font-medium text-az-muted">Token &amp; amount</dt>
                  <dd className="mt-0.5 font-mono font-semibold text-az-ink tabular-nums">
                    {fmtAmount(transfer.amount)} {transfer.symbol}
                    {transfer.usd_value !== null && (
                      <span className="ml-1.5 font-normal text-az-muted">· {fmtUsd(transfer.usd_value)} spot</span>
                    )}
                  </dd>
                </div>
                <div>
                  <dt className="text-[11px] font-medium text-az-muted">Date &amp; time (UTC)</dt>
                  <dd className="mt-0.5 font-mono text-az-ink tabular-nums">
                    {when.date} · {when.time}
                  </dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="text-[11px] font-medium text-az-muted">Transaction hash</dt>
                  <dd className="mt-0.5 flex flex-wrap items-center gap-2">
                    <a
                      href={verifyUrl}
                      target="_blank"
                      rel="noreferrer"
                      title={transfer.tx_hash}
                      className="font-mono text-xs font-semibold text-az-indigo-tint hover:underline"
                    >
                      {shortAddr(transfer.tx_hash, 10, 6)}
                    </a>
                    <a
                      href={verifyUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-md border border-az-indigo/15 bg-az-indigo-soft px-2 py-1 text-[11px] font-semibold text-az-indigo-tint hover:border-az-indigo/40"
                    >
                      Verify on {explorerName(transfer.chain)}
                      <ExternalLink size={12} strokeWidth={1.5} />
                    </a>
                  </dd>
                </div>
              </dl>
            </article>
          );
        })}
      </div>
    </section>
  );
}
