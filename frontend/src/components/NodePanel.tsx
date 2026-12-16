import { ArrowRight, ExternalLink, X } from "lucide-react";
import type { GraphNode } from "../api/types";
import { explorerAddr } from "../lib/format";
import CopyButton from "./CopyButton";

type Props = {
  node: GraphNode;
  replay: boolean;
  onClose: () => void;
  onInvestigate: (address: string) => void;
};

const CLASS_COLORS: Record<string, string> = {
  subject: "#4F46E5",
  exchange: "#059669",
  bridge: "#B45309",
  sanctioned: "#BE123C",
  mixer: "#BE123C",
  service: "#B45309",
  counterparty: "#6B7280",
};

export default function NodePanel({ node, replay, onClose, onInvestigate }: Props) {
  const accent = CLASS_COLORS[node.label_class] ?? CLASS_COLORS.counterparty;

  return (
    <section
      className="absolute inset-x-4 bottom-4 z-20 rounded-xl border border-az-hairline bg-white p-4 shadow-lg sm:inset-x-auto sm:right-4 sm:w-[340px]"
      aria-label="Counterparty details"
    >
      <header className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: accent }} />
          <h4 className="truncate text-sm font-semibold text-az-ink">{node.label}</h4>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close counterparty details"
          className="grid h-7 w-7 shrink-0 place-items-center rounded-lg border border-az-hairline bg-white text-az-muted transition-colors hover:border-az-hairline-strong hover:text-az-ink"
        >
          <X size={14} strokeWidth={1.5} />
        </button>
      </header>

      <div className="mt-3 flex items-start gap-2 rounded-lg border border-az-hairline bg-az-subtle px-2.5 py-2">
        <p className="min-w-0 flex-1 break-all font-mono text-[11px] leading-relaxed text-az-body">
          {node.address}
        </p>
        <CopyButton value={node.address} label="Copy" iconOnly />
      </div>

      <dl className="mt-3 grid grid-cols-[64px_1fr] gap-x-3 gap-y-1.5 text-xs">
        <dt className="text-az-muted">Type</dt>
        <dd className="capitalize text-az-ink">{node.label_class}</dd>
        <dt className="text-az-muted">Label</dt>
        <dd>
          <span className="text-az-ink">{node.label}</span>
          {node.label_source ? <span className="block text-az-muted">{node.label_source}</span> : null}
        </dd>
        <dt className="text-az-muted">Chain</dt>
        <dd className="text-az-ink">{node.chain || "Mixed"}</dd>
      </dl>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <a
          href={explorerAddr(node.chain, node.address)}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1.5 rounded-xl border border-az-hairline bg-white px-3 py-2 text-xs font-semibold text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink"
        >
          Explorer
          <ExternalLink size={13} strokeWidth={1.5} />
        </a>
        <button
          type="button"
          onClick={() => onInvestigate(node.address)}
          className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-az-indigo px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-az-indigo-hover"
        >
          Investigate address
          <ArrowRight size={14} strokeWidth={1.5} />
        </button>
      </div>

      {replay && (
        <p className="mt-3 text-[11px] leading-relaxed text-az-amber">
          Replay mode only resolves recorded subjects; other addresses return a clear message.
        </p>
      )}
    </section>
  );
}
