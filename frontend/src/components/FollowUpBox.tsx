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
      setTurns((prev) => [...prev, {
        question: text,
        answer: data.answer,
        refused: data.refused,
        evidence_ids: data.evidence_ids,
        claims: data.claims,
      }]);
      if (data.routing) onRouting(data.routing);
      setQuestion("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="panel followup">
      <h3>Ask this investigation</h3>
      <p className="muted small">
        Answers use only the stored evidence. If it is not in evidence, the answer is a refusal.
      </p>

      <form onSubmit={submit} className="followup-form">
        <input
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="e.g. which transaction moved the USDT balance?"
          aria-label="Follow-up question"
          disabled={loading}
        />
        <button type="submit" disabled={loading || question.trim().length < 3}>
          {loading ? "Asking…" : "Ask"}
        </button>
      </form>

      {error && <p className="error">{error}</p>}

      <div className="followup-turns">
        {turns.map((turn, index) => (
          <article key={index} className={`followup-turn ${turn.refused ? "refused" : ""}`}>
            <p className="question">{turn.question}</p>
            <p className="answer">{turn.answer}</p>
            {turn.refused && <p className="refusal-note">Not in evidence — no answer invented.</p>}
            {turn.evidence_ids.length > 0 && (
              <footer>
                {turn.evidence_ids.map((id) => (
                  <button key={id} className="ev-chip" onClick={() => onEvidence(id)}>
                    {id}
                  </button>
                ))}
              </footer>
            )}
          </article>
        ))}
      </div>
    </section>
  );
}
