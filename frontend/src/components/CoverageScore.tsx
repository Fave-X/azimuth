import { AlertTriangle, CheckCircle2, ChevronDown, ShieldCheck } from "lucide-react";
import type { Coverage, Verdict } from "../api/types";
import { chainDisplay } from "../lib/format";

type Props = {
  coverage: Coverage;
  verdict: Verdict;
};

export default function CoverageScore({ coverage, verdict }: Props) {
  const unavailable = coverage.chains_unavailable;
  const checked = coverage.chains_checked;
  const gapCount = unavailable.length;

  return (
    <details className="group rounded-xl border border-az-hairline bg-az-subtle">
      <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-3 px-4 py-3.5">
        <span className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-2 text-sm font-semibold text-az-ink">
            <ShieldCheck size={16} strokeWidth={1.5} className="text-az-indigo" />
            Coverage &amp; score details
          </span>
          {verdict.fired.map((signal) => (
            <span
              key={signal.id}
              title={signal.detail}
              className={[
                "rounded-md border px-1.5 py-0.5 font-mono text-[11px] font-semibold tabular-nums",
                signal.weight > 0
                  ? "border-az-amber-border bg-az-amber-soft text-az-amber"
                  : "border-az-safe-border bg-az-safe-soft text-az-safe",
              ].join(" ")}
            >
              {signal.id} {signal.weight > 0 ? `+${signal.weight}` : signal.weight}
            </span>
          ))}
          {verdict.fired.length === 0 && (
            <span className="rounded-md border border-az-safe-border bg-az-safe-soft px-2 py-0.5 text-[11px] font-medium text-az-safe">
              No risk signal fired
            </span>
          )}
          {gapCount > 0 ? (
            <span className="inline-flex items-center gap-1 rounded-md border border-az-amber-border bg-az-amber-soft px-2 py-0.5 text-[11px] font-medium text-az-amber">
              <AlertTriangle size={12} strokeWidth={1.5} />
              {gapCount} coverage {gapCount === 1 ? "gap" : "gaps"}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 rounded-md border border-az-safe-border bg-az-safe-soft px-2 py-0.5 text-[11px] font-medium text-az-safe">
              <CheckCircle2 size={12} strokeWidth={1.5} />
              All queried chains covered
            </span>
          )}
        </span>
        <ChevronDown
          size={17}
          strokeWidth={1.5}
          className="shrink-0 text-az-muted transition-transform group-open:rotate-180"
        />
      </summary>

      <div className="grid gap-5 border-t border-az-hairline px-4 py-4 md:grid-cols-2">
        <section>
          <h4 className="text-xs font-semibold text-az-muted">Risk signals</h4>
          <ul className="mt-2.5 space-y-2">
            {verdict.fired.map((signal) => (
              <li
                key={signal.id}
                className="rounded-lg border border-az-amber-border bg-az-amber-soft px-3 py-2.5 text-sm text-az-body"
              >
                <span className="font-mono text-xs font-semibold text-az-amber">{signal.id}</span>
                <span className="ml-1.5 font-mono text-xs font-semibold text-az-amber tabular-nums">
                  ({signal.weight > 0 ? `+${signal.weight}` : signal.weight})
                </span>
                <span className="ml-2 font-medium text-az-ink">{signal.label}</span>
                <p className="mt-1 text-xs leading-relaxed text-az-body">{signal.detail}</p>
              </li>
            ))}
            {verdict.checked.map((signal) => (
              <li
                key={signal.id}
                className="rounded-lg border border-az-hairline bg-white px-3 py-2.5 text-sm text-az-body"
              >
                <span className="font-mono text-xs font-semibold text-az-ink">{signal.id}</span>
                <span className="ml-1.5 font-mono text-xs font-semibold text-az-muted tabular-nums">
                  ({signal.weight > 0 ? `+${signal.weight}` : signal.weight})
                </span>
                <span className="ml-2 font-medium text-az-ink">{signal.label}</span>
                <p className="mt-1 text-xs leading-relaxed text-az-muted">Not fired: {signal.detail}</p>
              </li>
            ))}
            {verdict.fired.length === 0 && verdict.checked.length === 0 && (
              <li className="rounded-lg border border-az-hairline bg-white px-3 py-2.5 text-sm text-az-muted">
                No rubric signals were evaluated for this report.
              </li>
            )}
          </ul>
          <p className="mt-3 text-xs leading-relaxed text-az-muted">{verdict.method}</p>
        </section>

        <section>
          <h4 className="text-xs font-semibold text-az-muted">Chain coverage</h4>
          <div className="mt-2.5 space-y-3">
            <div>
              <p className="mb-1.5 text-xs font-medium text-az-body">Checked</p>
              <div className="flex flex-wrap gap-1.5">
                {checked.length === 0 && (
                  <span className="rounded-md border border-az-amber-border bg-az-amber-soft px-2 py-1 text-xs text-az-amber">
                    No chain queried
                  </span>
                )}
                {checked.map((chain) => (
                  <span
                    key={chain}
                    className="inline-flex items-center gap-1 rounded-md border border-az-safe-border bg-az-safe-soft px-2 py-1 text-xs font-medium text-az-safe"
                  >
                    <CheckCircle2 size={12} strokeWidth={1.5} />
                    {chainDisplay(chain)}
                  </span>
                ))}
              </div>
            </div>

            <div>
              <p className="mb-1.5 text-xs font-medium text-az-body">Not available</p>
              <div className="flex flex-wrap gap-1.5">
                {unavailable.length === 0 && (
                  <span className="rounded-md border border-az-hairline bg-white px-2 py-1 text-xs text-az-muted">
                    None
                  </span>
                )}
                {unavailable.map((row) => (
                  <span
                    key={row.chain}
                    title={row.reason}
                    className="inline-flex items-center gap-1 rounded-md border border-az-amber-border bg-az-amber-soft px-2 py-1 text-xs font-medium text-az-amber"
                  >
                    <AlertTriangle size={12} strokeWidth={1.5} />
                    {chainDisplay(row.chain)}
                    <span className="font-normal opacity-80">· {row.reason.replace(/_/g, " ")}</span>
                  </span>
                ))}
              </div>
            </div>

            {(coverage.truncated?.transfers || coverage.degraded) && (
              <div className="flex flex-wrap gap-1.5">
                {coverage.truncated?.transfers && (
                  <span className="rounded-md border border-az-amber-border bg-az-amber-soft px-2 py-1 text-xs font-medium text-az-amber">
                    Transfers truncated
                  </span>
                )}
                {coverage.degraded && (
                  <span className="rounded-md border border-az-amber-border bg-az-amber-soft px-2 py-1 text-xs font-medium text-az-amber">
                    Coverage degraded
                  </span>
                )}
              </div>
            )}

            {coverage.notes.length > 0 && (
              <ul className="list-disc space-y-1 pl-4 text-xs leading-relaxed text-az-muted">
                {coverage.notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            )}
          </div>
        </section>
      </div>
    </details>
  );
}
