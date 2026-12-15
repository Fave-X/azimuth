import type { Metrics, RoutingEntry } from "../api/types";
import { fmtInt, fmtMs, fmtUsd } from "../lib/format";

type Props = {
  entries: RoutingEntry[];
  metrics?: Metrics | null;
  live: boolean;
};

const laneLabel = (lane: string) => (lane === "ultrafast" ? "ultra-fast" : lane);

export default function RoutingLog({ entries, metrics, live }: Props) {
  const reported = entries.filter((e) => e.tokens_cached !== null && e.tokens_in > 0);
  const cachedRatio = reported.length
    ? reported.reduce((sum, e) => sum + (e.tokens_cached ?? 0), 0) /
      reported.reduce((sum, e) => sum + e.tokens_in, 0)
    : null;
  const models = Array.from(new Set(entries.map((e) => e.model_served))).filter(Boolean);
  const cost = metrics?.cost_usd_est ?? (entries.some((e) => e.cost_usd_est !== null)
    ? entries.reduce((sum, e) => sum + (e.cost_usd_est ?? 0), 0)
    : null);

  return (
    <section className="routing" aria-live="polite">
      <header className="routing-head">
        <div>
          <h2>Routing log</h2>
          <p className="muted">
            Every model call, as served. <span className="mono">model</span> comes from{" "}
            <span className="mono">response.model</span>, not from our request.
          </p>
        </div>
        <div className="routing-stats">
          <span><b>{models.length}</b> model{models.length === 1 ? "" : "s"}</span>
          <span><b>{cachedRatio === null ? "—" : `${Math.round(cachedRatio * 100)}%`}</b> cached input</span>
          <span><b>{entries.length}</b> LLM turn{entries.length === 1 ? "" : "s"}</span>
          <span><b>{fmtUsd(cost)}</b> est. cost</span>
          {live && <span className="live-dot">live</span>}
        </div>
      </header>

      <div className="routing-table-wrap" hidden={entries.length === 0}>        <table className="routing-table">
          <thead>
            <tr>
              <th>#</th>
              <th>task</th>
              <th>lane</th>
              <th>model served</th>
              <th className="num">in</th>
              <th className="num">out</th>
              <th className="num">cached</th>
              <th className="num">latency</th>
              <th>cache</th>
              <th className="num">cost est.</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((entry) => (
              <tr key={`${entry.turn}-${entry.task}`} className={entry.error ? "row-error" : ""}>
                <td className="mono">{entry.turn}</td>
                <td>{entry.task}</td>
                <td><span className={`lane lane-${entry.lane_requested}`}>{laneLabel(entry.lane_requested)}</span></td>
                <td className="mono model">{entry.model_served}</td>
                <td className="num mono">{fmtInt(entry.tokens_in)}</td>
                <td className="num mono">{fmtInt(entry.tokens_out)}</td>
                <td className="num mono">{entry.tokens_cached === null ? "—" : fmtInt(entry.tokens_cached)}</td>
                <td className="num mono">{fmtMs(entry.latency_ms)}</td>
                <td>
                  {entry.cache_status === "provider_reported" ? (
                    <span className={entry.tokens_cached ? "pill pill-ok" : "pill"}>
                      {entry.tokens_cached ? "hit" : "miss"}
                    </span>
                  ) : (
                    <span className="pill pill-unknown" title="provider did not report cached tokens">unknown</span>
                  )}
                </td>
                <td className="num mono">{fmtUsd(entry.cost_usd_est)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {entries.length === 0 && (
        <p className="routing-hint">No model calls yet — start an investigation to populate the log.</p>
      )}
      {entries.some((e) => e.fallback) && (
        <p className="routing-note">
          fallback: {entries.filter((e) => e.fallback).map((e) => `turn ${e.turn} ${e.fallback}`).join("; ")}
        </p>
      )}
      {entries.some((e) => e.error) && (
        <p className="routing-note error">
          failed calls are logged, not hidden:{" "}
          {entries.filter((e) => e.error).map((e) => `turn ${e.turn} ${e.error}`).join("; ")}
        </p>
      )}
    </section>
  );
}
