import { useMemo, useState } from "react";
import type { Claim } from "../api/types";
import ClaimCard from "./ClaimCard";

type Props = {
  claims: Claim[];
  onEvidence: (evidenceId: string) => void;
};

type Filter = "all" | "fact" | "inference" | "assessment";

const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "fact", label: "Facts" },
  { id: "inference", label: "Inferences" },
  { id: "assessment", label: "Assessments" },
];

export default function ClaimsPanel({ claims, onEvidence }: Props) {
  const [filter, setFilter] = useState<Filter>("all");

  const counts = useMemo(() => ({
    all: claims.length,
    fact: claims.filter((claim) => claim.claim_type === "fact").length,
    inference: claims.filter((claim) => claim.claim_type === "inference").length,
    assessment: claims.filter((claim) => claim.claim_type === "assessment").length,
  }), [claims]);

  const visible = useMemo(
    () => (filter === "all" ? claims : claims.filter((claim) => claim.claim_type === filter)),
    [claims, filter],
  );

  return (
    <>
      <div className="filter-bar" role="tablist" aria-label="Filter claims">
        {FILTERS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={filter === item.id}
            className={`filter ${filter === item.id ? "active" : ""}`}
            onClick={() => setFilter(item.id)}
          >
            {item.label}
            <span className="count">{counts[item.id]}</span>
          </button>
        ))}
      </div>
      <div className="claims">
        {visible.map((claim) => (
          <ClaimCard key={claim.claim_id} claim={claim} onEvidence={onEvidence} />
        ))}
        {visible.length === 0 && (
          <p className="muted small">
            {claims.length === 0 ? "no claim survived validation" : `no ${filter} claims in this report`}
          </p>
        )}
      </div>
    </>
  );
}
