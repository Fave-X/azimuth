import type { GraphNode } from "../api/types";
import { explorerAddr } from "../lib/format";
import CopyButton from "./CopyButton";

type Props = {
  node: GraphNode;
  replay: boolean;
  onClose: () => void;
  onInvestigate: (address: string) => void;
};

export default function NodePanel({ node, replay, onClose, onInvestigate }: Props) {
  return (
    <section className="node-panel" aria-label="Counterparty">
      <header>
        <h4>{node.label}</h4>
        <button className="icon-btn" onClick={onClose} aria-label="Close">✕</button>
      </header>

      <p className="mono wrap node-address">
        {node.address} <CopyButton value={node.address} />
      </p>

      <dl>
        <dt>class</dt>
        <dd>{node.label_class}</dd>
        <dt>label</dt>
        <dd>
          {node.label}
          {node.label_source ? <span className="faint small"> · {node.label_source}</span> : null}
        </dd>
        <dt>chain</dt>
        <dd>{node.chain || "mixed"}</dd>
      </dl>

      <div className="node-actions">
        <a className="btn" href={explorerAddr(node.chain, node.address)} target="_blank" rel="noreferrer">
          Explorer ↗
        </a>
        <button className="btn-primary" onClick={() => onInvestigate(node.address)}>
          Investigate this address
        </button>
      </div>

      {replay && (
        <p className="muted small">
          Replay mode: only subjects with a recorded bundle resolve. Others return a clear 409.
        </p>
      )}
    </section>
  );
}
