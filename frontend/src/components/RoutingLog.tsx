import { useState } from "react";
import type { Metrics, RoutingEntry } from "../api/types";
import { fmtInt, fmtMs, fmtUsd } from "../lib/format";

type Props = {
  entries: RoutingEntry[];
  metrics?: Metrics | null;
  live: boolean;
};

const laneLabel = (lane: string) => (lane === "ultrafast" ? "ultrafast" : lane);
const shortModel = (model: string) => model.split("/").pop() ?? model;

export default function RoutingLog({ entries, metrics, live }: Props) {
  const [expanded, setExpanded] = useState(true);

  const reported = entries.filter((entry) => entry.tokens_cached !== null && entry.tokens_in > 0);
  const cachedRatio = reported.length > 0
    ? reported.reduce((sum, entry) => sum + (entry.tokens_cached ?? 0), 0) /
      reported.reduce((sum, entry) => sum + entry.tokens_in, 0)
    : null;
  const models = Array.from(new Set(entries.map((entry) => entry.model_served))).filter(Boolean);
  const cost = metrics?.cost_usd_est ?? (entries.some((entry) => entry.cost_usd_est !== null)
    ? entries.reduce((sum, entry) => sum + (entry.cost_usd_est ?? 0), 0)
    : null);
  const wall = metrics?.wall_clock_ms ?? null;
  const cachedPct = cachedRatio === null ? null : Math.round(cachedRatio * 100);

  return (
    <section className="routing" aria-live="polite" aria-label="Routing log">
      <div className="routing-summary">
        <span className="routing-label">Nexus Auto</span>

        <span className="routing-models" title={models.join(", ")}>
          <b>{models.length}</b> model{models.length === 1 ? "" : "s"}
          {models.length > 0 && (
            <span className="mono small faint"> · {models.map(shortModel).join(" · ")}</span>
          )}
        </span>

        <span className="cache-meter" title="Provider-reported cached input tokens">
          <span className="cache-bar" aria-hidden="true">
            <span className="cached" style={{ width: `${cachedPct ?? 0}%` }} />
          </span>
          <b>{cachedPct === null ? "—" : `${cachedPct}%`}</b> cached
        </span>

        <span><b>{entries.length}</b> turn{entries.length === 1 ? "" : "s"}</span>
        <span><b>{wall === null ? "—" : fmtMs(wall)}</b> wall</span>
        <span><b>{fmtUsd(cost)}</b> est.</span>
        {live && <span className="muted mono small">streaming</span>}

        {entries.length > 0 && (
          <button
            type="button"
            className="ghost routing-toggle"
            onClick={() => setExpanded((value) => !value)}
            aria-expanded={expanded}
          >
            {expanded ? "Collapse ▾" : "Expand ▸"}
          </button>
        )}
      </div>

      {expanded && entries.length > 0 && (
        <div className="routing-table-wrap">
          <table className="routing-table">
            <thead>
              <tr>
                <th>#</th>
                <th>task</th>
                <th>lane</th>
                <th>model served</th>
                <th className="num">in</th>
                <th className="num">out</th>
                <th className="num">cached</th>
                <th className="num">TTFT</th>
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
                  <td className="mono model" title={entry.model_served}>{shortModel(entry.model_served)}</td>
                  <td className="num mono">{fmtInt(entry.tokens_in)}</td>
                  <td className="num mono">{fmtInt(entry.tokens_out)}</td>
                  <td className="num mono">{entry.tokens_cached === null ? "—" : fmtInt(entry.tokens_cached)}</td>
                  <td className="num mono">{entry.ttft_ms === null ? "—" : fmtMs(entry.ttft_ms)}</td>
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
      )}

      {expanded && entries.some((entry) => entry.fallback) && (
        <p className="routing-note">
          fallback: {entries.filter((entry) => entry.fallback).map((entry) => `turn ${entry.turn} ${entry.fallback}`).join("; ")}
        </p>
      )}
      {expanded && entries.some((entry) => entry.error) && (
        <p className="routing-note">
          failed calls are logged, not hidden:{" "}
          {entries.filter((entry) => entry.error).map((entry) => `turn ${entry.turn} ${entry.error}`).join("; ")}
        </p>
      )}
    </section>
  );
}
