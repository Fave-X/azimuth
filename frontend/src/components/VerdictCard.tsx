import type { Verdict } from "../api/types";
import { fmtTime } from "../lib/format";
import CopyButton from "./CopyButton";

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
          <p className="subject-row">
            <span className="subject mono wrap">{address}</span>
            <CopyButton value={address} />
          </p>
          <p className="muted small">
            {chain} · confidence <b>{verdict.confidence.replace(/_/g, " ")}</b> ·{" "}
            <span className={`status status-${status}`}>{status}</span>
          </p>
          <p className="muted small mono">investigated {fmtTime(createdAt)}</p>
        </div>
      </div>

      <div className="signals">
        {verdict.fired.length === 0 && <span className="muted small">no rubric signal fired</span>}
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
              <b className="mono">{signal.id}</b> (+{signal.weight}) {signal.label} — {signal.detail}
            </li>
          ))}
          {verdict.checked.map((signal) => (
            <li key={signal.id}>
              <b className="mono">{signal.id}</b> ({signal.weight}) {signal.label} — not fired: {signal.detail}
            </li>
          ))}
        </ul>
        <p className="faint small">{verdict.method}</p>
      </details>
    </section>
  );
}
