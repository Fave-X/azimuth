import {
  Activity,
  AlertTriangle,
  ArrowDownLeft,
  ArrowLeft,
  ArrowLeftRight,
  ArrowRight,
  ArrowUpRight,
  ChevronDown,
  Download,
  ExternalLink,
  FileText,
  Info,
  Loader2,
  MessageCircle,
  Waypoints,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getDemoCases, getEvidence, getHealth, getResult, startInvestigation } from "./api/client";
import { STATIC_CASES, STATIC_MODE, loadBundle, type ReplayBundle } from "./api/staticReplay";
import type {
  Claim,
  DemoCase,
  Evidence,
  FactSheetFlow,
  GraphNode,
  Health,
  InvestigationResult,
  RoutingEntry,
} from "./api/types";
import Breadcrumb, { type TrailEntry } from "./components/Breadcrumb";
import ClaimsPanel from "./components/ClaimsPanel";
import EvidenceDrawer from "./components/EvidenceDrawer";
import FlowGraph from "./components/FlowGraph";
import FollowUpBox from "./components/FollowUpBox";
import LiveTrace, { type TraceItem } from "./components/LiveTrace";
import NodePanel from "./components/NodePanel";
import ReportHeader from "./components/ReportHeader";
import RoutingLog from "./components/RoutingLog";
import SearchBar from "./components/SearchBar";
import Timeline from "./components/Timeline";
import type { SelectedFlow } from "./components/TokenSummaryTable";
import TransactionLedger from "./components/TransactionLedger";
import TxCard from "./components/TxCard";
import { caseMeta, prepareDemoCases } from "./lib/demoCases";
import { downloadJson, downloadMarkdown } from "./lib/exportReport";
import { detectChain, explorerTx, fmtTime, fmtUsd, shortAddr } from "./lib/format";
import { buildEvidenceTxMeta, buildLabelMap } from "./lib/reportMeta";

const STATES = ["INTAKE", "PREFETCH", "PLAN", "ACT", "OBSERVE", "DECIDE", "SYNTHESIZE", "VALIDATE"];

const STATE_COPY: Record<string, string> = {
  INTAKE: "Reading the address or transaction",
  PREFETCH: "Checking public chain data",
  PLAN: "Planning where to look",
  ACT: "Following transfers across chains",
  OBSERVE: "Reviewing the evidence",
  DECIDE: "Deciding what to check next",
  SYNTHESIZE: "Writing the plain-English report",
  VALIDATE: "Checking every citation",
};

const RIBBON_STEPS = ["Paste address", "Scan chains", "Cited report"];

type Phase = "idle" | "running" | "done" | "error";
type TabId = "overview" | "flow" | "ask";

type HistorySnapshot = {
  subject: string;
  inputValue: string;
  phase: Phase;
  invId: string | null;
  mode: string;
  result: InvestigationResult | null;
  activeTab: TabId;
  trail: TrailEntry[];
  selectedFlow: SelectedFlow | null;
};

