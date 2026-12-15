import type { Verdict } from "../api/types";
import { fmtTime, shortAddr } from "../lib/format";

type Props = {
  verdict: Verdict;
  address: string;
  chain: string;
  createdAt: string;
  status: string;
};

export default function VerdictCard({ verdict, address, chain, createdAt, status }: Props) {
  return (
    <section className={`verdict band-${verdict.band}`}>
      <div className="verdict-main">
        <div className="band">
          <span className="band-label">{verdict.band}</span>
          <span className="band-score">{verdict.score}</span>
          <span className="band-max">/100</span>
        </div>
        <div className="verdict-meta">
          <p className="subject mono" title={address}>{shortAddr(address, 10, 6)}</p>
          <p className="muted">
            {chain} · confidence <b>{verdict.confidence.replace(/_/g, " ")}</b> ·{" "}
            <span className={`status status-${status}`}>{status}</span>
          </p>
          <p className="muted small">investigated {fmtTime(createdAt)}</p>
        </div>
      </div>
      <div className="signals">
        {verdict.fired.length === 0 && <span className="muted">no rubric signal fired</span>}
        {verdict.fired.map((signal) => (
          <span key={signal.id} className="signal signal-on" title={signal.detail}>
            {signal.id} +{signal.weight}
          </span>
        ))}
        {verdict.checked
          .filter((signal) => signal.weight < 0)
          .map((signal) => (
            <span key={signal.id} className="signal" title={signal.detail}>
              {signal.id} {signal.weight}
            </span>
          ))}
      </div>
      <details className="rubric-detail">
        <summary>Why this score</summary>
        <ul>
          {verdict.fired.map((signal) => (
            <li key={signal.id}>
              <b>{signal.id}</b> (+{signal.weight}) {signal.label} — {signal.detail}
            </li>
          ))}
          {verdict.checked.map((signal) => (
            <li key={signal.id} className="muted">
              <b>{signal.id}</b> ({signal.weight}) {signal.label} — not fired: {signal.detail}
            </li>
          ))}
        </ul>
        <p className="muted small">{verdict.method}</p>
      </details>
    </section>
  );
}
