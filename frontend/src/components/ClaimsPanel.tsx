import { useMemo, useState } from "react";
import type { Claim } from "../api/types";
import type { EvidenceTxMeta } from "../lib/reportMeta";
import ClaimCard from "./ClaimCard";

type Props = {
  claims: Claim[];
  onEvidence: (evidenceId: string) => void;
  txMeta?: Record<string, EvidenceTxMeta>;
};

type Filter = "all" | "fact" | "assessment";

const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "fact", label: "Facts" },
  { id: "assessment", label: "Assessments" },
];

export default function ClaimsPanel({ claims, onEvidence, txMeta = {} }: Props) {
  const [filter, setFilter] = useState<Filter>("all");

  const counts = useMemo(
    () => ({
      all: claims.length,
      fact: claims.filter((claim) => claim.claim_type === "fact").length,
      assessment: claims.filter((claim) => claim.claim_type === "assessment").length,
    }),
    [claims],
  );

  const visible = useMemo(
    () => (filter === "all" ? claims : claims.filter((claim) => claim.claim_type === filter)),
    [claims, filter],
  );

  return (
    <div>
      <div
        className="mb-4 inline-flex rounded-xl border border-az-hairline bg-az-subtle p-1"
        role="tablist"
        aria-label="Filter findings"
      >
        {FILTERS.map((item) => {
          const active = filter === item.id;
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setFilter(item.id)}
              className={[
                "rounded-lg px-3 py-1.5 text-sm font-medium transition-colors",
                active
                  ? "border border-az-hairline bg-white text-az-indigo-tint shadow-sm"
                  : "border border-transparent text-az-muted hover:text-az-ink",
              ].join(" ")}
            >
              {item.label}
              <span className="ml-1.5 font-mono text-[11px] tabular-nums opacity-70">{counts[item.id]}</span>
            </button>
          );
        })}
      </div>

      <div className="flex flex-col gap-3">
        {visible.map((claim) => (
          <ClaimCard key={claim.claim_id} claim={claim} onEvidence={onEvidence} txMeta={txMeta} />
        ))}
        {visible.length === 0 && (
          <p className="rounded-xl border border-az-hairline bg-az-subtle p-4 text-sm text-az-muted">
            {claims.length === 0
              ? "No finding survived citation validation for this report."
              : `No ${filter} findings in this report.`}
          </p>
        )}
      </div>
    </div>
  );
}