const TABS: { id: TabId; label: string; icon: typeof FileText }[] = [
  { id: "overview", label: "Overview & Proof", icon: FileText },
  { id: "flow", label: "Money Flow", icon: Waypoints },
  { id: "ask", label: "Ask a Question", icon: MessageCircle },
];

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
  const [demos, setDemos] = useState<DemoCase[]>(STATIC_MODE ? STATIC_CASES : []);
  const [trail, setTrail] = useState<TrailEntry[]>([]);
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);
  const [trace, setTrace] = useState<TraceItem[]>([]);
  const [activeTab, setActiveTab] = useState<TabId>("overview");
  const [traceOpen, setTraceOpen] = useState(true);
  const [selectedFlow, setSelectedFlow] = useState<SelectedFlow | null>(null);
  const traceRef = useRef<TraceItem[]>([]);
  const traceSeq = useRef(0);
  const bundleRef = useRef<ReplayBundle | null>(null);
  const bundlesRef = useRef<Record<string, ReplayBundle>>({});
  const sourceRef = useRef<EventSource | null>(null);
  const runSeq = useRef(0);
  const [historyIndex, setHistoryIndex] = useState(0);
  const historyIndexRef = useRef(0);
  const pagesRef = useRef<HistorySnapshot[]>([{
    subject: "",
    inputValue: "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73",
    phase: "idle",
    invId: null,
    mode: "",
    result: null,
    activeTab: "overview",
    trail: [],
    selectedFlow: null,
  }]);
  const currentSnapshotRef = useRef<HistorySnapshot>(pagesRef.current[0]);

  useEffect(() => {
    if (STATIC_MODE) {
      setDemos(STATIC_CASES);
      return undefined;
    }
    getHealth().then(setHealth).catch(() => setHealth(null));
    getDemoCases().then(setDemos).catch(() => setDemos([]));
    return () => sourceRef.current?.close();
  }, []);

  useEffect(() => {
    const investigatedSubject =
      phase === "idle"
        ? ""
        : result?.subject.address ?? trail[trail.length - 1]?.subject ?? subject;
    const snapshot: HistorySnapshot = {
      subject: investigatedSubject,
      inputValue: phase === "idle" ? subject : investigatedSubject,
      phase,
      invId,
      mode,
      result,
      activeTab,
      trail,
      selectedFlow,
    };
    currentSnapshotRef.current = snapshot;
    const index = historyIndexRef.current;
    if (pagesRef.current[index]) pagesRef.current[index] = snapshot;
  }, [subject, phase, invId, mode, result, activeTab, trail, selectedFlow]);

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
    const next = [
      ...current,
      {
        id: ++traceSeq.current,
        tool,
        title: `Azimuth · ${toolLabel(tool)}`,
        detail: "",
        status,
        meta,
      },
    ];
    traceRef.current = next;
    setTrace(next);
  }, []);

  const restoreSnapshot = useCallback((snapshot: HistorySnapshot) => {
    ++runSeq.current;
    sourceRef.current?.close();
    sourceRef.current = null;
    traceRef.current = [];
    traceSeq.current = 0;
    setTrace([]);
    setStates([]);
    setRouting([]);
    setLiveClaims([]);
    setError(null);
    setEvidence(null);
    setEvError(null);
    setEvLoading(false);
    setSelectedNode(null);
    setSubject(snapshot.inputValue || snapshot.subject);
    setInvId(snapshot.invId);
    setMode(snapshot.mode);
    setResult(snapshot.result);
    setActiveTab(snapshot.activeTab);
    setTrail(snapshot.trail);
    setSelectedFlow(snapshot.selectedFlow);
    setTraceOpen(true);
    if (STATIC_MODE && snapshot.invId) {
      bundleRef.current = bundlesRef.current[snapshot.invId] ?? null;
    } else {
      bundleRef.current = null;
    }
    if (snapshot.phase === "running" && !snapshot.result) {
      setPhase("error");
      setError("This investigation was interrupted by navigation. Start it again to see its result.");
    } else {
      setPhase(snapshot.phase);
    }
  }, []);

  useEffect(() => {
    const existing = window.history.state;
    const baseState = existing && typeof existing === "object" ? existing : {};
    window.history.replaceState({ ...baseState, azimuth: true, index: 0 }, "");
    const onPopState = (event: PopStateEvent) => {
      const state = event.state as { azimuth?: boolean; index?: number } | null;
      const index = typeof state?.index === "number" ? state.index : 0;
      const snapshot = pagesRef.current[index];
      if (!snapshot) return;
      historyIndexRef.current = index;
      setHistoryIndex(index);
      restoreSnapshot(snapshot);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [restoreSnapshot]);

  const reset = useCallback(() => {
    const runId = ++runSeq.current;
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
    setSelectedFlow(null);
    setActiveTab("overview");
    setTraceOpen(true);
    return runId;
  }, []);

  const start = useCallback(
    async (address: string) => {
      const target = address.trim();
      const current = currentSnapshotRef.current;
      const currentIndex = historyIndexRef.current;
      if (current) pagesRef.current[currentIndex] = current;
      const nextTrail = [
        ...(current?.trail ?? []),
        {
          subject: target,
          label: shortAddr(target, 6, 4),
          invId: null,
          result: null,
        },
      ];
      const nextIndex = currentIndex + 1;
      const nextSnapshot: HistorySnapshot = {
        subject: target,
        inputValue: target,
        phase: "running",
        invId: null,
        mode: "",
        result: null,
        activeTab: "overview",
        trail: nextTrail,
        selectedFlow: null,
      };
      pagesRef.current = [...pagesRef.current.slice(0, nextIndex), nextSnapshot];
      historyIndexRef.current = nextIndex;
      setHistoryIndex(nextIndex);
      const existing = window.history.state;
      const baseState = existing && typeof existing === "object" ? existing : {};
      window.history.pushState({ ...baseState, azimuth: true, index: nextIndex }, "");

      const runId = reset();
      setSubject(target);
      setPhase("running");
      setTrail(nextTrail);

      if (STATIC_MODE) {
        try {
          const bundle = await loadBundle(target);
          if (runId !== runSeq.current) return;
          const staticId = `static-${target.slice(0, 12)}`;
          bundleRef.current = bundle;
          bundlesRef.current[staticId] = bundle;
          setInvId(staticId);
          setMode("replay");
          setRouting(bundle.result.routing_log ?? []);
          setResult(bundle.result);
          setPhase(bundle.result.status === "failed" ? "error" : "done");
          setTrail((prev) =>
            prev.map((entry, index) =>
              index === prev.length - 1
                ? { ...entry, invId: staticId, result: bundle.result }
                : entry,
            ),
          );
        } catch (err) {
          if (runId !== runSeq.current) return;
          setPhase("error");
          setError(err instanceof Error ? err.message : String(err));
        }
        return;
      }

      try {
        const started = await startInvestigation(target);
        if (runId !== runSeq.current) return;
        setInvId(started.investigation_id);
        setMode(started.mode);

        const source = new EventSource(started.stream);
        sourceRef.current = source;

        source.addEventListener("state", (event) => {
          if (runId !== runSeq.current) return;
          const data = JSON.parse((event as MessageEvent).data);
          setStates((prev) => (prev[prev.length - 1] === data.state ? prev : [...prev, data.state]));
        });
        source.addEventListener("state_detail", (event) => {
          if (runId !== runSeq.current) return;
          const data = JSON.parse((event as MessageEvent).data);
          if (data.stage === "plan" && data.plan) {
            addTrace({
              tool: "state",
              title: "Plan",
              detail: `${data.plan.focus ?? "—"} · window ${data.plan.window_days ?? "—"}d`,
              status: "info",
              meta: `${(data.plan.hypotheses ?? []).length} hypotheses`,
            });
          } else if (data.stage === "query_gen" && data.queries) {
            addTrace({
              tool: "state",
              title: "Queries",
              detail: `${(data.queries.queries ?? []).length} planned`,
              status: "info",
            });
          } else if (data.stage === "observe" && data.verdict) {
            addTrace({
              tool: "state",
              title: "Verdict",
              detail: `${data.verdict.band} ${data.verdict.score} · ${data.verdict.confidence}`,
              status: "info",
            });
          }
        });
        source.addEventListener("tool_call", (event) => {
          if (runId !== runSeq.current) return;
          const data = JSON.parse((event as MessageEvent).data);
          addTrace({
            tool: data.tool,
            title: `${providerFor(data.args)} · ${toolLabel(data.tool)}`,
            detail: detailFor(data.args),
            status: "running",
          });
        });
        source.addEventListener("tool_result", (event) => {
          if (runId !== runSeq.current) return;
          const data = JSON.parse((event as MessageEvent).data);
          resolveTrace(data.tool, data.ok === false ? "error" : "ok", metaFor(data));
        });
        source.addEventListener("coverage", (event) => {
          if (runId !== runSeq.current) return;
          const data = JSON.parse((event as MessageEvent).data);
          const checked = (data.chains_checked ?? []).length;
          const unavailable = (data.chains_unavailable ?? []).length;
          addTrace(
            {
              tool: "coverage",
              title: "Coverage",
              detail: `${checked} checked · ${unavailable} unavailable`,
              status: data.degraded ? "error" : "info",
            },
            "coverage",
          );
        });
        source.addEventListener("routing", (event) => {
          if (runId !== runSeq.current) return;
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
          if (runId !== runSeq.current) return;
          const data = JSON.parse((event as MessageEvent).data) as Claim;
          setLiveClaims((prev) => [...prev, data]);
        });
        source.addEventListener("done", async () => {
          if (runId !== runSeq.current) return;
          source.close();
          sourceRef.current = null;
          try {
            const payload = await getResult(started.investigation_id);
            if (runId !== runSeq.current) return;
            setResult(payload.result);
            setPhase(payload.result?.status === "failed" ? "error" : "done");
            if (!payload.result) setError("The investigation finished without a stored result.");
            setTrail((prev) =>
              prev.map((entry, index) =>
                index === prev.length - 1
                  ? { ...entry, invId: started.investigation_id, result: payload.result }
                  : entry,
              ),
            );
          } catch (err) {
            if (runId !== runSeq.current) return;
            setError(err instanceof Error ? err.message : String(err));
            setPhase("error");
          }
        });
        source.onerror = () => {
          if (runId !== runSeq.current) return;
          if (source.readyState === EventSource.CLOSED) {
            setPhase((current) => (current === "running" ? "error" : current));
            setError((current) => current ?? "The stream closed before the investigation finished.");
          }
        };
      } catch (err) {
        if (runId !== runSeq.current) return;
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
        const found =
          bundleRef.current?.evidence.find((item) => item.evidence_id === evidenceId) ?? null;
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

  const selectTrail = useCallback((entry: TrailEntry, index: number) => {
    if (!entry.result) return;
    const current = currentSnapshotRef.current;
    if (
      current &&
      current.subject === entry.subject &&
      current.invId === entry.invId &&
      current.result === entry.result
    ) {
      setTrail((prev) => prev.slice(0, index + 1));
      return;
    }
    const currentIndex = historyIndexRef.current;
    if (current) pagesRef.current[currentIndex] = current;
    const newTrail = (current?.trail ?? trail).slice(0, index + 1);
    const nextIndex = currentIndex + 1;
    const snapshot: HistorySnapshot = {
      subject: entry.subject,
      inputValue: entry.subject,
      phase: entry.result.status === "failed" ? "error" : "done",
      invId: entry.invId,
      mode: current?.mode ?? mode,
      result: entry.result,
      activeTab: current?.activeTab ?? activeTab,
      trail: newTrail,
      selectedFlow: null,
    };
    pagesRef.current = [...pagesRef.current.slice(0, nextIndex), snapshot];
    historyIndexRef.current = nextIndex;
    setHistoryIndex(nextIndex);
    const existing = window.history.state;
    const baseState = existing && typeof existing === "object" ? existing : {};
    window.history.pushState({ ...baseState, azimuth: true, index: nextIndex }, "");
    restoreSnapshot(snapshot);
  }, [restoreSnapshot, trail, mode, activeTab]);

  const goBack = useCallback(() => {
    if (historyIndexRef.current <= 0) return;
    window.history.back();
  }, []);

  const backTarget = historyIndex > 0 ? pagesRef.current[historyIndex - 1] : null;
  const backLabel = backTarget
    ? backTarget.phase === "idle" || !backTarget.subject
      ? "Home"
      : shortAddr(backTarget.subject, 6, 4)
    : "";

  const handleSelectFlow = useCallback((flow: FactSheetFlow) => {
    setSelectedFlow((prev) =>
      prev &&
      prev.chain === flow.chain &&
      prev.symbol.toUpperCase() === flow.symbol.toUpperCase()
        ? null
        : { chain: flow.chain, symbol: flow.symbol },
    );
    setActiveTab("overview");
    window.setTimeout(() => {
      const element = document.getElementById("transaction-ledger");
      if (!element) return;
      const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({
        top: element.getBoundingClientRect().top + window.scrollY - 88,
        behavior: reduce ? "auto" : "smooth",
      });
    }, 60);
  }, []);

  const entries = result?.routing_log ?? routing;
  const claims = result?.claims ?? liveClaims;
  const evidenceTxMeta = useMemo(
    () => (result ? buildEvidenceTxMeta(result) : {}),
    [result],
  );
  const counterpartyLabels = useMemo(
    () => (result ? buildLabelMap(result) : {}),
    [result],
  );
  const chainHint = useMemo(() => detectChain(subject), [subject]);
  const isIdle = phase === "idle";
  const activeIndex = useMemo(() => {
    const last = states[states.length - 1];
    return last ? STATES.indexOf(last) : -1;
  }, [states]);
  const currentState = states[states.length - 1] ?? "INTAKE";
  const currentStateCopy = STATE_COPY[currentState] ?? "Starting the investigation";
  const progressPct = activeIndex >= 0 ? Math.round(((activeIndex + 1) / STATES.length) * 100) : 8;
  const subjectKind = detectChain(subject) === "TX HASH" ? "transaction" : "wallet";

  const effectiveMode = STATIC_MODE ? "replay" : mode || health?.mode || "live";
  const isReplay = effectiveMode === "replay";
  const promptVersionRaw =
    health?.prompt_version ?? result?.provenance?.recorded_prompt_version ?? "v2";
  const promptVersion = promptVersionRaw.startsWith("v") ? promptVersionRaw : `v${promptVersionRaw}`;
  const promptFingerprint =
    health?.prompt_fingerprint ?? result?.provenance?.prompt_fingerprint ?? "unavailable";

  const { primary: primaryCases, more: moreCases } = useMemo(
    () => prepareDemoCases(demos),
    [demos],
  );

  return (
    <div className="flex min-h-screen flex-col bg-az-canvas text-az-ink">
      <header className="sticky top-0 z-40 border-b border-az-hairline bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <span
              className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-az-indigo shadow-sm"
              aria-hidden="true"
            >
              <svg viewBox="0 0 32 32" className="h-5 w-5">
                <circle cx="16" cy="16" r="10" fill="none" stroke="#FFFFFF" strokeWidth="1.5" opacity="0.9" />
                <path d="M16 4.5 20.4 16 16 27.5 11.6 16Z" fill="#FFFFFF" />
                <circle cx="16" cy="16" r="2.1" fill="#4F46E5" />
              </svg>
            </span>
            <h1 className="truncate text-lg font-semibold tracking-tight text-az-ink">Azimuth</h1>
            <span
              title={
                isReplay
                  ? "Replay mode: recorded cases and recorded routing"
                  : "Live mode: public chain lookups and Fireworks Nexus inference"
              }
              className={[
                "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wide",
                isReplay
                  ? "border-az-amber-border bg-az-amber-soft text-az-amber"
                  : "border-az-safe-border bg-az-safe-soft text-az-safe",
              ].join(" ")}
            >
              <span className="h-1.5 w-1.5 rounded-full bg-current" />
              {isReplay ? "REPLAY" : "LIVE"}
            </span>
            <span
              title={`Prompt fingerprint: ${promptFingerprint}`}
              className="hidden cursor-default items-center gap-1 rounded-full border border-az-hairline bg-white px-2.5 py-1 font-mono text-[11px] text-az-muted sm:inline-flex"
            >
              <Info size={12} strokeWidth={1.5} />
              prompt {promptVersion}
            </span>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {result && (
              <button
                type="button"
                onClick={() => downloadMarkdown(result)}
                aria-label="Export report"
                className="inline-flex items-center gap-1.5 rounded-xl border border-az-hairline bg-white px-3 py-2 text-xs font-semibold text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink"
              >
                <Download size={14} strokeWidth={1.5} className="text-az-indigo" />
                <span className="hidden sm:inline">Export report</span>
              </button>
            )}
          </div>
        </div>
      </header>

      {isIdle ? (
        <main className="flex-1">
          <section className="border-b border-az-hairline bg-white">
            <div className="mx-auto max-w-5xl px-4 py-14 text-center sm:px-6 sm:py-20">
              <div className="hero-ribbon mx-auto inline-flex flex-wrap items-center justify-center gap-x-2 gap-y-2 rounded-full border border-az-hairline bg-az-subtle px-4 py-2.5 text-xs font-medium text-az-body shadow-[0_1px_2px_rgba(17,24,39,0.04)] sm:text-sm">
                {RIBBON_STEPS.map((step, index) => (
                  <span key={step} className="inline-flex items-center gap-2">
                    {index > 0 && (
                      <span className="flow-connector mx-1 hidden sm:inline-block" aria-hidden="true">
                        <span
                          className="flow-dot"
                          style={{ animationDelay: `${(index - 1) * 0.8}s` }}
                        />
                      </span>
                    )}
                    <span className="inline-flex items-center gap-2 whitespace-nowrap">
                      <span className="grid h-5 w-5 place-items-center rounded-full border border-az-hairline bg-white text-[10px] font-semibold text-az-indigo tabular-nums">
                        {index + 1}
                      </span>
                      {step}
                    </span>
                  </span>
                ))}
              </div>

              <h2 className="mx-auto mt-7 max-w-3xl text-balance text-3xl font-semibold tracking-tight text-az-ink sm:text-5xl">
                Trace any crypto wallet in seconds.
              </h2>
              <p className="mx-auto mt-4 max-w-2xl text-base leading-relaxed text-az-body sm:text-lg">
                Paste any wallet address or transaction hash. Azimuth checks public blockchains,
                follows the money, and writes a plain-English report backed by real proofs.
              </p>

              <div className="mx-auto mt-8 max-w-3xl text-left">
                <SearchBar
                  value={subject}
                  onChange={setSubject}
                  onSubmit={() => void start(subject)}
                  chainHint={chainHint}
                  running={false}
                />
              </div>

              {primaryCases.length > 0 && (
                <div className="mx-auto mt-10 max-w-4xl">
                  <p className="mb-3 text-xs font-medium text-az-muted">Start with a golden case</p>
                  <div className="grid gap-3 sm:grid-cols-3">
                    {primaryCases.map((demo) => {
                      const meta = caseMeta(demo);
                      return (
                        <button
                          key={demo.id}
                          type="button"
                          disabled={!demo.available}
                          title={demo.note}
                          onClick={() => {
                            setSubject(demo.subject);
                            void start(demo.subject);
                          }}
                          className="group flex flex-col rounded-2xl border border-az-hairline bg-white p-4 text-left transition-all hover:-translate-y-0.5 hover:border-az-indigo/40 hover:shadow-md disabled:opacity-50"
                        >
                          <span className="flex items-center justify-between gap-2">
                            <span className="rounded-md border border-az-indigo/15 bg-az-indigo-soft px-2 py-0.5 font-mono text-[10px] font-semibold tracking-wide text-az-indigo-tint">
                              {meta.chainPill}
                            </span>
                            <span className="grid h-7 w-7 place-items-center rounded-full border border-az-hairline bg-az-subtle text-az-muted transition-colors group-hover:border-az-indigo/20 group-hover:bg-az-indigo-soft group-hover:text-az-indigo">
                              <ArrowUpRight size={14} strokeWidth={1.5} />
                            </span>
                          </span>
                          <span className="mt-3 text-base font-semibold text-az-ink">{meta.title}</span>
                          <span className="mt-1 text-sm text-az-muted">{meta.subtitle}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {moreCases.length > 0 && (
                <div className="mx-auto mt-5 flex max-w-4xl flex-wrap items-center justify-center gap-2">
                  <span className="text-xs font-medium text-az-muted">More cases</span>
                  {moreCases.map((demo) => {
                    const meta = caseMeta(demo);
                    return (
                      <button
                        key={demo.id}
                        type="button"
                        disabled={!demo.available}
                        title={`${meta.title} · ${demo.note}`}
                        onClick={() => {
                          setSubject(demo.subject);
                          void start(demo.subject);
                        }}
                        className="inline-flex items-center gap-1.5 rounded-full border border-az-hairline bg-white px-3 py-1.5 text-xs font-medium text-az-body transition-colors hover:border-az-indigo/30 hover:bg-az-indigo-soft hover:text-az-indigo-tint disabled:opacity-50"
                      >
                        <span className="font-mono text-[10px] font-semibold text-az-indigo-tint">
                          {meta.chainPill}
                        </span>
                        {meta.title}
                      </button>
                    );
                  })}
                </div>
              )}

              {STATIC_MODE && (
                <p className="mx-auto mt-6 max-w-2xl text-xs leading-relaxed text-az-muted">
                  Static GitHub Pages demo: these seven cases are recorded investigations that run
                  fully in your browser. To investigate any address or ask follow-up questions, run
                  Azimuth locally with the backend.
                </p>
              )}
            </div>
          </section>
        </main>
      ) : (
        <>
          <div className="border-b border-az-hairline bg-white">
            <div className="mx-auto max-w-5xl px-4 py-4 sm:px-6">
              {backTarget && (
                <div className="mb-3">
                  <button
                    type="button"
                    onClick={goBack}
                    aria-label={`Back to ${backLabel}`}
                    className="inline-flex items-center gap-2 rounded-xl border border-az-indigo/20 bg-az-indigo-soft px-3.5 py-2 text-sm font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40"
                  >
                    <ArrowLeft size={16} strokeWidth={1.5} />
                    Back to {backLabel}
                  </button>
                </div>
              )}
              <SearchBar
                compact
                value={subject}
                onChange={setSubject}
                onSubmit={() => void start(subject)}
                chainHint={chainHint}
                running={phase === "running"}
              />
              <div className="mt-3">
                <Breadcrumb
                  trail={trail}
                  activeSubject={result?.subject.address ?? subject}
                  onSelect={selectTrail}
                />
              </div>
            </div>
          </div>

          <main className="flex-1">
            <div className="mx-auto w-full max-w-5xl space-y-5 px-4 py-6 sm:px-6 sm:py-8">
              {error && (
                <div className="flex items-start gap-3 rounded-2xl border border-az-coral-border bg-az-coral-soft p-4 text-sm text-az-coral">
                  <AlertTriangle size={17} strokeWidth={1.5} className="mt-0.5 shrink-0" />
                  <p className="leading-relaxed">{error}</p>
                </div>
              )}

              {phase === "running" && (
                <section className="mx-auto max-w-3xl rounded-2xl border border-az-hairline bg-white p-6 shadow-sm sm:p-8">
                  <div className="flex items-start gap-4">
                    <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl border border-az-indigo/15 bg-az-indigo-soft text-az-indigo">
                      <Loader2 size={21} strokeWidth={1.5} className="animate-spin" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-medium text-az-muted">Investigation in progress</p>
                      <h2 className="mt-1 text-xl font-semibold tracking-tight text-az-ink">
                        Investigating {subjectKind}
                      </h2>
                      <p className="mt-1 text-sm text-az-body">{currentStateCopy}</p>

                      <div className="mt-4 flex items-center justify-between gap-3 text-xs text-az-muted">
                        <span className="font-medium text-az-body">
                          Step {Math.max(activeIndex + 1, 1)} of {STATES.length}
                        </span>
                        <span className="font-mono text-[11px]">{currentState}</span>
                      </div>
                      <div
                        className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-az-subtle"
                        role="progressbar"
                        aria-label="Investigation progress"
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={progressPct}
                      >
                        <div
                          className="h-full rounded-full bg-az-indigo transition-[width] duration-500 ease-out"
                          style={{ width: `${progressPct}%` }}
                        />
                      </div>
                    </div>
                  </div>

                  <details
                    open={traceOpen}
                    onToggle={(event) => setTraceOpen(event.currentTarget.open)}
                    className="group mt-6 rounded-xl border border-az-hairline bg-az-subtle"
                  >
                    <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 text-sm font-semibold text-az-body">
                      <span className="inline-flex items-center gap-2">
                        <Activity size={15} strokeWidth={1.5} className="text-az-indigo" />
                        Live execution trace
                      </span>
                      <span className="inline-flex items-center gap-2 text-xs font-normal text-az-muted">
                        {trace.length} step{trace.length === 1 ? "" : "s"}
                        <ChevronDown size={15} strokeWidth={1.5} className="transition-transform group-open:rotate-180" />
                      </span>
                    </summary>
                    <div className="border-t border-az-hairline p-3">
                      <LiveTrace items={trace} live />
                    </div>
                  </details>
                </section>
              )}

              {result && (
                <article className="mx-auto w-full max-w-5xl overflow-hidden rounded-2xl border border-az-hairline bg-white shadow-sm">
                  <ReportHeader
                    result={result}
                    selectedFlow={selectedFlow}
                    onSelectFlow={handleSelectFlow}
                    onExportMd={() => downloadMarkdown(result)}
                    onExportJson={() => downloadJson(result)}
                  />

                  {result.tx && (
                    <div className="border-b border-az-hairline px-5 py-5 sm:px-7">
                      <TxCard
                        tx={result.tx}
                        pivots={result.pivots}
                        onInvestigate={(address) => void start(address)}
                      />
                    </div>
                  )}

                  <div
                    className="border-b border-az-hairline bg-az-subtle px-4 sm:px-6"
                    role="tablist"
                    aria-label="Report sections"
                  >
                    <div className="flex gap-1 overflow-x-auto">
                      {TABS.map((tab) => {
                        const Icon = tab.icon;
                        const active = activeTab === tab.id;
                        return (
                          <button
                            key={tab.id}
                            type="button"
                            role="tab"
                            aria-selected={active}
                            onClick={() => setActiveTab(tab.id)}
                            className={[
                              "relative inline-flex shrink-0 items-center gap-2 px-4 py-3.5 text-sm font-medium transition-colors",
                              active
                                ? "text-az-indigo-tint"
                                : "text-az-muted hover:text-az-ink",
                            ].join(" ")}
                          >
                            <Icon size={16} strokeWidth={1.5} />
                            {tab.label}
                            {active && (
                              <span className="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-az-indigo" />
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <div className="p-5 sm:p-7">
                    {activeTab === "overview" && (
                      <div className="space-y-5">
                        {result.validation.claims_dropped > 0 && (
                          <div className="flex items-start gap-3 rounded-xl border border-az-amber-border bg-az-amber-soft p-4 text-sm text-az-amber">
                            <AlertTriangle size={16} strokeWidth={1.5} className="mt-0.5 shrink-0" />
                            <div>
                              <p className="font-semibold">Validator note</p>
                              <p className="mt-0.5 leading-relaxed text-az-body">
                                The citation validator removed {result.validation.claims_dropped} claim
                                {result.validation.claims_dropped === 1 ? "" : "s"} before display
                                {Object.keys(result.validation.drop_reasons).length > 0 &&
                                  ` (${Object.entries(result.validation.drop_reasons)
                                    .map(([reason, count]) => `${reason} ×${count}`)
                                    .join(", ")})`}
                                .
                              </p>
                            </div>
                          </div>
                        )}

                        <TransactionLedger
                          transfers={result.transfers}
                          fallbackFlows={result.flows}
                          subjectAddress={result.subject.address}
                          selectedFlow={selectedFlow}
                          onClearFlow={() => setSelectedFlow(null)}
                          onEvidence={openEvidence}
                          onInvestigate={(address) => void start(address)}
                          labels={counterpartyLabels}
                        />

                        <section>
                          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                            <h3 className="text-base font-semibold text-az-ink">Findings</h3>
                            <span className="text-xs text-az-muted">
                              {claims.length} cited finding{claims.length === 1 ? "" : "s"}
                            </span>
                          </div>
                          <ClaimsPanel
                            claims={claims}
                            onEvidence={openEvidence}
                            txMeta={evidenceTxMeta}
                          />
                        </section>

                        <details className="group rounded-xl border border-az-hairline bg-white">
                          <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3.5 text-sm font-semibold text-az-body">
                            <span>Run notes &amp; provenance</span>
                            <ChevronDown
                              size={16}
                              strokeWidth={1.5}
                              className="text-az-muted transition-transform group-open:rotate-180"
                            />
                          </summary>
                          <div className="space-y-4 border-t border-az-hairline px-4 py-4">
                            {(result.notes.length > 0 || result.warnings.length > 0) && (
                              <div>
                                <h4 className="text-xs font-semibold text-az-muted">Notes</h4>
                                <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-az-body">
                                  {result.notes.map((note) => (
                                    <li key={note}>{note}</li>
                                  ))}
                                  {result.warnings.map((warning) => (
                                    <li key={warning} className="text-az-amber">
                                      {warning}
                                    </li>
                                  ))}
                                </ul>
                              </div>
                            )}

                            <div className="space-y-1 text-xs text-az-muted">
                              <p>
                                Prompt {promptVersion} ({promptFingerprint}) ·{" "}
                                {result.metrics.models_served.map(shortModel).join(" · ")}
                              </p>
                              <p className="font-mono">Started {fmtTime(result.created_at)}</p>
                            </div>

                            {trace.length > 0 && (
                              <details className="rounded-lg border border-az-hairline bg-az-subtle">
                                <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3 py-2.5 text-xs font-semibold text-az-body">
                                  <span>Execution trace · {trace.length} steps</span>
                                  <ChevronDown
                                    size={14}
                                    strokeWidth={1.5}
                                    className="text-az-muted transition-transform group-open:rotate-180"
                                  />
                                </summary>
                                <div className="border-t border-az-hairline p-3">
                                  <LiveTrace items={trace} />
                                </div>
                              </details>
                            )}
                          </div>
                        </details>
                      </div>
                    )}

                    {activeTab === "flow" && (
                      <div className="space-y-8">
                        <section>
                          <div className="mb-3 flex items-center gap-2">
                            <Waypoints size={17} strokeWidth={1.5} className="text-az-indigo" />
                            <h3 className="text-base font-semibold text-az-ink">Money flow</h3>
                          </div>
                          <div className="relative">
                            <FlowGraph
                              nodes={result.graph.nodes}
                              edges={result.graph.edges}
                              onEvidence={openEvidence}
                              onNodeClick={setSelectedNode}
                            />
                            {selectedNode && (
                              <NodePanel
                                node={selectedNode}
                                replay={isReplay}
                                onClose={() => setSelectedNode(null)}
                                onInvestigate={(address) => {
                                  setSelectedNode(null);
                                  void start(address);
                                }}
                              />
                            )}
                          </div>
                          <p className="mt-2 text-xs text-az-muted">
                            Click a flow line to view its proof, or click a wallet to see details and
                            investigate it.
                          </p>
                        </section>

                        <section>
                          <div className="mb-3 flex items-center gap-2">
                            <Activity size={17} strokeWidth={1.5} className="text-az-indigo" />
                            <h3 className="text-base font-semibold text-az-ink">Activity over time</h3>
                          </div>
                          <Timeline
                            symbol={result.timeline.symbol}
                            basis={result.timeline.basis}
                            buckets={result.timeline.buckets}
                          />
                        </section>

                        <section>
                          <div className="mb-3 flex items-center gap-2">
                            <ArrowLeftRight size={17} strokeWidth={1.5} className="text-az-indigo" />
                            <h3 className="text-base font-semibold text-az-ink">Largest flows</h3>
                          </div>
                          {result.flows.length === 0 ? (
                            <p className="rounded-xl border border-az-hairline bg-az-subtle p-4 text-sm text-az-muted">
                              No transfers recorded in the queried window.
                            </p>
                          ) : (
                            <div className="space-y-2.5">
                              {result.flows.map((flow, index) => {
                                const inbound = flow.direction === "in";
                                const outbound = flow.direction === "out";
                                const FlowIcon = inbound ? ArrowDownLeft : ArrowUpRight;
                                const tone = inbound
                                  ? {
                                      icon: "border-az-safe-border bg-az-safe-soft text-az-safe",
                                      badge: "border-az-safe-border bg-az-safe-soft text-az-safe",
                                      label: "Inbound",
                                    }
                                  : outbound
                                    ? {
                                        icon: "border-az-coral-border bg-az-coral-soft text-az-coral",
                                        badge: "border-az-coral-border bg-az-coral-soft text-az-coral",
                                        label: "Outbound",
                                      }
                                    : {
                                        icon: "border-az-hairline bg-white text-az-muted",
                                        badge: "border-az-hairline bg-white text-az-muted",
                                        label: "Self",
                                      };
                                return (
                                  <div
                                    key={`${flow.tx_hash}-${index}`}
                                    className="flex flex-col gap-3 rounded-xl border border-az-hairline bg-az-subtle p-4 sm:flex-row sm:items-center sm:justify-between"
                                  >
                                    <div className="flex min-w-0 items-start gap-3">
                                      <span
                                        className={`grid h-9 w-9 shrink-0 place-items-center rounded-xl border ${tone.icon}`}
                                      >
                                        <FlowIcon size={16} strokeWidth={1.5} />
                                      </span>
                                      <div className="min-w-0">
                                        <div className="flex flex-wrap items-center gap-2">
                                          <span
                                            className={`rounded-md border px-1.5 py-0.5 text-[11px] font-semibold ${tone.badge}`}
                                          >
                                            {tone.label}
                                          </span>
                                          <span className="font-mono text-sm font-semibold text-az-ink tabular-nums">
                                            {flow.amount_text} {flow.symbol}
                                          </span>
                                          <span className="font-mono text-xs text-az-muted tabular-nums">
                                            {flow.usd_value !== null ? fmtUsd(flow.usd_value) : "USD n/a"}
                                          </span>
                                        </div>
                                        <p className="mt-1 break-all text-xs text-az-muted">
                                          Counterparty{" "}
                                          <span className="font-mono text-az-body">
                                            {shortAddr(flow.counterparty, 8, 6)}
                                          </span>{" "}
                                          · {fmtTime(flow.at)}
                                        </p>
                                      </div>
                                    </div>

                                    <div className="flex shrink-0 flex-wrap items-center gap-2 sm:justify-end">
                                      <a
                                        href={explorerTx(flow.chain || result.subject.chain, flow.tx_hash)}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="inline-flex items-center gap-1 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 font-mono text-[11px] text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink"
                                      >
                                        Tx {shortAddr(flow.tx_hash, 8, 6)}
                                        <ExternalLink size={12} strokeWidth={1.5} />
                                      </a>
                                      <button
                                        type="button"
                                        onClick={() => openEvidence(flow.evidence_id)}
                                        className="inline-flex items-center gap-1 rounded-lg border border-az-indigo/15 bg-white px-2.5 py-1.5 text-xs font-semibold text-az-indigo-tint transition-colors hover:border-az-indigo/40 hover:bg-az-indigo-soft"
                                      >
                                        View proof
                                        <ArrowRight size={13} strokeWidth={1.5} />
                                      </button>
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          )}
                        </section>
                      </div>
                    )}

                    {activeTab === "ask" && (
                      <>
                        {invId && !STATIC_MODE ? (
                          <FollowUpBox
                            invId={invId}
                            onEvidence={openEvidence}
                            onRouting={onFollowupRouting}
                          />
                        ) : (
                          <div className="flex gap-3 rounded-xl border border-az-hairline bg-az-subtle p-5">
                            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-az-indigo/15 bg-az-indigo-soft text-az-indigo">
                              <MessageCircle size={18} strokeWidth={1.5} />
                            </span>
                            <div>
                              <h3 className="text-base font-semibold text-az-ink">
                                {STATIC_MODE
                                  ? "Follow-up Q&A needs the live backend"
                                  : "Follow-up Q&A is not available yet"}
                              </h3>
                              <p className="mt-1 text-sm leading-relaxed text-az-body">
                                {STATIC_MODE
                                  ? "This static demo serves seven recorded investigations with their reports, evidence, graph, exports, and routing logs. To ask evidence-scoped questions, run Azimuth locally with the backend."
                                  : "Start an investigation to ask questions about its stored evidence."}
                              </p>
                            </div>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </article>
              )}
            </div>
          </main>
        </>
      )}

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
