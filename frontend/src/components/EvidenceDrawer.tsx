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
      <div className="drawer-backdrop" onClick={onClose} aria-hidden="true" />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="Evidence">
        <header>
          <h3>{evidence ? `Evidence ${evidence.evidence_id}` : "Evidence"}</h3>
          <button className="icon-btn" onClick={onClose} aria-label="Close evidence">Esc ✕</button>
        </header>

        {loading && <p className="muted small">loading…</p>}
        {error && <p className="error small">{error}</p>}

        {evidence && (
          <div className="drawer-body">
            <dl>
              <dt>kind</dt><dd>{evidence.kind}</dd>
              <dt>chain</dt><dd>{evidence.chain}</dd>
              <dt>subject</dt>
              <dd className="mono wrap">
                {evidence.subject} <CopyButton value={evidence.subject} />
              </dd>
              {evidence.tx_hash && (
                <>
                  <dt>tx hash</dt>
                  <dd className="mono wrap">
                    {evidence.tx_hash} <CopyButton value={evidence.tx_hash} />
                  </dd>
                </>
              )}
              {evidence.block !== null && (
                <>
                  <dt>block</dt><dd className="mono">{evidence.block}</dd>
                </>
              )}
              <dt>observed</dt><dd className="mono">{fmtTime(evidence.observed_at)}</dd>
              <dt>source</dt><dd>{evidence.source_name}</dd>
              <dt>payload</dt><dd className="mono small wrap faint">{evidence.payload_sha256}</dd>
            </dl>

            <p className="summary">{evidence.summary}</p>

            <h4>Query</h4>
            <pre>{JSON.stringify(evidence.query, null, 2)}</pre>

            <a className="btn" href={evidence.source_url} target="_blank" rel="noreferrer">
              Open on explorer ↗
            </a>
          </div>
        )}
      </aside>
    </>
  );
}
