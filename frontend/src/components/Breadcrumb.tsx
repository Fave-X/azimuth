import { History } from "lucide-react";
import type { InvestigationResult } from "../api/types";
import { shortAddr } from "../lib/format";

export type TrailEntry = {
  subject: string;
  label: string;
  invId: string | null;
  result: InvestigationResult | null;
};

type Props = {
  trail: TrailEntry[];
  activeSubject: string | null;
  onSelect: (entry: TrailEntry, index: number) => void;
};

export default function Breadcrumb({ trail, activeSubject, onSelect }: Props) {
  if (trail.length === 0) return null;

  return (
    <nav className="flex flex-wrap items-center gap-x-2 gap-y-1.5 text-sm" aria-label="Session trail">
      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-az-muted">
        <History size={14} strokeWidth={1.5} />
        Session
      </span>
      {trail.map((entry, index) => {
        const active = entry.subject === activeSubject;
        return (
          <span key={`${entry.subject}-${index}`} className="inline-flex items-center gap-2">
            {index > 0 && <span className="text-az-hairline-strong" aria-hidden="true">/</span>}
            <button
              type="button"
              className={[
                "rounded-lg border px-2.5 py-1 font-mono text-xs font-medium transition-colors",
                active
                  ? "border-az-indigo/20 bg-az-indigo-soft text-az-indigo-tint"
                  : entry.result
                    ? "border-az-hairline bg-white text-az-body hover:border-az-hairline-strong hover:text-az-ink"
                    : "cursor-not-allowed border-az-hairline bg-white text-az-muted opacity-50",
              ].join(" ")}
              disabled={!entry.result}
              title={entry.subject}
              onClick={() => onSelect(entry, index)}
            >
              {entry.label || shortAddr(entry.subject, 6, 4)}
            </button>
          </span>
        );
      })}
    </nav>
  );
}
