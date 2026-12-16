import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Breadcrumb, { type TrailEntry } from "./components/Breadcrumb";
import ClaimsPanel from "./components/ClaimsPanel";
import CoverageBadges from "./components/CoverageBadges";
import EvidenceDrawer from "./components/EvidenceDrawer";
import FlowGraph from "./components/FlowGraph";
import FollowUpBox from "./components/FollowUpBox";
import LiveTrace, { type TraceItem } from "./components/LiveTrace";
import NodePanel from "./components/NodePanel";
import RoutingLog from "./components/RoutingLog";
import Timeline from "./components/Timeline";
import TxCard from "./components/TxCard";
import VerdictCard from "./components/VerdictCard";
import { getDemoCases, getEvidence, getHealth, getResult, startInvestigation } from "./api/client";
import { STATIC_CASES, STATIC_MODE, loadBundle, type ReplayBundle } from "./api/staticReplay";
import type {
  Claim,
  DemoCase,
  Evidence,
  GraphNode,
  Health,
  InvestigationResult,
  RoutingEntry,
} from "./api/types";
import { detectChain, fmtMs, fmtTime, shortAddr } from "./lib/format";
import { downloadJson, downloadMarkdown } from "./lib/exportReport";

const STATES = ["INTAKE", "PREFETCH", "PLAN", "ACT", "OBSERVE", "DECIDE", "SYNTHESIZE", "VALIDATE"];

type Phase = "idle" | "running" | "done" | "error";

const TOOL_LABELS: Record<string, string> = {
  get_transfers: "transfers",
  get_balances: "balances",
  get_approvals: "approvals",
  get_transaction: "transaction",
  resolve_bridge: "Midgard actions",
  expand_address: "frontier",
  get_counterparties: "counterparties",
};

const PROVIDERS: Record<string, string> = {
  tron: "TronGrid",
  bitcoin: "Bitcoin",
  solana: "Solana",
  ethereum: "Etherscan",
  bsc: "Etherscan",
  base: "Etherscan",
  arbitrum: "Etherscan",
  optimism: "Etherscan",
  polygon: "Etherscan",
  avalanche: "Etherscan",
};

function toolLabel(tool: string): string {
  return TOOL_LABELS[tool] ?? tool;
}

function providerFor(args: Record<string, unknown> | undefined): string {
  if (!args) return "Azimuth";
  if (Array.isArray(args.chains)) return "EVM";
  const chain = typeof args.chain === "string" ? args.chain : "";
  if (chain && PROVIDERS[chain]) return PROVIDERS[chain];
  if (args.candidates) return "Tx lookup";
  return "Azimuth";
}

function detailFor(args: Record<string, unknown> | undefined): string {
  if (!args) return "";
  const parts: string[] = [];
  if (Array.isArray(args.chains)) {
    parts.push(args.chains.length <= 3 ? args.chains.join(", ") : `${args.chains.length} chains`);
  } else if (typeof args.chain === "string" && args.chain) {
    parts.push(args.chain);
  }
  if (typeof args.symbol === "string" && args.symbol) parts.push(args.symbol);
  if (typeof args.limit === "number") parts.push(`limit ${args.limit}`);
  if (typeof args.tx_hash === "string" && args.tx_hash) parts.push(shortAddr(args.tx_hash, 10, 6));
  if (typeof args.address === "string" && args.address) parts.push(shortAddr(args.address, 8, 6));
  return parts.join(" · ");
}

function metaFor(result: Record<string, unknown>): string {
  const parts: string[] = [];
  if (typeof result.count === "number") parts.push(`${result.count} rows`);
  if (typeof result.added === "number") parts.push(`${result.added} new`);
  if (typeof result.actions === "number") parts.push(`${result.actions} actions`);
  if (typeof result.chain === "string" && result.chain) parts.push(result.chain);
  if (Array.isArray(result.chains_checked) && result.chains_checked.length > 0) {
    parts.push(`${result.chains_checked.length} chains`);
  }
  if (Array.isArray(result.attempts) && result.attempts.length > 0) {
    parts.push(`tried ${result.attempts.join(", ")}`);
  }
  if (typeof result.error_kind === "string" && result.error_kind) parts.push(result.error_kind);
  return parts.join(" · ");
}

