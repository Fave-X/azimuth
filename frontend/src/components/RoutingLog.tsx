import { ChevronDown, Info, Sparkles } from "lucide-react";
import { useState } from "react";
import type { Metrics, RoutingEntry } from "../api/types";
import { fmtCost, fmtInt, fmtMs } from "../lib/format";

type Props = {
  entries: RoutingEntry[];
  metrics?: Metrics | null;
  live: boolean;
  promptVersion?: string;
  promptFingerprint?: string;
};

const shortModel = (model: string) => model.split("/").pop() ?? model;

function laneClass(lane: string): string {
  if (lane === "auto") return "border-az-indigo/15 bg-az-indigo-soft text-az-indigo-tint";
  if (lane === "ultrafast") return "border-az-amber-border bg-az-amber-soft text-az-amber";
  return "border-az-hairline bg-white text-az-body";
}

export default function RoutingLog({
  entries,
  metrics,
  live,
  promptVersion,
  promptFingerprint,
}: Props) {
  const [expanded, setExpanded] = useState(false);

  if (entries.length === 0) {
    return (
      <section
        className="sticky bottom-0 z-30 border-t border-az-hairline bg-white/95 backdrop-blur"
        aria-live="polite"
        aria-label="Fireworks Nexus routing"
      >
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-2 px-4 py-3 text-xs text-az-body sm:px-6">
          <span className="inline-flex items-center gap-1.5 font-semibold text-az-ink">
            <Sparkles size={14} strokeWidth={1.5} className="text-az-indigo" />
            Powered by Fireworks Nexus
            <span
              title="Two-lane routing: plan and followup use the auto lane; query_gen and synthesize use the ultrafast pin. Ultra-fast is faster at a higher token price."
              aria-label="Two-lane routing: plan and followup use the auto lane; query_gen and synthesize use the ultrafast pin."
              className="inline-flex cursor-help items-center text-az-muted hover:text-az-indigo"
            >
              <Info size={13} strokeWidth={1.5} />
            </span>
          </span>
          <span className="text-az-hairline-strong" aria-hidden="true">·</span>
          <span>
            {live
              ? "Waiting for the first routing turn…"
              : "Live model routing appears here when you run an investigation"}
          </span>
          {live && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-az-safe-border bg-az-safe-soft px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-az-safe">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-az-safe-bright" />
              live
            </span>
          )}
        </div>
      </section>
    );
  }

  const reported = entries.filter((entry) => entry.tokens_cached !== null && entry.tokens_in > 0);
  const cachedRatio =
    reported.length > 0
      ? reported.reduce((sum, entry) => sum + (entry.tokens_cached ?? 0), 0) /
        reported.reduce((sum, entry) => sum + entry.tokens_in, 0)
      : null;
  const models = Array.from(new Set(entries.map((entry) => entry.model_served))).filter(Boolean);
  const cost =
    metrics?.cost_usd_est ??
    (entries.some((entry) => entry.cost_usd_est !== null)
      ? entries.reduce((sum, entry) => sum + (entry.cost_usd_est ?? 0), 0)
      : null);
  const wall = metrics?.wall_clock_ms ?? null;
  const cachedPct = cachedRatio === null ? null : Math.round(cachedRatio * 100);

  return (
    <section
      className="sticky bottom-0 z-30 border-t border-az-hairline bg-white/95 backdrop-blur"
      aria-live="polite"
      aria-label="Fireworks Nexus routing"
    >
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-2.5 gap-y-1.5 px-4 py-2.5 text-xs text-az-body sm:px-6">
        <span className="inline-flex items-center gap-1.5 font-semibold text-az-ink">
          <Sparkles size={14} strokeWidth={1.5} className="text-az-indigo" />
          Powered by Fireworks Nexus
          <span
            title="Two-lane routing: plan and followup use the auto lane; query_gen and synthesize use the ultrafast pin. Ultra-fast is faster at a higher token price."
            aria-label="Two-lane routing: plan and followup use the auto lane; query_gen and synthesize use the ultrafast pin."
            className="inline-flex cursor-help items-center text-az-muted hover:text-az-indigo"
          >
            <Info size={13} strokeWidth={1.5} />
          </span>
        </span>
        <span className="text-az-hairline-strong" aria-hidden="true">·</span>
        <span title={models.map(shortModel).join(", ")}>
          <b className="font-mono font-semibold text-az-ink tabular-nums">{models.length}</b> model
          {models.length === 1 ? "" : "s"}
        </span>
        <span className="text-az-hairline-strong" aria-hidden="true">·</span>
        <span title="Provider-reported cached input tokens">
          <b className="font-mono font-semibold text-az-ink tabular-nums">
            {cachedPct === null ? "n/a" : `${cachedPct}%`}
          </b>{" "}
          cached
        </span>
        <span className="text-az-hairline-strong" aria-hidden="true">·</span>
        <span>
          <b className="font-mono font-semibold text-az-ink tabular-nums">{entries.length}</b> turn
          {entries.length === 1 ? "" : "s"}
        </span>
        <span className="text-az-hairline-strong" aria-hidden="true">·</span>
        <span className="font-mono font-semibold text-az-ink tabular-nums">
          {wall === null ? "n/a" : fmtMs(wall)}
        </span>
        <span className="text-az-hairline-strong" aria-hidden="true">·</span>
        <span>
          <b className="font-mono font-semibold text-az-ink tabular-nums">{fmtCost(cost)}</b> est.
        </span>
        {live && (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-az-safe-border bg-az-safe-soft px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-az-safe">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-az-safe-bright" />
            live
          </span>
        )}

        <button
          type="button"
          onClick={() => setExpanded((value) => !value)}
          aria-expanded={expanded}
          className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-[11px] font-semibold text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-indigo"
        >
          {expanded ? "Hide live routing" : "Inspect live routing"}
          <ChevronDown
            size={14}
            strokeWidth={1.5}
            className={`transition-transform ${expanded ? "rotate-180" : ""}`}
          />
        </button>
      </div>

      <div className={`routing-expand ${expanded ? "open" : ""}`}>
        <div>
          <div className="border-t border-az-hairline bg-az-canvas">
            {entries.length === 0 ? (
              <p className="mx-auto max-w-6xl px-4 py-4 text-xs text-az-muted sm:px-6">
                Routing turns will appear here as soon as the investigation starts.
              </p>
            ) : (
              <div className="mx-auto max-w-6xl px-4 pb-3 pt-2 sm:px-6">
                <div className="max-h-64 overflow-x-auto overflow-y-auto rounded-xl border border-az-hairline bg-white">
                  <table className="w-full min-w-[820px] border-collapse text-left text-xs">
                    <thead className="sticky top-0 z-10 bg-az-subtle text-[11px] text-az-muted">
                      <tr>
                        <th className="whitespace-nowrap border-b border-az-hairline px-3 py-2.5 font-semibold">Turn</th>
                        <th className="whitespace-nowrap border-b border-az-hairline px-3 py-2.5 font-semibold">Task</th>
                        <th className="whitespace-nowrap border-b border-az-hairline px-3 py-2.5 font-semibold">Lane</th>
                        <th className="whitespace-nowrap border-b border-az-hairline px-3 py-2.5 font-semibold">Model served</th>
                        <th className="whitespace-nowrap border-b border-az-hairline px-3 py-2.5 text-right font-semibold">Input</th>
                        <th className="whitespace-nowrap border-b border-az-hairline px-3 py-2.5 text-right font-semibold">Cached</th>
                        <th className="whitespace-nowrap border-b border-az-hairline px-3 py-2.5 text-right font-semibold">Output</th>
                        <th className="whitespace-nowrap border-b border-az-hairline px-3 py-2.5 text-right font-semibold">TTFT</th>
                        <th className="whitespace-nowrap border-b border-az-hairline px-3 py-2.5 text-right font-semibold">Wall</th>
                        <th className="whitespace-nowrap border-b border-az-hairline px-3 py-2.5 text-right font-semibold">Cost est.</th>
                      </tr>
                    </thead>
                    <tbody>
                      {entries.map((entry) => (
                        <tr
                          key={`${entry.turn}-${entry.task}-${entry.at}`}
                          className={[
                            "border-b border-az-hairline/70 last:border-b-0",
                            entry.error ? "bg-az-coral-soft/60" : "",
                          ].join(" ")}
                        >
                          <td className="whitespace-nowrap px-3 py-2.5 font-mono text-az-muted tabular-nums">
                            {entry.turn}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5 font-medium text-az-ink">{entry.task}</td>
                          <td className="whitespace-nowrap px-3 py-2.5">
                            <span
                              className={`inline-flex rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold ${laneClass(entry.lane_requested)}`}
                            >
                              {entry.lane_requested}
                            </span>
                          </td>
                          <td
                            className="max-w-[200px] truncate whitespace-nowrap px-3 py-2.5 font-mono text-[11px] text-az-body"
                            title={entry.model_served}
                          >
                            {shortModel(entry.model_served)}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-az-body tabular-nums">
                            {fmtInt(entry.tokens_in)}
                          </td>
                          <td
                            className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-az-body tabular-nums"
                            title={
                              entry.cache_status === "provider_reported"
                                ? entry.tokens_cached
                                  ? "Provider-reported cache hit"
                                  : "Provider-reported cache miss"
                                : "Provider did not report cached tokens"
                            }
                          >
                            {entry.tokens_cached === null ? "n/a" : fmtInt(entry.tokens_cached)}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-az-body tabular-nums">
                            {fmtInt(entry.tokens_out)}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-az-body tabular-nums">
                            {entry.ttft_ms === null ? "n/a" : fmtMs(entry.ttft_ms)}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-az-body tabular-nums">
                            {fmtMs(entry.latency_ms)}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-az-body tabular-nums">
                            {fmtCost(entry.cost_usd_est)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {entries.some((entry) => entry.fallback) && (
                  <p className="mt-2 rounded-lg border border-az-amber-border bg-az-amber-soft px-3 py-2 text-[11px] text-az-amber">
                    Fallback:{" "}
                    {entries
                      .filter((entry) => entry.fallback)
                      .map((entry) => `turn ${entry.turn} ${entry.fallback}`)
                      .join("; ")}
                  </p>
                )}
                {entries.some((entry) => entry.error) && (
                  <p className="mt-2 rounded-lg border border-az-coral-border bg-az-coral-soft px-3 py-2 text-[11px] text-az-coral">
                    Failed calls are logged, not hidden:{" "}
                    {entries
                      .filter((entry) => entry.error)
                      .map((entry) => `turn ${entry.turn} ${entry.error}`)
                      .join("; ")}
                  </p>
                )}
                {(promptVersion || promptFingerprint) && (
                  <p className="mt-2 font-mono text-[11px] text-az-muted">
                    Prompt {promptVersion ?? "v2"} · fingerprint {promptFingerprint ?? "unknown"}
                  </p>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
