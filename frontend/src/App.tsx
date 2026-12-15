import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Breadcrumb, { type TrailEntry } from "./components/Breadcrumb";
import CoverageBadges from "./components/CoverageBadges";
import ClaimCard from "./components/ClaimCard";
import EvidenceDrawer from "./components/EvidenceDrawer";
import FlowGraph from "./components/FlowGraph";
import FollowUpBox from "./components/FollowUpBox";
import NodePanel from "./components/NodePanel";
import RoutingLog from "./components/RoutingLog";
import Timeline from "./components/Timeline";
import TxCard from "./components/TxCard";
import VerdictCard from "./components/VerdictCard";
import { getDemoCases, getEvidence, getHealth, getResult, startInvestigation } from "./api/client";
import type {
  Claim,
  DemoCase,
  Evidence,
  GraphNode,
  Health,
  InvestigationResult,
  RoutingEntry,
} from "./api/types";
import { detectChain, fmtMs, fmtTime } from "./lib/format";
import { downloadJson, downloadMarkdown } from "./lib/exportReport";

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
  const [trail, setTrail] = useState<TrailEntry[]>([]);
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);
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
    setSelectedNode(null);
  }, []);

  const start = useCallback(
    async (address: string) => {
      const target = address.trim();
      reset();
      setPhase("running");
      setTrail((prev) => [...prev, {
        subject: target,
        label: target.length > 14 ? `${target.slice(0, 6)}…${target.slice(-4)}` : target,
        invId: null,
        result: null,
      }]);
      try {
        const started = await startInvestigation(target);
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
            setTrail((prev) => prev.map((entry, index) =>
              index === prev.length - 1
                ? { ...entry, invId: started.investigation_id, result: payload.result }
                : entry));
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

  const onFollowupRouting = useCallback((entry: RoutingEntry) => {
    setResult((prev) => (prev ? { ...prev, routing_log: [...prev.routing_log, entry] } : prev));
  }, []);

  const selectTrail = useCallback((entry: TrailEntry) => {
    if (!entry.result) return;
    setResult(entry.result);
    setInvId(entry.invId);
    setSubject(entry.subject);
    setPhase(entry.result.status === "failed" ? "error" : "done");
    setError(null);
    setSelectedNode(null);
  }, []);

  const entries = result?.routing_log ?? routing;
  const claims = result?.claims ?? liveClaims;
  const chainHint = useMemo(() => detectChain(subject), [subject]);
  const replay = (mode || health?.mode) === "replay";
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
          <h2>Investigate a wallet or transaction</h2>
          <p className="lede">
            Azimuth queries public chain data across TRON, EVM, Bitcoin and Solana, traces the
            largest outflows, scores the behaviour against a published rubric, and writes a report
            in which every fact cites a transaction.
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
              placeholder="Address (T…, 0x…, bc1…) or 64-hex transaction hash"
              spellCheck={false}
              aria-label="Address or transaction hash to investigate"
            />
            <span className="chain-chip">{chainHint}</span>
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
                {!demo.available && <span className="demo-tag">soon</span>}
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
                className={index < activeIndex ? "done" : index === activeIndex ? "active" : "pending"}
              >
                <span className="dot" />
                {state}
              </li>
            ))}
          </ol>
        )}

        <Breadcrumb
          trail={trail}
          activeSubject={result?.subject.address ?? subject}
          onSelect={selectTrail}
        />

        {result && (
          <>
            <div className="result-toolbar">
              <span className="muted small">
                {result.subject.kind === "tx" ? "transaction report" : "wallet report"}
                {" · "}
                {result.claims.length} claims
                {result.metrics.claims_dropped > 0 ? ` · ${result.metrics.claims_dropped} dropped` : ""}
              </span>
              <div className="toolbar-actions">
                <button className="ghost" onClick={() => downloadMarkdown(result)}>Export .md</button>
                <button className="ghost" onClick={() => downloadJson(result)}>Export .json</button>
              </div>
            </div>

            <div className="result-grid">
              <div className="col">
                <VerdictCard
                  verdict={result.verdict}
                  address={result.subject.address}
                  chain={result.subject.chain}
                  createdAt={result.created_at}
                  status={result.status}
                />

                {result.tx && (
                  <TxCard
                    tx={result.tx}
                    pivots={result.pivots}
                    onInvestigate={(address) => void start(address)}
                  />
                )}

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

                {invId && (
                  <FollowUpBox
                    invId={invId}
                    onEvidence={openEvidence}
                    onRouting={onFollowupRouting}
                  />
                )}
              </div>

              <div className="col">
                <CoverageBadges coverage={result.coverage} />

                <section className="panel">
                  <h3>Fund flow</h3>
                  <FlowGraph
                    nodes={result.graph.nodes}
                    edges={result.graph.edges}
                    onEvidence={openEvidence}
                    onNodeClick={setSelectedNode}
                  />
                  <p className="muted small">
                    Edge width scales with log(value); colour marks the asset. Click an edge for its
                    evidence, or a node to pivot into that address.
                  </p>
                </section>

                {selectedNode && (
                  <NodePanel
                    node={selectedNode}
                    replay={replay}
                    onClose={() => setSelectedNode(null)}
                    onInvestigate={(address) => {
                      setSelectedNode(null);
                      void start(address);
                    }}
                  />
                )}

                <section className="panel">
                  <h3>Activity</h3>
                  <Timeline
                    symbol={result.timeline.symbol}
                    basis={result.timeline.basis}
                    buckets={result.timeline.buckets}
                  />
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
                    {health?.prompt_version ? `prompt ${health.prompt_version}` : ""}
                    {health?.prompt_fingerprint ? ` (${health.prompt_fingerprint})` : ""}
                    {" · "}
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
