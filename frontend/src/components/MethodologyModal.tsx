import { AlertTriangle, BookOpen, FlaskConical, Route, ShieldCheck, X } from "lucide-react";
import { useEffect } from "react";

type Props = {
  open: boolean;
  onClose: () => void;
  promptVersion?: string;
  promptFingerprint?: string;
};

const RUBRIC = [
  { id: "R1", weight: "+40", label: "Sanctioned counterparty (1 hop)" },
  { id: "R2", weight: "+30", label: "Drain pattern" },
  { id: "R3", weight: "+15", label: "Privacy-bridge / mixer exit" },
  { id: "R4", weight: "+10", label: "Dormancy break" },
  { id: "R5", weight: "+10", label: "Fan-out burst" },
  { id: "R6", weight: "+10", label: "Unlimited approval" },
  { id: "R7", weight: "+5", label: "Bridge round-trip" },
  { id: "R8", weight: "−5", label: "Address-poisoning dust" },
];

const BANDS = [
  { band: "Low", range: "<20", tone: "border-az-safe-border bg-az-safe-soft text-az-safe" },
  { band: "Elevated", range: "20–49", tone: "border-az-amber-border bg-az-amber-soft text-az-amber" },
  { band: "High", range: "50–74", tone: "border-az-coral-border bg-az-coral-soft text-az-coral" },
  { band: "Critical", range: "≥75", tone: "border-az-coral-border bg-az-coral-soft text-az-coral" },
];

const VALIDATION = [
  { id: "V1", label: "Evidence exists and resolves", detail: "Every cited evidence id must exist in the stored investigation." },
  { id: "V2", label: "Evidence belongs to this run", detail: "Citations from another investigation are rejected." },
  { id: "V3", label: "Inferences rest on kept facts", detail: "Inference and factual claims must cite valid evidence; unsupported claims are dropped." },
  { id: "V4", label: "1-cent numeric grounding gate", detail: "Every number must appear in the deterministic fact sheet or evidence summaries within one cent." },
  { id: "V5", label: "No absence claim on unchecked chains", detail: "A report cannot call a chain clean or empty if coverage says it was unavailable." },
  { id: "V6", label: "No accusatory identity or intent", detail: "Behaviour is described without naming people, groups, or countries as responsible." },
];

const GOLDEN_CASES = [
  { name: "Case 1 — THORChain Exploit (EVM Leg)", expected: "Elevated or higher", measured: "Low · 15/100", status: "Done (documented calibration miss)" },
  { name: "Case 1 — THORChain BTC Leg", expected: "Elevated or higher", measured: "Elevated · 30/100", status: "Done" },
  { name: "Case 2A — TRON drain victim", expected: "Elevated or higher", measured: "Elevated · 40/100", status: "Done" },
  { name: "Case 2B — TRON drain fee wallet", expected: "Elevated or higher", measured: "Elevated · 30/100", status: "Done" },
  { name: "Case 3 — Binance 14 hot wallet", expected: "Benign (low <20)", measured: "Low · 0/100", status: "Done" },
  { name: "Case 3 — Bybit TRON hot wallet", expected: "Benign (low <20)", measured: "Low · 0/100", status: "Done" },
];

const LIMITATIONS = [
  "Free Etherscan V2 covers Ethereum, Arbitrum, and Polygon; Avalanche uses Routescan and Optimism uses Blockscout.",
  "Base and BSC are reported as plan_not_supported; DOGE, LTC, BCH, and XRP adapters are not integrated and are reported as explicit gaps.",
  "OFAC screening is exact-address matching against the SDN list. It is an address match, not a compliance determination.",
  "TRON approvals are decoded heuristically from approve selectors; no claim depends on their completeness.",
  "USD values use current spot prices, never historical prices. Missing prices stay unpriced rather than assumed.",
  "Azimuth reports observable behaviour and never attributes identity, group, country, or intent.",
];

