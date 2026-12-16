import { ArrowRight, Clock, ExternalLink } from "lucide-react";
import type { Claim } from "../api/types";
import { explorerName, explorerTx, fmtDateTimeParts } from "../lib/format";
import type { EvidenceTxMeta } from "../lib/reportMeta";

type Props = {
  claim: Claim;
  onEvidence: (id: string) => void;
  txMeta?: Record<string, EvidenceTxMeta>;
};

const TYPE_LABEL: Record<Claim["claim_type"], string> = {
  fact: "Fact",
  inference: "Inference",
  assessment: "Assessment",
};

const CONFIDENCE_LABEL: Record<Claim["confidence"], string> = {
  confirmed: "Confirmed",
  probable: "Probable",
  unverified: "Unverified",
  unable_to_assess: "Unable to assess",
};

function typeClass(type: Claim["claim_type"]): string {
  if (type === "fact") return "border-az-safe-border bg-az-safe-soft text-az-safe";
  if (type === "assessment") return "border-az-indigo/15 bg-az-indigo-soft text-az-indigo-tint";
  return "border-az-amber-border bg-az-amber-soft text-az-amber";
}

function confidenceClass(confidence: Claim["confidence"]): string {
  if (confidence === "confirmed") return "text-az-safe";
  if (confidence === "probable") return "text-az-amber";
  return "text-az-muted";
}

export default function ClaimCard({ claim, onEvidence, txMeta = {} }: Props) {
  const firstEvidence = claim.evidence_ids[0];
  const evidenceMetas = claim.evidence_ids
    .map((id) => txMeta[id])
    .filter((meta): meta is EvidenceTxMeta => Boolean(meta));
  const meta =
    evidenceMetas.find((item) => item.timestamp && item.tx_hash) ??
    evidenceMetas.find((item) => item.tx_hash) ??
    evidenceMetas.find((item) => item.timestamp);
  const when = meta?.timestamp ? fmtDateTimeParts(meta.timestamp) : null;
  const explorerUrl =
    meta?.explorer_url ??
    (meta?.tx_hash ? explorerTx(meta.chain ?? "", meta.tx_hash) : null);

  return (
    <article className="rounded-xl border border-az-hairline bg-az-subtle p-4 transition-colors hover:border-az-hairline-strong">
      <header className="mb-2 flex flex-wrap items-center gap-2">
        <span className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold ${typeClass(claim.claim_type)}`}>
          {TYPE_LABEL[claim.claim_type]}
        </span>
        <span className={`text-xs font-medium ${confidenceClass(claim.confidence)}`}>
          {CONFIDENCE_LABEL[claim.confidence]}
        </span>
        {claim.rubric_refs.map((ref) => (
          <span
            key={ref}
            className="rounded-md border border-az-amber-border bg-az-amber-soft px-1.5 py-0.5 font-mono text-[10px] font-semibold text-az-amber"
          >
            {ref}
          </span>
        ))}
      </header>

      <p className="text-[14px] leading-relaxed text-az-ink">{claim.text}</p>

      {(claim.evidence_ids.length > 0 || when || explorerUrl) && (
        <footer className="mt-3 flex flex-wrap items-center gap-2">
          {when && (
            <span className="inline-flex items-center gap-1 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 font-mono text-[11px] text-az-body tabular-nums">
              <Clock size={13} strokeWidth={1.5} className="text-az-muted" />
              {when.date} · {when.time}
            </span>
          )}
          {explorerUrl && meta?.tx_hash && (
            <a
              href={explorerUrl}
              target="_blank"
              rel="noreferrer"
              title={meta.tx_hash}
              className="inline-flex items-center gap-1 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/30 hover:bg-az-indigo-soft"
            >
              {explorerName(meta.chain ?? "")}
              <ExternalLink size={13} strokeWidth={1.5} />
            </a>
          )}
          {firstEvidence && (
            <button
              type="button"
              onClick={() => onEvidence(firstEvidence)}
              className="inline-flex items-center gap-1 rounded-lg border border-az-indigo/15 bg-white px-2.5 py-1.5 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40 hover:bg-az-indigo-soft"
            >
              View proof
              <ArrowRight size={13} strokeWidth={1.5} />
            </button>
          )}
          {claim.evidence_ids.map((id) => (
            <button
              key={id}
              type="button"
              onClick={() => onEvidence(id)}
              title={`Open evidence ${id}`}
              className="rounded-md border border-az-hairline bg-white px-2 py-1 font-mono text-[11px] text-az-muted transition-colors hover:border-az-indigo/30 hover:text-az-indigo-tint"
            >
              [{id}]
            </button>
          ))}
        </footer>
      )}
    </article>
  );
}
