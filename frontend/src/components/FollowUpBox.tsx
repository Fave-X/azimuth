import { AlertTriangle, ArrowRight, Loader2, MessageCircle, Send } from "lucide-react";
import { useState } from "react";
import type { Claim, FollowUpResponse, RoutingEntry } from "../api/types";

type Turn = {
  question: string;
  answer: string;
  refused: boolean;
  evidence_ids: string[];
  claims: Claim[];
};

type Props = {
  invId: string;
  onEvidence: (evidenceId: string) => void;
  onRouting: (entry: RoutingEntry) => void;
};

export default function FollowUpBox({ invId, onEvidence, onRouting }: Props) {
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const text = question.trim();
    if (!text || loading) return;
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(`/api/investigations/${invId}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: text }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? `${response.status}`);
      const data = body as FollowUpResponse;
      setTurns((prev) => [
        ...prev,
        {
          question: text,
          answer: data.answer,
          refused: data.refused,
          evidence_ids: data.evidence_ids,
          claims: data.claims,
        },
      ]);
      if (data.routing) onRouting(data.routing);
      setQuestion("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex gap-3 rounded-xl border border-az-hairline bg-az-subtle p-4">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl border border-az-indigo/15 bg-az-indigo-soft text-az-indigo">
          <MessageCircle size={17} strokeWidth={1.5} />
        </span>
        <div>
          <h3 className="text-sm font-semibold text-az-ink">Ask this investigation</h3>
          <p className="mt-1 text-sm leading-relaxed text-az-body">
            Answers use only the evidence stored for this report. If the evidence does not cover a
            question, Azimuth says so instead of guessing.
          </p>
        </div>
      </div>

      <form onSubmit={submit} className="flex flex-col gap-2 sm:flex-row">
        <input
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="e.g. Which transaction moved the USDT balance?"
          aria-label="Follow-up question"
          disabled={loading}
          className="h-12 min-w-0 flex-1 rounded-xl border border-az-hairline-strong bg-white px-4 text-sm text-az-ink placeholder:text-az-muted focus:border-az-indigo focus:outline-none focus:ring-2 focus:ring-az-indigo/20 disabled:bg-az-subtle"
        />
        <button
          type="submit"
          disabled={loading || question.trim().length < 3}
          className="inline-flex h-12 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-az-indigo px-5 text-sm font-semibold text-white transition-colors hover:bg-az-indigo-hover disabled:opacity-50"
        >
          {loading ? (
            <Loader2 size={16} strokeWidth={1.5} className="animate-spin" />
          ) : (
            <Send size={15} strokeWidth={1.5} />
          )}
          {loading ? "Asking…" : "Ask"}
        </button>
      </form>

      {error && (
        <div className="flex items-start gap-2.5 rounded-xl border border-az-coral-border bg-az-coral-soft p-3.5 text-sm text-az-coral">
          <AlertTriangle size={16} strokeWidth={1.5} className="mt-0.5 shrink-0" />
          <p>{error}</p>
        </div>
      )}

      {turns.length > 0 && (
        <div className="space-y-3">
          {turns.map((turn, index) => (
            <article
              key={index}
              className={[
                "rounded-xl border p-4",
                turn.refused
                  ? "border-az-amber-border bg-az-amber-soft"
                  : "border-az-hairline bg-az-subtle",
              ].join(" ")}
            >
              {turn.refused && (
                <div className="mb-2 inline-flex items-center gap-1.5 rounded-md border border-az-amber-border bg-white/60 px-2 py-1 text-xs font-semibold text-az-amber">
                  <AlertTriangle size={13} strokeWidth={1.5} />
                  Not covered by the stored evidence
                </div>
              )}
              <p className="text-xs font-medium text-az-muted">You asked</p>
              <p className="mt-0.5 text-sm font-semibold text-az-ink">{turn.question}</p>
              <p className="mt-2.5 text-[15px] leading-7 text-az-body">{turn.answer}</p>
              {turn.refused && (
                <p className="mt-2 text-xs font-medium text-az-amber">
                  No answer was invented for this question.
                </p>
              )}
              {turn.evidence_ids.length > 0 && (
                <footer className="mt-3 flex flex-wrap items-center gap-2">
                  {turn.evidence_ids.map((id) => (
                    <button
                      key={id}
                      type="button"
                      onClick={() => onEvidence(id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-az-indigo/15 bg-white px-2.5 py-1.5 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40 hover:bg-az-indigo-soft"
                    >
                      View proof
                      <span className="font-mono text-[11px] font-medium opacity-75">· {id}</span>
                      <ArrowRight size={13} strokeWidth={1.5} />
                    </button>
                  ))}
                </footer>
              )}
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
