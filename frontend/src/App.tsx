import {
  Activity,
  AlertTriangle,
  ArrowDownLeft,
  ArrowLeft,
  ArrowLeftRight,
  ArrowRight,
  ArrowUpRight,
  Bell,
  BookOpen,
  ChevronDown,
  ExternalLink,
  FileText,
  History,
  Loader2,
  MessageCircle,
  Waypoints,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  addWatch,
  checkWatches,
  getDemoCases,
  getEvidence,
  getHealth,
  getResult,
  getWatchlist,
  markWatchAlertsRead,
  removeWatch,
  startInvestigation,
  testWatchPing,
} from "./api/client";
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
  TransferRow,
  WatchAlert,
  WatchedWallet,
} from "./api/types";
import AzimuthLogo from "./components/AzimuthLogo";
import Breadcrumb, { type TrailEntry } from "./components/Breadcrumb";
import ClaimsPanel from "./components/ClaimsPanel";
import EvidenceDrawer from "./components/EvidenceDrawer";
import FlowGraph from "./components/FlowGraph";
import FollowUpBox from "./components/FollowUpBox";
import KeyTransactionDetails from "./components/KeyTransactionDetails";
import LiveTrace, { type TraceItem } from "./components/LiveTrace";
import MethodologyModal from "./components/MethodologyModal";
import NodePanel from "./components/NodePanel";
import ReportHeader from "./components/ReportHeader";
import RoutingLog from "./components/RoutingLog";
import SearchBar from "./components/SearchBar";
import Timeline from "./components/Timeline";
import TokenSummaryTable, { type SelectedFlow } from "./components/TokenSummaryTable";
import TransactionLedger from "./components/TransactionLedger";
import TxCard from "./components/TxCard";
import WatchlistDrawer, { type AddWatchInput } from "./components/WatchlistDrawer";
import { downloadTransfersCsv } from "./lib/csv";
import { caseMeta, prepareDemoCases } from "./lib/demoCases";
import { downloadJson, downloadMarkdown } from "./lib/exportReport";
import { detectChain, explorerTx, fmtDateTimeParts, fmtTime, fmtUsd, shortAddr } from "./lib/format";
import { buildEvidenceTxMeta, buildLabelMap, summaryBullets } from "./lib/reportMeta";
import {
  loadLocalWatches,
  mergeLocalWatches,
  removeLocalWatch,
  upsertLocalWatch,
} from "./lib/watchLocal";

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

type RecentInvestigation = {
  inv_id: string;
  subject: string;
  chain: string;
  band: string;
  score: number;
  at: string;
};

const RECENT_KEY = "azimuth:recent";

function browserNotify(title: string, body: string, tag?: string): void {
  if (typeof Notification === "undefined" || Notification.permission !== "granted") return;
  try {
    new Notification(title, { body, tag });
  } catch {
    /* browser notifications can be unavailable in restricted contexts */
  }
}

function notifyWatchAlerts(alerts: WatchAlert[], watches: WatchedWallet[]): void {
  if (alerts.length === 0) return;
  const first = alerts[0];
  const watch = watches.find((item) => item.id === first.watch_id);
  const name = watch?.label || shortAddr(first.address, 6, 4);
  const title =
    alerts.length === 1
      ? `Azimuth alert: ${name}`
      : `Azimuth: ${alerts.length} new alerts for ${name}`;
  const direction = (first.direction || "tx").toUpperCase();
  const amount = [first.amount, first.symbol].filter(Boolean).join(" ");
  const usd = first.usd_value ? ` ($${first.usd_value})` : "";
  const counterparty = shortAddr(first.counterparty || "", 8, 6);
  browserNotify(
    title,
    `${direction} ${amount}${usd} · ${counterparty}`,
    `azimuth-watch-${first.id}`,
  );
}

