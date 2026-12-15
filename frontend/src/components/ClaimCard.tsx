import type { Claim } from "../api/types";

type Props = {
  claim: Claim;
  onEvidence: (id: string) => void;
};

export default function ClaimCard({ claim, onEvidence }: Props) {
  return (
    <article className={`claim claim-${claim.confidence}`}>
      <header>
        <span className={`type type-${claim.claim_type}`}>{claim.claim_type}</span>
        <span className={`conf conf-${claim.confidence}`}>{claim.confidence.replace(/_/g, " ")}</span>
        {claim.rubric_refs.map((ref) => (
          <span key={ref} className="rubric">{ref}</span>
        ))}
      </header>
      <p>{claim.text}</p>
      {claim.evidence_ids.length > 0 && (
        <footer>
          {claim.evidence_ids.map((id) => (
            <button key={id} className="ev-chip" onClick={() => onEvidence(id)} title="Open evidence">
              {id}
            </button>
          ))}
        </footer>
      )}
    </article>
  );
}
