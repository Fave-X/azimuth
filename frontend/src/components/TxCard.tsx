import type { Pivot, TxInfo } from "../api/types";
import { explorerTx, fmtAmount, fmtTime } from "../lib/format";
import CopyButton from "./CopyButton";

type Props = {
  tx: TxInfo;
  pivots: Pivot[];
  onInvestigate: (address: string) => void;
};

const roleLabel: Record<Pivot["role"], string> = {
  sender: "Investigate sender",
  recipient: "Investigate recipient",
};

export default function TxCard({ tx, pivots, onInvestigate }: Props) {
  return (
    <section className="panel tx-card">
      <h3>Transaction</h3>
      <dl>
        <dt>hash</dt>
        <dd className="mono wrap">
          <a href={tx.explorer_url || explorerTx(tx.chain, tx.hash)} target="_blank" rel="noreferrer">
            {tx.hash}
          </a>{" "}
          <CopyButton value={tx.hash} />
        </dd>
        <dt>chain</dt>
        <dd>{tx.chain}</dd>
        <dt>block</dt>
        <dd className="mono">{tx.block ?? "unknown"}</dd>
        <dt>time</dt>
        <dd className="mono">{tx.timestamp ? fmtTime(tx.timestamp) : "unknown"}</dd>
        <dt>from</dt>
        <dd className="mono wrap">
          {tx.from ?? "unknown"} {tx.from && <CopyButton value={tx.from} />}
        </dd>
        <dt>to</dt>
        <dd className="mono wrap">
          {tx.to ?? "unknown"} {tx.to && <CopyButton value={tx.to} />}
        </dd>
        <dt>value</dt>
        <dd className="mono">
          {tx.value !== null && tx.value !== undefined
            ? `${fmtAmount(tx.value)} ${tx.symbol ?? ""}`
            : "no native value"}
        </dd>
        <dt>method</dt>
        <dd>{tx.method ?? "unknown"}</dd>
      </dl>

      {pivots.length > 0 && (
        <div className="pivot-buttons">
          {pivots.map((pivot) => (
            <button key={`${pivot.role}-${pivot.address}`} onClick={() => onInvestigate(pivot.address)}>
              {roleLabel[pivot.role]}: {pivot.address.slice(0, 8)}…
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
