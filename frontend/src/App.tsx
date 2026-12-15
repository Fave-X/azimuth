import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import CoverageBadges from "./components/CoverageBadges";
import ClaimCard from "./components/ClaimCard";
import EvidenceDrawer from "./components/EvidenceDrawer";
import RoutingLog from "./components/RoutingLog";
import VerdictCard from "./components/VerdictCard";
import { getDemoCases, getEvidence, getHealth, getResult, startInvestigation } from "./api/client";
import type {
  Claim,
  DemoCase,
  Evidence,
  Health,
  InvestigationResult,
  RoutingEntry,
} from "./api/types";
import { explorerTx, fmtAmount, fmtMs, fmtTime, shortAddr } from "./lib/format";

const STATES = ["INTAKE", "PREFETCH", "PLAN", "ACT", "OBSERVE", "DECIDE", "SYNTHESIZE", "VALIDATE"];

type Phase = "idle" | "running" | "done" | "error";

export default function App() {
  const [subject, setSubject] = useState("TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73");
  const [phase, setPhase] = useState<Phase>("idle");
  const [invId, setInvId] = useState<string | null>(null);
  const [mode, setMode] = useState<string>("");
  const [states, setStates] = useState<string[]>([]);
  const [routing, setRouting] = useState<RoutingEntry[]>([]);
  const [liveClaims, setLiveClaims] = useState<Claim[]>([]);
  const [result, setResult] = useState<InvestigationResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [evidence, setEvidence] = useState<Evidence | null>(null);
  const [evLoading, setEvLoading] = useState(false);
  const [evError, setEvError] = useState<string | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [demos, setDemos] = useState<DemoCase[]>([]);
  const sourceRef = useRef<EventSource | null>(null);

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null));
    getDemoCases().then(setDemos).catch(() => setDemos([]));
    return () => sourceRef.current?.close();
  }, []);

  const reset = useCallback(() => {
    sourceRef.current?.close();
    sourceRef.current = null;
    setStates([]);
    setRouting([]);
    setLiveClaims([]);
    setResult(null);
    setError(null);
    setEvidence(null);
    setEvError(null);
  }, []);

  const start = useCallback(
    async (address: string) => {
      reset();
      setPhase("running");
      try {
        const started = await startInvestigation(address.trim());
        setInvId(started.investigation_id);
        setMode(started.mode);

        const source = new EventSource(started.stream);
        sourceRef.current = source;

        source.addEventListener("state", (event) => {
          const data = JSON.parse((event as MessageEvent).data);
          setStates((prev) => (prev[prev.length - 1] === data.state ? prev : [...prev, data.state]));
        });
        source.addEventListener("routing", (event) => {
          const data = JSON.parse((event as MessageEvent).data) as RoutingEntry;
          setRouting((prev) => [...prev, data]);
        });
        source.addEventListener("claim", (event) => {
          const data = JSON.parse((event as MessageEvent).data) as Claim;
          setLiveClaims((prev) => [...prev, data]);
        });
        source.addEventListener("done", async () => {
          source.close();
          sourceRef.current = null;
          try {
            const payload = await getResult(started.investigation_id);
            setResult(payload.result);
            setPhase(payload.result?.status === "failed" ? "error" : "done");
            if (!payload.result) setError("the investigation finished without a stored result");
          } catch (err) {
            setError(err instanceof Error ? err.message : String(err));
            setPhase("error");
          }
        });
        source.onerror = () => {
          if (source.readyState === EventSource.CLOSED) {
            setPhase((current) => (current === "running" ? "error" : current));
            setError((current) => current ?? "stream closed before the investigation finished");
          }
        };
      } catch (err) {
        setPhase("error");
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [reset],
  );

  const openEvidence = useCallback(
    async (evidenceId: string) => {
      if (!invId) return;
      setEvLoading(true);
      setEvError(null);
      setEvidence(null);
      try {
        setEvidence(await getEvidence(invId, evidenceId));
      } catch (err) {
        setEvError(err instanceof Error ? err.message : String(err));
      } finally {
        setEvLoading(false);
      }
    },
    [invId],
  );

  const entries = result?.routing_log ?? routing;
  const claims = result?.claims ?? liveClaims;
  const activeIndex = useMemo(() => {
    const last = states[states.length - 1];
    return last ? STATES.indexOf(last) : -1;
  }, [states]);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="mark" aria-hidden="true">AZ</span>
          <div>
            <h1>Azimuth</h1>
            <p>evidence-first on-chain investigation</p>
          </div>
        </div>
        <div className="topbar-right">
          <span className={`mode mode-${mode || health?.mode || "unknown"}`}>
            {(mode || health?.mode || "…").toUpperCase()}
          </span>
          <span className="muted small">
            Nexus Auto{mode === "replay" ? " · recorded routing" : " · live routing"}
          </span>
        </div>
      </header>

      <main>
        <section className="hero">
          <h2>Investigate a wallet</h2>
          <p className="lede">
            Azimuth queries public chain data, traces the largest outflows, scores the behaviour
            against a published rubric, and writes a report in which every fact cites a transaction.
          </p>
          <form
            className="input-row"
            onSubmit={(event) => {
              event.preventDefault();
              if (subject.trim()) void start(subject);
            }}
          >
            <input
              value={subject}
              onChange={(event) => setSubject(event.target.value)}
              placeholder="TRON address (T…)"
              spellCheck={false}
              aria-label="Address to investigate"
            />
            <button type="submit" disabled={phase === "running" || subject.trim().length < 10}>
              {phase === "running" ? "Investigating…" : "Investigate"}
            </button>
          </form>
          <div className="demos">
            {demos.map((demo) => (
              <button
                key={demo.id}
                className={`demo ${demo.available ? "" : "demo-off"}`}
                disabled={!demo.available || phase === "running"}
                title={demo.note}
                onClick={() => {
                  setSubject(demo.subject);
                  void start(demo.subject);
                }}
              >
                {demo.label}
                {!demo.available && <span className="demo-tag">2b</span>}
              </button>
            ))}
          </div>
        </section>

        {error && <div className="banner banner-error">{error}</div>}

        {(phase === "running" || states.length > 0) && (
          <ol className="progress">
            {STATES.map((state, index) => (
              <li
                key={state}
                className={
                  index < activeIndex ? "done" : index === activeIndex ? "active" : "pending"
                }
              >
                <span className="dot" />
                {state}
              </li>
            ))}
          </ol>
        )}

        {result && (
          <>
            <div className="result-grid">
              <div className="col">
                <VerdictCard
                  verdict={result.verdict}
                  address={result.subject.address}
                  chain={result.subject.chain}
                  createdAt={result.created_at}
                  status={result.status}
                />

                <section className="panel">
                  <h3>Summary</h3>
                  <p className="summary-text">{result.summary}</p>
                  <div className="metric-strip">
                    <span><b>{fmtMs(result.metrics.wall_clock_ms)}</b> wall clock</span>
                    <span><b>{result.metrics.llm_turns}</b> LLM turns</span>
                    <span><b>{result.metrics.tool_calls}</b> tool calls</span>
                    <span><b>{result.metrics.claims_kept}</b> claims</span>
                    <span><b>{result.metrics.claims_dropped}</b> dropped</span>
                  </div>
                  {result.validation.claims_dropped > 0 && (
                    <p className="validator-note">
                      The citation validator removed {result.validation.claims_dropped} claim
                      {result.validation.claims_dropped === 1 ? "" : "s"} before display
                      {Object.keys(result.validation.drop_reasons).length > 0 &&
                        ` (${Object.entries(result.validation.drop_reasons)
                          .map(([reason, count]) => `${reason} ×${count}`)
                          .join(", ")})`}
                      .
                    </p>
                  )}
                </section>

                <section className="panel">
                  <h3>Claims</h3>
                  <div className="claims">
                    {claims.map((claim) => (
                      <ClaimCard key={claim.claim_id} claim={claim} onEvidence={openEvidence} />
                    ))}
                    {claims.length === 0 && <p className="muted">no claim survived validation</p>}
                  </div>
                </section>
              </div>

              <div className="col">
                <CoverageBadges coverage={result.coverage} />

                <section className="panel">
                  <h3>Largest flows</h3>
                  <ul className="flows">
                    {result.flows.map((flow) => (
                      <li key={`${flow.tx_hash}-${flow.amount}`}>
                        <span className={`dir dir-${flow.direction}`}>
                          {flow.direction === "out" ? "→" : "←"}
                        </span>
                        <span className="amount mono">
                          {fmtAmount(flow.amount)} {flow.symbol}
                        </span>
                        <span className="muted mono">{shortAddr(flow.counterparty, 8, 6)}</span>
                        <a
                          className="tx-link mono"
                          href={explorerTx(result.subject.chain, flow.tx_hash)}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {flow.tx_hash.slice(0, 10)}…
                        </a>
                      </li>
                    ))}
                    {result.flows.length === 0 && <li className="muted">no transfers</li>}
                  </ul>
                </section>

                <section className="panel">
                  <h3>Activity ({result.timeline.symbol ?? "—"})</h3>
                  <div className="timeline">
                    {result.timeline.buckets.slice(-24).map((bucket) => {
                      const max = Math.max(
                        ...result.timeline.buckets.map((b) => Math.max(b.in, b.out)),
                        1,
                      );
                      return (
                        <div key={bucket.date} className="bar-group" title={`${bucket.date} · in ${bucket.in} · out ${bucket.out}`}>
                          <div className="bar bar-in" style={{ height: `${(bucket.in / max) * 100}%` }} />
                          <div className="bar bar-out" style={{ height: `${(bucket.out / max) * 100}%` }} />
                        </div>
                      );
                    })}
                    {result.timeline.buckets.length === 0 && <p className="muted">no activity</p>}
                  </div>
                  <p className="muted small">
                    {result.timeline.buckets.length} day{bucketSuffix(result.timeline.buckets.length)} with activity
                  </p>
                </section>

                <section className="panel">
                  <h3>Run notes</h3>
                  <ul className="notes">
                    {result.notes.map((note) => (
                      <li key={note}>{note}</li>
                    ))}
                    {result.warnings.map((warning) => (
                      <li key={warning} className="warn">{warning}</li>
                    ))}
                  </ul>
                  <p className="muted small">
                    {health?.prompt_version ? `prompt ${health.prompt_version} · ` : ""}
                    {result.metrics.models_served.join(" · ")}
                  </p>
                  <p className="muted small">started {fmtTime(result.created_at)}</p>
                </section>
              </div>
            </div>
          </>
        )}
      </main>

      <RoutingLog entries={entries} metrics={result?.metrics} live={phase === "running"} />

      <EvidenceDrawer
        evidence={evidence}
        loading={evLoading}
        error={evError}
        onClose={() => {
          setEvidence(null);
          setEvError(null);
        }}
      />
    </div>
  );
}

function bucketSuffix(count: number): string {
  return count === 1 ? "" : "s";
}