export default function MethodologyModal({
  open,
  onClose,
  promptVersion,
  promptFingerprint,
}: Props) {
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-az-ink/25 p-4 backdrop-blur-[2px] sm:items-center sm:p-6"
      onClick={onClose}
      role="presentation"
    >
      <div
        className="my-auto w-full max-w-4xl overflow-hidden rounded-2xl border border-az-hairline bg-white shadow-2xl"
        role="dialog"
        aria-modal="true"
        aria-label="Methodology and limitations"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-az-hairline bg-white/95 px-5 py-4 backdrop-blur sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-az-indigo/15 bg-az-indigo-soft text-az-indigo">
              <BookOpen size={16} strokeWidth={1.5} />
            </span>
            <div>
              <h2 className="text-base font-semibold text-az-ink">Methodology &amp; limitations</h2>
              <p className="text-xs text-az-muted">How Azimuth scores, cites, routes, and states its limits.</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close methodology and limitations"
            className="inline-flex items-center gap-1.5 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-medium text-az-muted transition-colors hover:border-az-hairline-strong hover:text-az-ink"
          >
            <X size={14} strokeWidth={1.5} />
            Esc
          </button>
        </header>

        <div className="max-h-[75vh] space-y-7 overflow-y-auto px-5 py-6 sm:px-6">
          {(promptVersion || promptFingerprint) && (
            <div className="flex flex-wrap items-center gap-2 rounded-xl border border-az-hairline bg-az-subtle px-3.5 py-2.5 text-xs text-az-body">
              <span className="font-semibold text-az-ink">Prompt</span>
              <span className="rounded-md border border-az-indigo/15 bg-az-indigo-soft px-2 py-0.5 font-mono text-[11px] font-semibold text-az-indigo-tint">
                {promptVersion ?? "v2"}
              </span>
              <span className="text-az-muted">·</span>
              <span className="font-semibold text-az-ink">Fingerprint</span>
              <span className="break-all font-mono text-[11px] text-az-body">
                {promptFingerprint ?? "unknown"}
              </span>
            </div>
          )}

          <section>
            <h3 className="inline-flex items-center gap-2 text-sm font-semibold text-az-ink">
              <ShieldCheck size={16} strokeWidth={1.5} className="text-az-indigo" />
              Deterministic rubric (R1–R8)
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-az-body">
              The score is the clamped sum of fired rubric weights, computed in Python. No model output feeds the
              score. Confidence is separate from severity: it reflects evidence completeness and coverage quality,
              not how serious the behaviour looks.
            </p>
            <div className="mt-3 overflow-x-auto rounded-xl border border-az-hairline">
              <table className="w-full min-w-[520px] border-collapse text-left text-xs">
                <thead className="bg-az-subtle text-[11px] text-az-muted">
                  <tr>
                    <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Signal</th>
                    <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Weight</th>
                    <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Behaviour</th>
                  </tr>
                </thead>
                <tbody>
                  {RUBRIC.map((row) => (
                    <tr key={row.id} className="border-b border-az-hairline/70 last:border-b-0">
                      <td className="whitespace-nowrap px-3 py-2 font-mono font-semibold text-az-ink">{row.id}</td>
                      <td className="whitespace-nowrap px-3 py-2 font-mono font-semibold text-az-ink tabular-nums">{row.weight}</td>
                      <td className="px-3 py-2 text-az-body">{row.label}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              {BANDS.map((item) => (
                <span key={item.band} className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${item.tone}`}>
                  <span className="font-semibold">{item.band}</span>
                  <span className="font-mono tabular-nums">{item.range}</span>
                </span>
              ))}
            </div>
          </section>

          <section className="border-t border-az-hairline pt-6">
            <h3 className="inline-flex items-center gap-2 text-sm font-semibold text-az-ink">
              <FlaskConical size={16} strokeWidth={1.5} className="text-az-indigo" />
              Integrity &amp; validation (V1–V6)
            </h3>
            <ul className="mt-3 grid gap-2 sm:grid-cols-2">
              {VALIDATION.map((row) => (
                <li key={row.id} className="rounded-xl border border-az-hairline bg-az-subtle p-3">
                  <p className="text-xs font-semibold text-az-ink">
                    <span className="mr-1.5 font-mono text-az-indigo-tint">{row.id}</span>
                    {row.label}
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-az-body">{row.detail}</p>
                </li>
              ))}
            </ul>
          </section>

          <section className="border-t border-az-hairline pt-6">
            <h3 className="inline-flex items-center gap-2 text-sm font-semibold text-az-ink">
              <Route size={16} strokeWidth={1.5} className="text-az-indigo" />
              Fireworks Nexus two-lane routing
            </h3>
            <div className="mt-3 overflow-x-auto rounded-xl border border-az-hairline">
              <table className="w-full min-w-[520px] border-collapse text-left text-xs">
                <thead className="bg-az-subtle text-[11px] text-az-muted">
                  <tr>
                    <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Task</th>
                    <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Lane</th>
                    <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Policy</th>
                  </tr>
                </thead>
                <tbody>
                  <tr className="border-b border-az-hairline/70">
                    <td className="px-3 py-2 font-mono text-az-ink">plan, followup</td>
                    <td className="px-3 py-2"><span className="rounded-md border border-az-indigo/15 bg-az-indigo-soft px-2 py-0.5 font-mono text-[11px] font-semibold text-az-indigo-tint">auto</span></td>
                    <td className="px-3 py-2 text-az-body">Router chooses the open-weight model; logged per turn.</td>
                  </tr>
                  <tr>
                    <td className="px-3 py-2 font-mono text-az-ink">query_gen, synthesize, repair</td>
                    <td className="px-3 py-2"><span className="rounded-md border border-az-amber-border bg-az-amber-soft px-2 py-0.5 font-mono text-[11px] font-semibold text-az-amber">ultrafast</span></td>
                    <td className="px-3 py-2 text-az-body">Pinned to the Ultra-fast router for lower latency at higher token price.</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p className="mt-3 rounded-xl border border-az-hairline bg-az-subtle px-3.5 py-3 text-xs leading-relaxed text-az-body">
              v1 A/B on identical fixtures: the Ultra-fast pin cut p50 wall clock by <b className="text-az-ink">−49.7%</b> and
              TTFT by <b className="text-az-ink">−73.3%</b>, at 1.5× estimated cost and 98.2% warm-cache input.
            </p>
          </section>

          <section className="border-t border-az-hairline pt-6">
            <h3 className="inline-flex items-center gap-2 text-sm font-semibold text-az-ink">
              <BookOpen size={16} strokeWidth={1.5} className="text-az-indigo" />
              Published golden evaluation (6 demo cases)
            </h3>
            <div className="mt-3 overflow-x-auto rounded-xl border border-az-hairline">
              <table className="w-full min-w-[620px] border-collapse text-left text-xs">
                <thead className="bg-az-subtle text-[11px] text-az-muted">
                  <tr>
                    <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Case</th>
                    <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Expected</th>
                    <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Measured band / score</th>
                    <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {GOLDEN_CASES.map((row) => (
                    <tr key={row.name} className="border-b border-az-hairline/70 last:border-b-0">
                      <td className="px-3 py-2 font-medium text-az-ink">{row.name}</td>
                      <td className="px-3 py-2 text-az-body">{row.expected}</td>
                      <td className="whitespace-nowrap px-3 py-2 font-mono text-az-ink tabular-nums">{row.measured}</td>
                      <td className="px-3 py-2 text-az-body">{row.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-3 inline-flex items-center gap-2 rounded-xl border border-az-safe-border bg-az-safe-soft px-3.5 py-2.5 text-xs font-semibold text-az-safe">
              <ShieldCheck size={14} strokeWidth={1.5} />
              0.0% false-positive rate on benign wallets
            </p>
            <p className="mt-2 text-xs leading-relaxed text-az-muted">
              Six demo cases from the 12-subject golden run. Case 1 EVM scores 15 because a single mixer exit carries R3 at 15,
              below the 20 elevated threshold; no weight was tuned to move it.
            </p>
          </section>

          <section className="border-t border-az-hairline pt-6">
            <h3 className="inline-flex items-center gap-2 text-sm font-semibold text-az-ink">
              <AlertTriangle size={16} strokeWidth={1.5} className="text-az-amber" />
              Explicit limitations
            </h3>
            <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-az-body">
              {LIMITATIONS.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}
