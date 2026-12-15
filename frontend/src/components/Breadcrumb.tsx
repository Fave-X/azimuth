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
  onSelect: (entry: TrailEntry) => void;
};

export default function Breadcrumb({ trail, activeSubject, onSelect }: Props) {
  if (trail.length === 0) return null;

  return (
    <nav className="breadcrumb" aria-label="Investigation trail">
      <span className="muted small">Trail</span>
      {trail.map((entry, index) => {
        const active = entry.subject === activeSubject;
        return (
          <span key={`${entry.subject}-${index}`} className="crumb-wrap">
            {index > 0 && <span className="crumb-arrow">→</span>}
            <button
              className={`crumb ${active ? "active" : ""} ${entry.result ? "" : "pending"}`}
              disabled={!entry.result}
              title={entry.subject}
              onClick={() => onSelect(entry)}
            >
              {entry.label || shortAddr(entry.subject, 6, 4)}
            </button>
          </span>
        );
      })}
    </nav>
  );
}