const shortModel = (model: string) => model.split("/").pop() ?? model;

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
  const [trace, setTrace] = useState<TraceItem[]>([]);
  const traceRef = useRef<TraceItem[]>([]);
  const traceSeq = useRef(0);
  const bundleRef = useRef<ReplayBundle | null>(null);
  const bundlesRef = useRef<Record<string, ReplayBundle>>({});
  const sourceRef = useRef<EventSource | null>(null);

  useEffect(() => {
    if (STATIC_MODE) {
      setDemos(STATIC_CASES);
      return undefined;
    }
    getHealth().then(setHealth).catch(() => setHealth(null));
    getDemoCases().then(setDemos).catch(() => setDemos([]));
    return () => sourceRef.current?.close();
  }, []);

  const addTrace = useCallback((item: Omit<TraceItem, "id">, replaceTool?: string) => {
    const base = replaceTool
      ? traceRef.current.filter((entry) => entry.tool !== replaceTool)
      : traceRef.current;
    const next = [...base, { ...item, id: ++traceSeq.current }];
    traceRef.current = next;
    setTrace(next);
  }, []);

  const resolveTrace = useCallback((tool: string, status: "ok" | "error", meta: string) => {
    const current = traceRef.current;
    for (let index = current.length - 1; index >= 0; index -= 1) {
      if (current[index].tool === tool && current[index].status === "running") {
        const next = [...current];
        next[index] = { ...next[index], status, meta };
        traceRef.current = next;
        setTrace(next);
        return;
      }
    }
    const next = [...current, {
      id: ++traceSeq.current, tool, title: `Azimuth · ${toolLabel(tool)}`, detail: "", status, meta,
    }];
    traceRef.current = next;
    setTrace(next);
  }, []);

  const reset = useCallback(() => {
    sourceRef.current?.close();
    sourceRef.current = null;
    traceRef.current = [];
    traceSeq.current = 0;
    bundleRef.current = null;
    setTrace([]);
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

      if (STATIC_MODE) {
        try {
          const bundle = await loadBundle(target);
          const staticId = `static-${target.slice(0, 12)}`;
          bundleRef.current = bundle;
          bundlesRef.current[staticId] = bundle;
          setInvId(staticId);
          setMode("replay");
          setRouting(bundle.result.routing_log ?? []);
          setResult(bundle.result);
          setPhase(bundle.result.status === "failed" ? "error" : "done");
          setTrail((prev) => prev.map((entry, index) =>
            index === prev.length - 1
              ? { ...entry, invId: staticId, result: bundle.result }
              : entry));
        } catch (err) {
          setPhase("error");
          setError(err instanceof Error ? err.message : String(err));
        }
        return;
      }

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
        source.addEventListener("state_detail", (event) => {
          const data = JSON.parse((event as MessageEvent).data);
          if (data.stage === "plan" && data.plan) {
            addTrace({
              tool: "state", title: "Plan",
              detail: `${data.plan.focus ?? "—"} · window ${data.plan.window_days ?? "—"}d`,
              status: "info", meta: `${(data.plan.hypotheses ?? []).length} hypotheses`,
            });
          } else if (data.stage === "query_gen" && data.queries) {
            addTrace({
              tool: "state", title: "Queries",
              detail: `${(data.queries.queries ?? []).length} planned`,
              status: "info",
            });
          } else if (data.stage === "observe" && data.verdict) {
            addTrace({
              tool: "state", title: "Verdict",
              detail: `${data.verdict.band} ${data.verdict.score} · ${data.verdict.confidence}`,
              status: "info",
            });
          }
        });
        source.addEventListener("tool_call", (event) => {
          const data = JSON.parse((event as MessageEvent).data);
          addTrace({
            tool: data.tool,
            title: `${providerFor(data.args)} · ${toolLabel(data.tool)}`,
            detail: detailFor(data.args),
            status: "running",
          });
        });
        source.addEventListener("tool_result", (event) => {
          const data = JSON.parse((event as MessageEvent).data);
          resolveTrace(data.tool, data.ok === false ? "error" : "ok", metaFor(data));
        });
        source.addEventListener("coverage", (event) => {
          const data = JSON.parse((event as MessageEvent).data);
          const checked = (data.chains_checked ?? []).length;
          const unavailable = (data.chains_unavailable ?? []).length;
          addTrace({
            tool: "coverage",
            title: "Coverage",
            detail: `${checked} checked · ${unavailable} unavailable`,
            status: data.degraded ? "error" : "info",
          }, "coverage");
        });
        source.addEventListener("routing", (event) => {
          const data = JSON.parse((event as MessageEvent).data) as RoutingEntry;
          setRouting((prev) => [...prev, data]);
          addTrace({
            tool: "nexus",
            title: `Nexus · ${data.task}`,
            detail: `${data.lane_requested} lane`,
            status: data.error ? "error" : "ok",
            meta: `${shortModel(data.model_served)} · ${data.latency_ms} ms`,
          });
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
    [addTrace, reset, resolveTrace],
  );

  const openEvidence = useCallback(
    async (evidenceId: string) => {
      if (!invId) return;
      if (STATIC_MODE) {
        const found = bundleRef.current?.evidence.find((item) => item.evidence_id === evidenceId) ?? null;
        setEvidence(found);
        setEvError(found ? null : "Evidence record not found in the recorded bundle.");
        return;
      }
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

  const closeEvidence = useCallback(() => {
    setEvidence(null);
    setEvError(null);
  }, []);

  const onFollowupRouting = useCallback((entry: RoutingEntry) => {
    setResult((prev) => (prev ? { ...prev, routing_log: [...prev.routing_log, entry] } : prev));
  }, []);

  const selectTrail = useCallback((entry: TrailEntry) => {
    if (!entry.result) return;
    if (STATIC_MODE && entry.invId) bundleRef.current = bundlesRef.current[entry.invId] ?? null;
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
  const isIdle = phase === "idle";
  const activeIndex = useMemo(() => {
    const last = states[states.length - 1];
    return last ? STATES.indexOf(last) : -1;
  }, [states]);

  const searchForm = (compact: boolean) => (
    <form
      className={compact ? "workspace-form" : "hero-form"}
      onSubmit={(event) => {
        event.preventDefault();
        if (subject.trim()) void start(subject);
      }}
    >
      <input
        value={subject}
        onChange={(event) => setSubject(event.target.value)}
        placeholder={compact ? "Address or 64-hex transaction hash" : "Address (T…, 0x…, bc1…) or 64-hex transaction hash"}
        spellCheck={false}
        aria-label="Address or transaction hash to investigate"
      />
      <span className={`chain-chip ${chainHint !== "—" ? "is-detected" : ""}`}>{chainHint}</span>
      <button
        type="submit"
        className="btn-primary"
        disabled={phase === "running" || subject.trim().length < 10}
      >
        {phase === "running" ? "Investigating…" : "Investigate"}
      </button>
    </form>
  );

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
          <span className={`mode mode-${STATIC_MODE ? "replay" : (mode || health?.mode || "unknown")}`}>
            {STATIC_MODE ? "STATIC DEMO" : (mode || health?.mode || "…").toUpperCase()}
          </span>
          <span className="muted small">
            {STATIC_MODE
              ? "recorded cases · no backend"
              : `Nexus Auto · ${mode === "replay" ? "recorded routing" : "live routing"}`}
          </span>
          <span
            className="prompt-tag"
            title={`Frozen prompt fingerprint: ${health?.prompt_fingerprint ?? result?.provenance?.prompt_fingerprint ?? "unknown"}`}
          >
            prompt {STATIC_MODE ? "v2" : (health?.prompt_version ?? "—")}
          </span>
        </div>
      </header>

      {!isIdle && (
        <div className="workspace-bar">
          {searchForm(true)}
          <Breadcrumb
            trail={trail}
            activeSubject={result?.subject.address ?? subject}
            onSelect={selectTrail}
          />
        </div>
      )}

      <main className={isIdle ? "idle" : ""}>
        {isIdle ? (
          <section className="hero">
            <h2>Investigate a wallet or transaction</h2>
            <p className="lede">
              {STATIC_MODE
                ? "Static demo: explore recorded investigations with their full reports, evidence, graph, and routing logs. Investigating an arbitrary address needs the hosted backend."
                : "Azimuth queries public chain data across TRON, EVM, Bitcoin and Solana, traces the largest outflows, scores the behaviour against a published rubric, and writes a report in which every fact cites a transaction."}
            </p>
            {searchForm(false)}
            <div className="demos">
              {demos.map((demo) => (
                <button
                  key={demo.id}
                  className={`demo ${demo.available ? "" : "demo-off"}`}
                  disabled={!demo.available}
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
        ) : (
          <>
            {error && <div className="banner banner-error">{error}</div>}

            {phase === "running" && (
              <div className="run-strip">
                <ol className="progress" aria-label="Investigation stages">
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
                <LiveTrace items={trace} live />
              </div>
            )}

            {phase !== "running" && trace.length > 0 && (
              <details className="trace-collapsed">
                <summary>Execution trace · {trace.length} steps</summary>
                <LiveTrace items={trace} />
              </details>
            )}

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
                      chain={result.tx?.chain ?? result.subject.chain}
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
                      <ClaimsPanel claims={claims} onEvidence={openEvidence} />
                    </section>

                    {invId && (STATIC_MODE ? (
                      <section className="panel">
                        <h3>Ask this investigation</h3>
                        <p className="muted small">
                          Follow-up Q&amp;A runs on the hosted backend. This static demo serves seven
                          recorded investigations with their full reports, evidence, graph, export,
                          and routing logs.
                        </p>
                      </section>
                    ) : (
                      <FollowUpBox
                        invId={invId}
                        onEvidence={openEvidence}
                        onRouting={onFollowupRouting}
                      />
                    ))}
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
                      <p className="muted small graph-caption">
                        Edge width scales with log(value). Click an edge for its evidence, or a node
                        to pivot into that address.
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
                        {result.metrics.models_served.map(shortModel).join(" · ")}
                      </p>
                      <p className="faint small mono">started {fmtTime(result.created_at)}</p>
                    </section>
                  </div>
                </div>
              </>
            )}
          </>
        )}
      </main>

      <RoutingLog entries={entries} metrics={result?.metrics} live={phase === "running"} />

      <EvidenceDrawer
        evidence={evidence}
        loading={evLoading}
        error={evError}
        onClose={closeEvidence}
      />
    </div>
  );
}