function loadRecentInvestigations(): RecentInvestigation[] {
  try {
    const raw = window.localStorage.getItem(RECENT_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((item) => item && typeof item.inv_id === "string" && typeof item.subject === "string")
      .slice(0, 10) as RecentInvestigation[];
  } catch {
    return [];
  }
}

function extractInvIdFromLocation(): string | null {
  if (STATIC_MODE) {
    const match = window.location.hash.match(/^#\/i\/([^/?#]+)/);
    return match ? decodeURIComponent(match[1]) : null;
  }
  const match = window.location.pathname.match(/^\/i\/([^/]+)\/?$/);
  return match ? decodeURIComponent(match[1]) : null;
}

function staticSubjectForId(invId: string): string | null {
  const prefix = invId.startsWith("static-") ? invId.slice("static-".length) : invId;
  const match = STATIC_CASES.find(
    (item) => item.subject === invId || item.subject.slice(0, 12) === prefix,
  );
  return match?.subject ?? null;
}

function pathForInv(invId: string): string {
  const encoded = encodeURIComponent(invId);
  if (STATIC_MODE) {
    return `${window.location.pathname}${window.location.search}#/i/${encoded}`;
  }
  return `/i/${encoded}`;
}

function shareUrlForInv(invId: string): string {
  const encoded = encodeURIComponent(invId);
  if (STATIC_MODE) {
    return `${window.location.origin}${window.location.pathname}#/i/${encoded}`;
  }
  return `${window.location.origin}/i/${encoded}`;
}

function GitHubMark({ size = 16 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12" />
    </svg>
  );
}

function recentBandTone(band: string): string {
  if (band === "low") return "border-az-safe-border bg-az-safe-soft text-az-safe";
  if (band === "elevated") return "border-az-amber-border bg-az-amber-soft text-az-amber";
  return "border-az-coral-border bg-az-coral-soft text-az-coral";
}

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
  const [methodologyOpen, setMethodologyOpen] = useState(false);
  const [healthSlow, setHealthSlow] = useState(false);
  const [recent, setRecent] = useState<RecentInvestigation[]>(() => loadRecentInvestigations());
  const [filteredTransfers, setFilteredTransfers] = useState<TransferRow[]>([]);
  const [watchOpen, setWatchOpen] = useState(false);
  const [watches, setWatches] = useState<WatchedWallet[]>([]);
  const [watchAlerts, setWatchAlerts] = useState<WatchAlert[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [watchError, setWatchError] = useState<string | null>(null);
  const [watchNotice, setWatchNotice] = useState<string | null>(null);
  const [autoCheck, setAutoCheck] = useState(false);
  const [watchChecking, setWatchChecking] = useState(false);
  const [watchBusyAddress, setWatchBusyAddress] = useState<string | null>(null);
  const [notificationPermission, setNotificationPermission] = useState<
    NotificationPermission | "unsupported"
  >(() => {
    if (typeof Notification === "undefined") return "unsupported";
    return Notification.permission;
  });
  const watchCheckInFlightRef = useRef(false);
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
  const openPermalinkRef = useRef<
    (invId: string, mode?: "initial" | "push" | "replace" | "none") => void
  >(() => {});

  useEffect(() => {
    if (STATIC_MODE) {
      setDemos(STATIC_CASES);
      return undefined;
    }
    let cancelled = false;
    const slowTimer = window.setTimeout(() => {
      if (!cancelled) setHealthSlow(true);
    }, 2000);
    getHealth()
      .then((value) => {
        if (cancelled) return;
        window.clearTimeout(slowTimer);
        setHealthSlow(false);
        setHealth(value);
      })
      .catch(() => {
        if (cancelled) return;
        window.clearTimeout(slowTimer);
        setHealthSlow(false);
        setHealth(null);
      });
    getDemoCases()
      .then((cases) => {
        if (!cancelled) setDemos(cases);
      })
      .catch(() => {
        if (!cancelled) setDemos([]);
      });
    return () => {
      cancelled = true;
      window.clearTimeout(slowTimer);
      sourceRef.current?.close();
    };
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

  const pushHistoryState = useCallback((index: number, url?: string) => {
    const existing = window.history.state;
    const baseState = existing && typeof existing === "object" ? existing : {};
    window.history.pushState({ ...baseState, azimuth: true, index }, "", url);
  }, []);

  const replaceHistoryState = useCallback((index: number, url?: string) => {
    const existing = window.history.state;
    const baseState = existing && typeof existing === "object" ? existing : {};
    window.history.replaceState({ ...baseState, azimuth: true, index }, "", url);
  }, []);

  useEffect(() => {
    replaceHistoryState(0);
    const onPopState = (event: PopStateEvent) => {
      const state = event.state as { azimuth?: boolean; index?: number } | null;
      const index = typeof state?.index === "number" ? state.index : 0;
      const snapshot = pagesRef.current[index];
      if (!snapshot) {
        const invId = extractInvIdFromLocation();
        if (invId) openPermalinkRef.current(invId, "none");
        return;
      }
      historyIndexRef.current = index;
      setHistoryIndex(index);
      restoreSnapshot(snapshot);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [replaceHistoryState, restoreSnapshot]);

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

  const setUrlForInv = useCallback((invId: string) => {
    replaceHistoryState(historyIndexRef.current, pathForInv(invId));
  }, [replaceHistoryState]);

  const attachStream = useCallback(
    (invId: string, runId: number, streamUrl?: string) => {
      const source = new EventSource(streamUrl ?? `/api/investigations/${invId}/stream`);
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
          const payload = await getResult(invId);
          if (runId !== runSeq.current) return;
          setResult(payload.result);
          if (payload.result) {
            const resultSubject = payload.result.subject.address;
            setSubject((prev) => (prev.trim() ? prev : resultSubject));
            setTrail((prev) => {
              const entry = {
                subject: resultSubject,
                label: shortAddr(resultSubject, 6, 4),
                invId,
                result: payload.result,
              };
              if (prev.length === 0) return [entry];
              return prev.map((item, index) =>
                index === prev.length - 1
                  ? {
                      ...item,
                      subject: item.subject || entry.subject,
                      label: entry.subject ? entry.label : item.label,
                      invId,
                      result: payload.result,
                    }
                  : item,
              );
            });
          }
          setPhase(payload.result?.status === "failed" ? "error" : "done");
          if (!payload.result) setError("The investigation finished without a stored result.");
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
    },
    [addTrace, resolveTrace],
  );

  const start = useCallback(
    async (address: string, options?: { pushHistory?: boolean }) => {
      const target = address.trim();
      const shouldPush = options?.pushHistory !== false;
      const current = currentSnapshotRef.current;
      const currentIndex = historyIndexRef.current;
      const nextTrail = [
        ...(current?.trail ?? []),
        {
          subject: target,
          label: shortAddr(target, 6, 4),
          invId: null,
          result: null,
        },
      ];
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
      if (shouldPush) {
        if (current) pagesRef.current[currentIndex] = current;
        const nextIndex = currentIndex + 1;
        pagesRef.current = [...pagesRef.current.slice(0, nextIndex), nextSnapshot];
        historyIndexRef.current = nextIndex;
        setHistoryIndex(nextIndex);
        pushHistoryState(nextIndex);
      } else {
        pagesRef.current[currentIndex] = nextSnapshot;
      }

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
          setUrlForInv(staticId);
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
        setUrlForInv(started.investigation_id);
        attachStream(started.investigation_id, runId, started.stream);
      } catch (err) {
        if (runId !== runSeq.current) return;
        setPhase("error");
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [attachStream, pushHistoryState, reset, setUrlForInv],
  );

  const openPermalink = useCallback(
    async (
      invId: string,
      mode: "initial" | "push" | "replace" | "none" = "none",
      fallbackSubject?: string,
    ) => {
      if (mode === "push") {
        const current = currentSnapshotRef.current;
        const currentIndex = historyIndexRef.current;
        if (current) pagesRef.current[currentIndex] = current;
        const nextIndex = currentIndex + 1;
        pagesRef.current = [
          ...pagesRef.current.slice(0, nextIndex),
          {
            subject: "",
            inputValue: "",
            phase: "running",
            invId,
            mode: "",
            result: null,
            activeTab: "overview",
            trail: [],
            selectedFlow: null,
          },
        ];
        historyIndexRef.current = nextIndex;
        setHistoryIndex(nextIndex);
        pushHistoryState(nextIndex, pathForInv(invId));
      } else if (mode === "replace") {
        replaceHistoryState(historyIndexRef.current, pathForInv(invId));
      } else if (mode === "initial") {
        replaceHistoryState(historyIndexRef.current, pathForInv(invId));
      }

      const runId = reset();
      setInvId(invId);
      setPhase("running");
      setSubject("");
      setTrail([]);

      if (STATIC_MODE) {
        const subject = staticSubjectForId(invId);
        if (!subject) {
          if (runId !== runSeq.current) return;
          setPhase("error");
          setError("No recorded investigation found for this link.");
          return;
        }
        try {
          const bundle = await loadBundle(subject);
          if (runId !== runSeq.current) return;
          bundleRef.current = bundle;
          bundlesRef.current[invId] = bundle;
          const entry: TrailEntry = {
            subject,
            label: shortAddr(subject, 6, 4),
            invId,
            result: bundle.result,
          };
          const snapshot: HistorySnapshot = {
            subject,
            inputValue: subject,
            phase: bundle.result.status === "failed" ? "error" : "done",
            invId,
            mode: "replay",
            result: bundle.result,
            activeTab: "overview",
            trail: [entry],
            selectedFlow: null,
          };
          pagesRef.current[historyIndexRef.current] = snapshot;
          setSubject(subject);
          setMode("replay");
          setRouting(bundle.result.routing_log ?? []);
          setResult(bundle.result);
          setPhase(bundle.result.status === "failed" ? "error" : "done");
          setTrail([entry]);
        } catch (err) {
          if (runId !== runSeq.current) return;
          setPhase("error");
          setError(err instanceof Error ? err.message : String(err));
        }
        return;
      }

      try {
        const payload = await getResult(invId);
        if (runId !== runSeq.current) return;
        if (payload.result) {
          const r = payload.result;
          const subject = r.subject.address;
          const entry: TrailEntry = {
            subject,
            label: shortAddr(subject, 6, 4),
            invId,
            result: r,
          };
          const snapshot: HistorySnapshot = {
            subject,
            inputValue: subject,
            phase: r.status === "failed" ? "error" : "done",
            invId,
            mode: r.provenance?.mode ?? "live",
            result: r,
            activeTab: "overview",
            trail: [entry],
            selectedFlow: null,
          };
          pagesRef.current[historyIndexRef.current] = snapshot;
          setSubject(subject);
          setMode(r.provenance?.mode ?? "live");
          setResult(r);
          setPhase(r.status === "failed" ? "error" : "done");
          setTrail([entry]);
          return;
        }
        const entry: TrailEntry = {
          subject: "",
          label: invId.length > 12 ? `${invId.slice(0, 10)}…` : invId,
          invId,
          result: null,
        };
        setMode("live");
        setTrail([entry]);
        attachStream(invId, runId);
      } catch (err) {
        if (runId !== runSeq.current) return;
        const status = (err as Error & { status?: number }).status;
        if (status === 404 && fallbackSubject) {
          setError(null);
          void start(fallbackSubject, { pushHistory: false });
          return;
        }
        setPhase("error");
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [attachStream, pushHistoryState, replaceHistoryState, reset, start],
  );

  openPermalinkRef.current = openPermalink;

  useEffect(() => {
    const invId = extractInvIdFromLocation();
    if (!invId) return;
    openPermalinkRef.current(invId, "initial");
  }, []);

  const openEvidence = useCallback(
    async (evidenceId: string) => {
      if (!invId) return;
      const local = result?.evidence_index?.[evidenceId];
      if (
        local &&
        local.evidence_id &&
        local.kind &&
        local.chain &&
        local.summary &&
        local.payload_sha256 &&
        local.source_name &&
        local.source_url &&
        local.observed_at
      ) {
        setEvLoading(false);
        setEvError(null);
        setEvidence({
          evidence_id: local.evidence_id,
          kind: local.kind,
          chain: local.chain,
          subject: local.subject ?? result?.subject.address ?? "",
          tx_hash: local.tx_hash ?? null,
          block: local.block ?? null,
          observed_at: local.observed_at,
          source_name: local.source_name,
          source_url: local.source_url,
          query: local.query ?? {},
          payload_sha256: local.payload_sha256,
          summary: local.summary,
        });
        return;
      }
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
    [invId, result],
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
    pushHistoryState(nextIndex, entry.invId ? pathForInv(entry.invId) : undefined);
    restoreSnapshot(snapshot);
  }, [pushHistoryState, restoreSnapshot, trail, mode, activeTab]);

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

  useEffect(() => {
    if (!result || !invId || phase === "running" || result.status === "failed") return;
    const entry: RecentInvestigation = {
      inv_id: invId,
      subject: result.subject.address,
      chain: result.subject.chain,
      band: result.verdict.band,
      score: result.verdict.score,
      at: result.created_at || new Date().toISOString(),
    };
    setRecent((prev) => {
      const next = [entry, ...prev.filter((item) => item.inv_id !== invId)].slice(0, 10);
      try {
        window.localStorage.setItem(RECENT_KEY, JSON.stringify(next));
      } catch {
        /* localStorage can be unavailable in private contexts */
      }
      return next;
    });
  }, [result, invId, phase]);

  const clearRecent = useCallback(() => {
    setRecent([]);
    try {
      window.localStorage.removeItem(RECENT_KEY);
    } catch {
      /* ignore */
    }
  }, []);

  const openRecent = useCallback(
    (item: RecentInvestigation) => {
      if (STATIC_MODE) {
        setSubject(item.subject);
        void start(item.subject);
        return;
      }
      void openPermalink(item.inv_id, "push", item.subject);
    },
    [openPermalink, start],
  );

  const refreshWatchlist = useCallback(async (syncLocal = false): Promise<boolean> => {
    if (STATIC_MODE) return true;
    try {
      let data = await getWatchlist();
      if (syncLocal) {
        const local = loadLocalWatches();
        const known = new Set(data.watches.map((item) => item.address.toLowerCase()));
        let added = 0;
        for (const item of local) {
          if (known.has(item.address.toLowerCase())) continue;
          try {
            await addWatch(item.address, item.label, item.webhook_url);
            added += 1;
          } catch {
            /* keep the rest of the local mirror syncing */
          }
        }
        if (added > 0) data = await getWatchlist();
      }
      mergeLocalWatches(data.watches);
      setWatches(data.watches);
      setWatchAlerts(data.alerts);
      setUnreadCount(data.unread_count);
      setWatchError(null);
      return true;
    } catch (err) {
      setWatchError(err instanceof Error ? err.message : String(err));
      return false;
    }
  }, []);

  useEffect(() => {
    if (STATIC_MODE) return;
    void refreshWatchlist(false);
  }, [refreshWatchlist]);

  const openWatchlist = useCallback(() => {
    setWatchOpen(true);
    setWatchNotice(null);
    void refreshWatchlist(true);
  }, [refreshWatchlist]);

  const handleAddWatch = useCallback(
    async (input: AddWatchInput): Promise<boolean> => {
      if (STATIC_MODE) return false;
      setWatchError(null);
      try {
        const created = await addWatch(
          input.address.trim(),
          input.label.trim() || null,
          input.webhook_url.trim() || null,
        );
        upsertLocalWatch({
          address: created.address,
          label: created.label,
          webhook_url: created.webhook_url,
        });
        await refreshWatchlist(false);
        setWatchNotice(`Watching ${created.label || shortAddr(created.address, 6, 4)}.`);
        return true;
      } catch (err) {
        setWatchError(err instanceof Error ? err.message : String(err));
        return false;
      }
    },
    [refreshWatchlist],
  );

  const handleRemoveWatch = useCallback(
    async (watchId: string) => {
      if (STATIC_MODE) return;
      setWatchError(null);
      const target = watches.find((item) => item.id === watchId);
      try {
        await removeWatch(watchId);
        if (target) removeLocalWatch(target.address);
        await refreshWatchlist(false);
        setWatchNotice("Wallet removed from watchlist.");
      } catch (err) {
        setWatchError(err instanceof Error ? err.message : String(err));
      }
    },
    [refreshWatchlist, watches],
  );

  const handleCheckNow = useCallback(
    async (watchId?: string) => {
      if (STATIC_MODE || watchCheckInFlightRef.current) return;
      watchCheckInFlightRef.current = true;
      setWatchChecking(true);
      setWatchError(null);
      try {
        const data = await checkWatches(watchId);
        if (data.new_alerts.length > 0) {
          notifyWatchAlerts(data.new_alerts, watches);
          setWatchNotice(
            `${data.new_alerts.length} new alert${data.new_alerts.length === 1 ? "" : "s"} found.`,
          );
        } else {
          setWatchNotice(
            watchId ? "No new transfers for this wallet." : "No new transfers found.",
          );
        }
        await refreshWatchlist(false);
      } catch (err) {
        setWatchError(err instanceof Error ? err.message : String(err));
      } finally {
        watchCheckInFlightRef.current = false;
        setWatchChecking(false);
      }
    },
    [refreshWatchlist, watches],
  );

  useEffect(() => {
    if (STATIC_MODE || !autoCheck) return undefined;
    const timer = window.setInterval(() => {
      void handleCheckNow();
    }, 60000);
    return () => window.clearInterval(timer);
  }, [autoCheck, handleCheckNow]);

  const handleTestPing = useCallback(
    async (watchId: string) => {
      if (STATIC_MODE) return;
      setWatchError(null);
      try {
        const data = await testWatchPing(watchId);
        const target = watches.find((item) => item.id === watchId);
        const name = target?.label || shortAddr(target?.address ?? "", 6, 4);
        browserNotify(
          "[TEST ALERT] Azimuth Wallet Watch",
          `${name}: test ping${data.webhook_sent ? " sent to webhook" : ""}`,
          `azimuth-test-${data.alert.id}`,
        );
        await refreshWatchlist(false);
        setWatchNotice(
          data.webhook_sent
            ? "Test alert created and sent to your webhook."
            : "Test alert created.",
        );
      } catch (err) {
        setWatchError(err instanceof Error ? err.message : String(err));
      }
    },
    [refreshWatchlist, watches],
  );

  const handleMarkAlertsRead = useCallback(async () => {
    if (STATIC_MODE) return;
    setWatchError(null);
    try {
      await markWatchAlertsRead();
      await refreshWatchlist(false);
    } catch (err) {
      setWatchError(err instanceof Error ? err.message : String(err));
    }
  }, [refreshWatchlist]);

  const handleEnableNotifications = useCallback(async () => {
    if (typeof Notification === "undefined") {
      setNotificationPermission("unsupported");
      return;
    }
    try {
      const permission = await Notification.requestPermission();
      setNotificationPermission(permission);
      if (permission === "granted") {
        browserNotify(
          "Azimuth browser alerts enabled",
          "New wallet alerts and test pings will appear here.",
          "azimuth-alerts-enabled",
        );
      }
    } catch {
      setNotificationPermission("denied");
    }
  }, []);

  const handleWatchReport = useCallback(
    async (address: string) => {
      if (STATIC_MODE) {
        setWatchOpen(true);
        return;
      }
      if (watches.some((item) => item.address.toLowerCase() === address.toLowerCase())) {
        openWatchlist();
        return;
      }
      setWatchBusyAddress(address);
      setWatchError(null);
      try {
        const created = await addWatch(address, null, null);
        upsertLocalWatch({
          address: created.address,
          label: created.label,
          webhook_url: created.webhook_url,
        });
        await refreshWatchlist(false);
        setWatchNotice(`Watching ${shortAddr(created.address, 6, 4)}.`);
      } catch (err) {
        setWatchError(err instanceof Error ? err.message : String(err));
        setWatchOpen(true);
      } finally {
        setWatchBusyAddress(null);
      }
    },
    [openWatchlist, refreshWatchlist, watches],
  );

  const handleToggleAutoCheck = useCallback((value: boolean) => {
    setAutoCheck(value);
    if (value) {
      setWatchNotice("Auto-check enabled: polling every 60s while this tab is open.");
    }
  }, []);

  const handleWatchInvestigate = useCallback(
    (address: string) => {
      setWatchOpen(false);
      void start(address);
    },
    [start],
  );

  const shareUrl = invId
    ? shareUrlForInv(invId)
    : typeof window !== "undefined"
      ? window.location.href
      : "";

  const isWatched = result
    ? watches.some(
        (item) => item.address.toLowerCase() === result.subject.address.toLowerCase(),
      )
    : false;

  useEffect(() => {
    setFilteredTransfers(result?.transfers ?? []);
  }, [result]);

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
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-2 px-4 sm:gap-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-2 sm:gap-3">
            <AzimuthLogo size={36} className="shrink-0 rounded-xl shadow-sm" />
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
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={openWatchlist}
              aria-label="Open wallet watchlist"
              title="Wallet watchlist"
              className="relative inline-flex h-9 items-center gap-1.5 rounded-xl border border-az-hairline bg-white px-2.5 text-xs font-semibold text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink"
            >
              <Bell size={15} strokeWidth={1.5} />
              <span className="hidden sm:inline">Watchlist</span>
              {unreadCount > 0 && (
                <span className="ml-0.5 inline-flex min-w-[18px] items-center justify-center rounded-full border border-az-coral-border bg-az-coral-soft px-1.5 py-0.5 text-[10px] font-semibold leading-none text-az-coral tabular-nums">
                  {unreadCount > 99 ? "99+" : unreadCount}
                </span>
              )}
            </button>
            <button
              type="button"
              onClick={() => setMethodologyOpen(true)}
              aria-label="Open methodology and limitations"
              title="Methodology & limitations"
              className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-az-hairline bg-white px-2.5 text-xs font-semibold text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink"
            >
              <BookOpen size={15} strokeWidth={1.5} />
              <span className="hidden sm:inline">Methodology</span>
            </button>
            <a
              href="https://github.com/Fave-X/azimuth"
              target="_blank"
              rel="noreferrer"
              aria-label="View source on GitHub"
              title="View source on GitHub"
              className="grid h-9 w-9 place-items-center rounded-xl border border-az-hairline bg-white text-az-body transition-colors hover:border-az-hairline-strong hover:text-az-ink"
            >
              <GitHubMark size={16} />
            </a>
          </div>
        </div>
      </header>

      {healthSlow && !STATIC_MODE && (
        <div className="border-b border-az-amber-border bg-az-amber-soft">
          <div className="mx-auto flex max-w-6xl items-center gap-2 px-4 py-2.5 text-xs font-medium text-az-amber sm:px-6">
            <Loader2 size={14} strokeWidth={1.5} className="animate-spin" />
            Waking Render free-tier server… first visit can take ~25–35 seconds.
          </div>
        </div>
      )}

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

              {recent.length > 0 && (
                <div className="mx-auto mt-8 max-w-4xl text-left">
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <p className="inline-flex items-center gap-1.5 text-xs font-medium text-az-muted">
                      <History size={13} strokeWidth={1.5} />
                      Recent investigations
                    </p>
                    <button
                      type="button"
                      onClick={clearRecent}
                      className="text-xs font-medium text-az-muted underline-offset-2 transition-colors hover:text-az-ink hover:underline"
                    >
                      Clear
                    </button>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {recent.map((item) => (
                      <button
                        key={item.inv_id}
                        type="button"
                        onClick={() => openRecent(item)}
                        title={`Open ${item.subject}`}
                        className="inline-flex items-center gap-2 rounded-xl border border-az-hairline bg-white px-3 py-2 text-left text-xs transition-colors hover:border-az-indigo/30 hover:bg-az-indigo-soft"
                      >
                        <span className="font-mono text-az-ink">{shortAddr(item.subject, 6, 4)}</span>
                        <span className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${recentBandTone(item.band)}`}>
                          {item.band} {item.score}
                        </span>
                        <span className="font-mono text-[11px] text-az-muted tabular-nums">
                          {fmtDateTimeParts(item.at).date}
                        </span>
                      </button>
                    ))}
                  </div>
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
                    shareUrl={shareUrl}
                    watching={isWatched}
                    watchBusy={watchBusyAddress === result.subject.address}
                    onWatch={() => void handleWatchReport(result.subject.address)}
                    onExportMd={() => downloadMarkdown(result)}
                    onExportCsv={() =>
                      downloadTransfersCsv(filteredTransfers, result.subject.address)
                    }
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

                        <section aria-label="Executive summary">
                          <h2 className="text-sm font-semibold text-az-ink">Executive summary</h2>
                          <ul className="mt-2 space-y-2">
                            {summaryBullets(result.summary).map((bullet, index) => (
                              <li
                                key={`${index}-${bullet.slice(0, 24)}`}
                                className="flex gap-2.5 text-[15px] leading-7 text-az-body"
                              >
                                <span
                                  className="mt-[11px] h-1.5 w-1.5 shrink-0 rounded-full bg-az-indigo"
                                  aria-hidden="true"
                                />
                                <span>{bullet}</span>
                              </li>
                            ))}
                          </ul>
                          <KeyTransactionDetails
                            result={result}
                            onInvestigate={(address) => void start(address)}
                          />
                        </section>

                        <TransactionLedger
                          transfers={result.transfers}
                          fallbackFlows={result.flows}
                          subjectAddress={result.subject.address}
                          selectedFlow={selectedFlow}
                          onClearFlow={() => setSelectedFlow(null)}
                          onEvidence={openEvidence}
                          onInvestigate={(address) => void start(address)}
                          labels={counterpartyLabels}
                          onFilteredRowsChange={setFilteredTransfers}
                        />

                        <TokenSummaryTable
                          flows={result.fact_sheet?.flows ?? []}
                          selectedFlow={selectedFlow}
                          onSelectFlow={handleSelectFlow}
                        />

                        <section>
                          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                            <h3 className="text-base font-semibold text-az-ink">
                              Findings &amp; citations
                            </h3>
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
                            result={result}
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

      <RoutingLog
        entries={entries}
        metrics={result?.metrics}
        live={phase === "running"}
        promptVersion={promptVersion}
        promptFingerprint={promptFingerprint}
      />

      <EvidenceDrawer
        evidence={evidence}
        loading={evLoading}
        error={evError}
        onClose={closeEvidence}
      />

      <MethodologyModal
        open={methodologyOpen}
        onClose={() => setMethodologyOpen(false)}
        promptVersion={promptVersion}
        promptFingerprint={promptFingerprint}
      />

      <WatchlistDrawer
        open={watchOpen}
        onClose={() => setWatchOpen(false)}
        staticMode={STATIC_MODE}
        watches={watches}
        alerts={watchAlerts}
        unreadCount={unreadCount}
        error={watchError}
        notice={watchNotice}
        autoCheck={autoCheck}
        checking={watchChecking}
        notificationPermission={notificationPermission}
        onAdd={handleAddWatch}
        onRemove={handleRemoveWatch}
        onCheck={handleCheckNow}
        onTestPing={handleTestPing}
        onMarkRead={handleMarkAlertsRead}
        onInvestigate={handleWatchInvestigate}
        onToggleAutoCheck={handleToggleAutoCheck}
        onEnableNotifications={handleEnableNotifications}
      />
    </div>
  );
}
