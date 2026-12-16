import { AlertTriangle, ArrowRight, Loader2, MessageCircle, Send, Sparkles } from "lucide-react";
import { useMemo, useState } from "react";
import type { Claim, FollowUpResponse, InvestigationResult, RoutingEntry } from "../api/types";

type Turn = {
  question: string;
  answer: string;
  refused: boolean;
  evidence_ids: string[];
  claims: Claim[];
};

type Props = {
  invId: string;
  result?: InvestigationResult | null;
  onEvidence: (evidenceId: string) => void;
  onRouting: (entry: RoutingEntry) => void;
};

export default function FollowUpBox({ invId, result, onEvidence, onRouting }: Props) {
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const starterQuestions = useMemo(() => {
    const flows = (result?.fact_sheet?.flows ?? []).filter(
      (flow) => flow.symbol && flow.symbol !== "?",
    );
    const top = [...flows].sort((a, b) => {
      const aValue = a.usd_out ?? a.usd_in ?? 0;
      const bValue = b.usd_out ?? b.usd_in ?? 0;
      return bValue - aValue || b.out - a.out || b.in - a.in;
    })[0];
    const topToken =
      top?.symbol ??
      result?.timeline.symbol ??
      result?.transfers?.find((transfer) => transfer.symbol && transfer.symbol !== "?")?.symbol ??
      null;
    return [
      "Which transaction moved the largest amount?",
      topToken
        ? `What was the balance of ${topToken} before it moved out?`
        : "What was the balance before the largest outflow?",
      "Which chains could not be checked?",
    ];
  }, [result]);

  const ask = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || loading) return;
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(`/api/investigations/${invId}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: trimmed }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? `${response.status}`);
      const data = body as FollowUpResponse;
      setTurns((prev) => [
        ...prev,
        {
          question: trimmed,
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

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    void ask(question);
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

      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-az-muted">
          <Sparkles size={13} strokeWidth={1.5} className="text-az-indigo" />
          Try asking
        </span>
        {starterQuestions.map((prompt) => (
          <button
            key={prompt}
            type="button"
            disabled={loading}
            onClick={() => {
              setQuestion(prompt);
              void ask(prompt);
            }}
            className="rounded-full border border-az-hairline bg-white px-3 py-1.5 text-left text-xs font-medium text-az-body transition-colors hover:border-az-indigo/30 hover:bg-az-indigo-soft hover:text-az-indigo-tint disabled:opacity-50"
          >
            {prompt}
          </button>
        ))}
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
              <p className="mt-2.5 break-anywhere text-[15px] leading-7 text-az-body">{turn.answer}</p>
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
