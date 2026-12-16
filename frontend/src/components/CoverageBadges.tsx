import type { Coverage } from "../api/types";

export default function CoverageBadges({ coverage }: { coverage: Coverage }) {
  const unavailable = new Map(coverage.chains_unavailable.map((row) => [row.chain, row.reason]));
  const chains = Array.from(new Set([
    ...coverage.chains_checked,
    ...coverage.chains_unavailable.map((row) => row.chain),
  ]));

  return (
    <section className="coverage">
      <h3>Coverage</h3>
      <div className="chips">
        {chains.length === 0 && <span className="chip chip-warn">no chain queried</span>}
        {chains.map((chain) => {
          const reason = unavailable.get(chain);
          return (
            <span key={chain} className={`chip ${reason ? "chip-warn" : "chip-ok"}`} title={reason ?? "queried"}>
              {chain}
              {reason ? ` — ${reason}` : ""}
            </span>
          );
        })}
        {coverage.truncated?.transfers && <span className="chip chip-warn">transfers truncated</span>}
        {coverage.degraded && <span className="chip chip-warn">degraded</span>}
      </div>
      {coverage.notes.length > 0 && (
        <ul className="coverage-notes">
          {coverage.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
