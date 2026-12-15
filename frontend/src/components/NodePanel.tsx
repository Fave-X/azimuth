import { useState } from "react";
import type { GraphNode } from "../api/types";
import { explorerAddr } from "../lib/format";

type Props = {
  node: GraphNode;
  replay: boolean;
  onClose: () => void;
  onInvestigate: (address: string) => void;
};

export default function NodePanel({ node, replay, onClose, onInvestigate }: Props) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(node.address);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  return (
    <section className="node-panel" aria-label="Counterparty">
      <header>
        <h4>{node.label}</h4>
        <button className="icon-btn" onClick={onClose} aria-label="Close">✕</button>
      </header>

      <p className="mono wrap node-address">{node.address}</p>

      <dl>
        <dt>class</dt>
        <dd>{node.label_class}</dd>
        <dt>label</dt>
        <dd>
          {node.label}
          {node.label_source ? <span className="muted small"> · {node.label_source}</span> : null}
        </dd>
        <dt>chain</dt>
        <dd>{node.chain || "mixed"}</dd>
      </dl>

      <div className="node-actions">
        <button className="ghost" onClick={copy}>{copied ? "Copied" : "Copy address"}</button>
        <a className="btn" href={explorerAddr(node.chain, node.address)} target="_blank" rel="noreferrer">
          Explorer
        </a>
        <button onClick={() => onInvestigate(node.address)}>Investigate this address</button>
      </div>

      {replay && (
        <p className="muted small">
          Replay mode: only subjects with a recorded bundle resolve. Others return a clear 409.
        </p>
      )}
    </section>
  );
}
