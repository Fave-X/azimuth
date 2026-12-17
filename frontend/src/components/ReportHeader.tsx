import {
  AlertTriangle,
  Bell,
  BellRing,
  Check,
  ChevronDown,
  Clock,
  Download,
  FileCheck,
  FileJson,
  FileSpreadsheet,
  FileText,
  Link2,
  Loader2,
  Receipt,
  ShieldAlert,
  ShieldCheck,
  Timer,
  Wallet,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { InvestigationResult } from "../api/types";
import { fmtAmount, fmtCost, fmtDateTimeParts, fmtMs, fmtTime } from "../lib/format";
import CopyButton from "./CopyButton";
import CoverageScore from "./CoverageScore";

type Props = {
  result: InvestigationResult;
  shareUrl: string;
  watching: boolean;
  watchBusy?: boolean;
  onWatch: () => void;
  onExportMd: () => void;
  onExportCsv: () => void;
  onExportJson: () => void;
};

type BandStyle = {
  pill: string;
  icon: typeof ShieldCheck;
  label: string;
};

const BAND_MEANING: Record<InvestigationResult["verdict"]["band"], string> = {
  low: "Low (0–19): No strong warning signs",
  elevated: "Elevated (20–49): Warning signs worth reviewing",
  high: "High (50–74): Multiple strong risk signals",
  critical: "Critical (75–100): Severe combined risk signals",
};

function bandStyle(band: InvestigationResult["verdict"]["band"]): BandStyle {
  if (band === "low") {
    return {
      pill: "border-az-safe-border bg-az-safe-soft text-az-safe",
      icon: ShieldCheck,
      label: "Low",
    };
  }
  if (band === "elevated") {
    return {
      pill: "border-az-amber-border bg-az-amber-soft text-az-amber",
      icon: AlertTriangle,
      label: "Elevated",
    };
  }
  if (band === "high") {
    return {
      pill: "border-az-coral-border bg-az-coral-soft text-az-coral",
      icon: ShieldAlert,
      label: "High",
    };
  }
  return {
    pill: "border-az-coral-border bg-az-coral-soft text-az-coral",
    icon: ShieldAlert,
    label: "Critical",
  };
}

function humanize(value: string): string {
  const spaced = value.replace(/_/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

function latestActivity(result: InvestigationResult): {
  timestamp: string;
  direction: "in" | "out" | "self" | "tx";
  amount: number;
  symbol: string;
} | null {
  const candidates: { timestamp: string; direction: "in" | "out" | "self" | "tx"; amount: number; symbol: string }[] = [];
  for (const transfer of result.transfers ?? []) {
    if (transfer.timestamp) {
      candidates.push({
        timestamp: transfer.timestamp,
        direction: transfer.direction,
        amount: transfer.amount,
        symbol: transfer.symbol,
      });
    }
  }
  for (const flow of result.flows ?? []) {
    if (flow.at) {
      candidates.push({
        timestamp: flow.at,
        direction: flow.direction,
        amount: flow.amount,
        symbol: flow.symbol,
      });
    }
  }
  if (candidates.length === 0 && result.tx?.timestamp) {
    return {
      timestamp: result.tx.timestamp,
      direction: "tx",
      amount: result.tx.value ?? 0,
      symbol: result.tx.symbol ?? "",
    };
  }
  if (candidates.length === 0) return null;
  return candidates.reduce((latest, candidate) => {
    const latestMs = new Date(latest.timestamp).getTime();
    const candidateMs = new Date(candidate.timestamp).getTime();
    return candidateMs > latestMs ? candidate : latest;
  });
}

export default function ReportHeader({
  result,
  shareUrl,
  watching,
  watchBusy = false,
  onWatch,
  onExportMd,
  onExportCsv,
  onExportJson,
}: Props) {
  const [linkCopied, setLinkCopied] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const exportRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!exportOpen) return undefined;
    const onPointerDown = (event: MouseEvent) => {
      if (exportRef.current && !exportRef.current.contains(event.target as Node)) {
        setExportOpen(false);
      }
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setExportOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [exportOpen]);

  const copyLink = async () => {
    let copied = false;
    try {
      await navigator.clipboard.writeText(shareUrl);
      copied = true;
    } catch {
      try {
        const textarea = document.createElement("textarea");
        textarea.value = shareUrl;
        textarea.setAttribute("readonly", "");
        textarea.style.position = "fixed";
        textarea.style.opacity = "0";
        document.body.appendChild(textarea);
        textarea.select();
        copied = document.execCommand("copy");
        textarea.remove();
      } catch {
        copied = false;
      }
    }
    if (copied) {
      setLinkCopied(true);
      window.setTimeout(() => setLinkCopied(false), 1600);
    }
  };

  const band = bandStyle(result.verdict.band);
  const BandIcon = band.icon;
  const isTx = result.subject.kind === "tx";
  const claimsDropped = result.validation.claims_dropped;
  const latest = latestActivity(result);
  const latestWhen = latest ? fmtDateTimeParts(latest.timestamp) : null;
  const latestDirection =
    latest?.direction === "in"
      ? { label: "Inbound", tone: "border-az-safe-border bg-az-safe-soft text-az-safe" }
      : latest?.direction === "out"
        ? { label: "Outbound", tone: "border-az-coral-border bg-az-coral-soft text-az-coral" }
        : latest?.direction === "self"
          ? { label: "Self", tone: "border-az-hairline bg-white text-az-muted" }
          : { label: "Transaction", tone: "border-az-indigo/15 bg-az-indigo-soft text-az-indigo-tint" };

  return (
    <header className="border-b border-az-hairline px-5 py-6 sm:px-7 sm:py-7">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="inline-flex items-center gap-1.5 text-sm font-medium text-az-body">
            {isTx ? (
              <Receipt size={16} strokeWidth={1.5} className="text-az-indigo" />
            ) : (
              <Wallet size={16} strokeWidth={1.5} className="text-az-indigo" />
            )}
            {isTx ? "Transaction report" : "Wallet report"}
          </span>
          <span className="rounded-md border border-az-hairline bg-az-subtle px-2 py-0.5 font-mono text-[11px] font-medium uppercase tracking-wide text-az-body">
            {result.tx?.chain ?? result.subject.chain}
          </span>
          <span className="text-xs text-az-muted">Investigated {fmtTime(result.created_at)}</span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void copyLink()}
            aria-live="polite"
            className="inline-flex items-center gap-1.5 rounded-xl border border-az-indigo/15 bg-az-indigo-soft px-3 py-2 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40"
          >
            {linkCopied ? <Check size={14} strokeWidth={1.5} /> : <Link2 size={14} strokeWidth={1.5} />}
            {linkCopied ? "Link copied" : "Copy link"}
          </button>

          {!isTx && (
            <button
              type="button"
              onClick={onWatch}
              disabled={watchBusy}
              title={watching ? "Open watchlist" : "Watch this wallet for new transfers"}
              className={[
                "inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold transition-colors disabled:opacity-60",
                watching
                  ? "border-az-safe-border bg-az-safe-soft text-az-safe hover:border-az-safe-bright"
                  : "border-az-hairline bg-white text-az-body hover:border-az-hairline-strong hover:text-az-ink",
              ].join(" ")}
            >
              {watchBusy ? (
                <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
              ) : watching ? (
                <BellRing size={14} strokeWidth={1.5} />
              ) : (
                <Bell size={14} strokeWidth={1.5} />
              )}
              {watching ? "Watching" : "Watch"}
            </button>
          )}

          <div className="relative" ref={exportRef}>
            <button
              type="button"
              onClick={() => setExportOpen((value) => !value)}
              aria-haspopup="menu"
              aria-expanded={exportOpen}
              className="inline-flex items-center gap-1.5 rounded-xl border border-az-hairline bg-white px-3 py-2 text-xs font-semibold text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink"
            >
              <Download size={14} strokeWidth={1.5} />
              Export
              <ChevronDown
                size={14}
                strokeWidth={1.5}
                className={`transition-transform ${exportOpen ? "rotate-180" : ""}`}
              />
            </button>
            {exportOpen && (
              <div
                role="menu"
                aria-label="Export report"
                className="absolute right-0 z-30 mt-2 w-56 rounded-xl border border-az-hairline bg-white p-1.5 shadow-lg"
              >
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setExportOpen(false);
                    onExportMd();
                  }}
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-az-body transition-colors hover:bg-az-subtle hover:text-az-ink"
                >
                  <FileText size={14} strokeWidth={1.5} className="text-az-indigo" />
                  Markdown report (.md)
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setExportOpen(false);
                    onExportCsv();
                  }}
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-az-body transition-colors hover:bg-az-subtle hover:text-az-ink"
                >
                  <FileSpreadsheet size={14} strokeWidth={1.5} className="text-az-indigo" />
                  Filtered ledger (.csv)
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setExportOpen(false);
                    onExportJson();
                  }}
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-az-body transition-colors hover:bg-az-subtle hover:text-az-ink"
                >
                  <FileJson size={14} strokeWidth={1.5} className="text-az-indigo" />
                  Raw data (.json)
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <span
          className={`inline-flex items-center gap-2 rounded-full border px-4 py-2 text-base font-semibold tabular-nums ${band.pill}`}
        >
          <BandIcon size={18} strokeWidth={1.5} />
          {band.label} · {result.verdict.score}/100
        </span>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-az-hairline bg-white px-3 py-1.5 text-xs font-medium text-az-body">
          Confidence: {humanize(result.verdict.confidence)}
        </span>
        {result.status !== "done" && (
          <span
            className={[
              "rounded-full border px-3 py-1.5 text-xs font-medium",
              result.status === "partial"
                ? "border-az-amber-border bg-az-amber-soft text-az-amber"
                : "border-az-coral-border bg-az-coral-soft text-az-coral",
            ].join(" ")}
          >
            Run status: {humanize(result.status)}
          </span>
        )}
      </div>
      <p className="mt-2 text-xs leading-relaxed text-az-body">{BAND_MEANING[result.verdict.band]}</p>

      <div className="mt-4 flex flex-wrap items-center gap-2.5 rounded-xl border border-az-hairline bg-az-subtle px-3.5 py-3">
        <span className="text-xs font-medium text-az-muted">Subject</span>
        <span className="min-w-0 flex-1 break-all font-mono text-sm text-az-ink">
          {result.subject.address}
        </span>
        <CopyButton value={result.subject.address} label="Copy" />
      </div>

      {latest && latestWhen && (
        <div className="mt-4 flex flex-wrap items-center gap-2 rounded-xl border border-az-hairline bg-az-subtle px-3.5 py-2.5 text-xs text-az-body">
          <span className="inline-flex items-center gap-1.5 font-semibold text-az-ink">
            <Clock size={14} strokeWidth={1.5} className="text-az-indigo" />
            Latest activity
          </span>
          <span className="font-mono text-az-body tabular-nums">
            {latestWhen.date} · {latestWhen.time}
          </span>
          <span className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${latestDirection.tone}`}>
            {latestDirection.label}
          </span>
          <span className="font-mono font-semibold text-az-ink tabular-nums">
            {fmtAmount(latest.amount)} {latest.symbol}
          </span>
        </div>
      )}

      <div className="mt-6 grid gap-3 sm:grid-cols-3">
        <div className="rounded-xl border border-az-hairline bg-az-subtle p-4">
          <div className="flex items-center gap-2 text-xs font-medium text-az-muted">
            <span className="grid h-7 w-7 place-items-center rounded-lg border border-az-hairline bg-white text-az-indigo">
              <Timer size={15} strokeWidth={1.5} />
            </span>
            Speed
          </div>
          <p className="mt-2 text-2xl font-semibold tracking-tight text-az-ink tabular-nums">
            {fmtMs(result.metrics.wall_clock_ms)}
          </p>
          <p className="mt-0.5 text-xs text-az-muted">
            {result.metrics.llm_turns} model turns · {result.metrics.tool_calls} chain calls
          </p>
        </div>

        <div className="rounded-xl border border-az-hairline bg-az-subtle p-4">
          <div className="flex items-center gap-2 text-xs font-medium text-az-muted">
            <span className="grid h-7 w-7 place-items-center rounded-lg border border-az-hairline bg-white text-az-safe">
              <FileCheck size={15} strokeWidth={1.5} />
            </span>
            Verified proofs
          </div>
          <p className="mt-2 text-2xl font-semibold tracking-tight text-az-ink tabular-nums">
            {result.metrics.claims_kept}
          </p>
          <p className="mt-0.5 text-xs text-az-muted">
            cited findings{claimsDropped > 0 ? ` · ${claimsDropped} dropped by validator` : " · 0 dropped"}
          </p>
        </div>

        <div className="rounded-xl border border-az-hairline bg-az-subtle p-4">
          <div className="flex items-center gap-2 text-xs font-medium text-az-muted">
            <span className="grid h-7 w-7 place-items-center rounded-lg border border-az-hairline bg-white text-az-amber">
              <Receipt size={15} strokeWidth={1.5} />
            </span>
            Run cost est.
          </div>
          <p className="mt-2 text-2xl font-semibold tracking-tight text-az-ink tabular-nums">
            {fmtCost(result.metrics.cost_usd_est)}
          </p>
          <p className="mt-0.5 text-xs text-az-muted">estimated inference cost</p>
        </div>
      </div>

      <div className="mt-4">
        <CoverageScore coverage={result.coverage} verdict={result.verdict} />
      </div>
    </header>
  );
}
