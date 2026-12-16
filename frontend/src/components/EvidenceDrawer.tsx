import { AlertTriangle, ExternalLink, FileText, Loader2, X } from "lucide-react";
import { useEffect } from "react";
import type { Evidence } from "../api/types";
import { fmtTime } from "../lib/format";
import CopyButton from "./CopyButton";

type Props = {
  evidence: Evidence | null;
  loading: boolean;
  error: string | null;
  onClose: () => void;
};

export default function EvidenceDrawer({ evidence, loading, error, onClose }: Props) {
  const open = Boolean(evidence || loading || error);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <>
      <div
        className="fixed inset-0 z-50 bg-az-ink/25 backdrop-blur-[2px]"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-az-hairline bg-white shadow-2xl"
        role="dialog"
        aria-modal="true"
        aria-label="Evidence"
      >
        <header className="flex items-center justify-between gap-3 border-b border-az-hairline px-5 py-4">
          <div className="flex min-w-0 items-center gap-2">
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-az-indigo/15 bg-az-indigo-soft text-az-indigo">
              <FileText size={16} strokeWidth={1.5} />
            </span>
            <h3 className="truncate text-sm font-semibold text-az-ink">
              {evidence ? `Evidence ${evidence.evidence_id}` : "Evidence"}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close evidence"
            className="inline-flex items-center gap-1.5 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-medium text-az-muted transition-colors hover:border-az-hairline-strong hover:text-az-ink"
          >
            <X size={14} strokeWidth={1.5} />
            Esc
          </button>
        </header>

        <div className="flex-1 overflow-y-auto px-5 py-5">
          {loading && (
            <p className="inline-flex items-center gap-2 text-sm text-az-muted">
              <Loader2 size={15} strokeWidth={1.5} className="animate-spin" />
              Loading evidence…
            </p>
          )}
          {error && (
            <div className="flex items-start gap-2.5 rounded-xl border border-az-coral-border bg-az-coral-soft p-3.5 text-sm text-az-coral">
              <AlertTriangle size={16} strokeWidth={1.5} className="mt-0.5 shrink-0" />
              <p>{error}</p>
            </div>
          )}

          {evidence && (
            <div className="space-y-5">
              <dl className="grid grid-cols-[88px_1fr] gap-x-3 gap-y-2.5 text-sm">
                <dt className="text-xs font-medium text-az-muted">Kind</dt>
                <dd className="text-az-ink">{evidence.kind}</dd>
                <dt className="text-xs font-medium text-az-muted">Chain</dt>
                <dd className="text-az-ink">{evidence.chain}</dd>
                <dt className="text-xs font-medium text-az-muted">Subject</dt>
                <dd className="flex min-w-0 flex-wrap items-start gap-1.5">
                  <span className="min-w-0 break-all font-mono text-xs text-az-ink">{evidence.subject}</span>
                  <CopyButton value={evidence.subject} label="Copy" iconOnly />
                </dd>
                {evidence.tx_hash && (
                  <>
                    <dt className="text-xs font-medium text-az-muted">Tx hash</dt>
                    <dd className="flex min-w-0 flex-wrap items-start gap-1.5">
                      <span className="min-w-0 break-all font-mono text-xs text-az-ink">{evidence.tx_hash}</span>
                      <CopyButton value={evidence.tx_hash} label="Copy" iconOnly />
                    </dd>
                  </>
                )}
                {evidence.block !== null && (
                  <>
                    <dt className="text-xs font-medium text-az-muted">Block</dt>
                    <dd className="font-mono text-xs text-az-ink tabular-nums">{evidence.block}</dd>
                  </>
                )}
                <dt className="text-xs font-medium text-az-muted">Observed</dt>
                <dd className="font-mono text-xs text-az-ink tabular-nums">{fmtTime(evidence.observed_at)}</dd>
                <dt className="text-xs font-medium text-az-muted">Source</dt>
                <dd className="text-az-ink">{evidence.source_name}</dd>
                <dt className="text-xs font-medium text-az-muted">SHA-256</dt>
                <dd className="flex min-w-0 flex-wrap items-start gap-1.5">
                  <span className="min-w-0 break-all font-mono text-[11px] leading-relaxed text-az-muted">
                    {evidence.payload_sha256}
                  </span>
                  <CopyButton value={evidence.payload_sha256} label="Copy SHA-256" />
                </dd>
              </dl>

              <div className="rounded-xl border border-az-hairline bg-az-subtle p-3.5 text-sm leading-relaxed text-az-body">
                {evidence.summary}
              </div>

              <div>
                <h4 className="mb-2 text-xs font-semibold text-az-muted">Query</h4>
                <pre className="overflow-x-auto rounded-xl border border-az-hairline bg-az-subtle p-3.5 font-mono text-xs leading-relaxed text-az-body">
                  {JSON.stringify(evidence.query, null, 2)}
                </pre>
              </div>

              <a
                href={evidence.source_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-az-indigo px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-az-indigo-hover"
              >
                Open on explorer
                <ExternalLink size={15} strokeWidth={1.5} />
              </a>
            </div>
          )}
        </div>
      </aside>
    </>
  );
}
