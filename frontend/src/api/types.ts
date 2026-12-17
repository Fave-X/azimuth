export type Claim = {
  claim_id: string;
  text: string;
  claim_type: "fact" | "inference" | "assessment";
  evidence_ids: string[];
  confidence: "confirmed" | "probable" | "unverified" | "unable_to_assess";
  rubric_refs: string[];
};

export type RoutingEntry = {
  turn: number;
  task: string;
  lane_requested: string;
  model_served: string;
  prompt_fingerprint: string;
  tokens_in: number;
  tokens_out: number;
  tokens_cached: number | null;
  cache_status: string;
  latency_ms: number;
  ttft_ms: number | null;
  cost_usd_est: number | null;
  request_id: string | null;
  fallback: string | null;
  error: string | null;
  at: string;
};

export type Coverage = {
  chains_checked: string[];
  chains_attempted: string[];
  chains_unavailable: { chain: string; reason: string }[];
  truncated: { transfers?: boolean };
  degraded: boolean;
  notes: string[];
};

export type Signal = {
  id: string;
  label: string;
  weight: number;
  fired: boolean;
  detail: string;
  inputs?: Record<string, unknown>;
};

export type Verdict = {
  score: number;
  band: "low" | "elevated" | "high" | "critical";
  confidence: string;
  fired: Signal[];
  checked: Signal[];
  method: string;
};

export type Flow = {
  direction: "in" | "out" | "self";
  chain: string;
  symbol: string;
  amount: number;
  amount_text: string;
  usd_value: number | null;
  usd_basis: string;
  counterparty: string;
  at: string;
  tx_hash: string;
  evidence_id: string;
};

export type TransferRow = {
  chain: string;
  tx_hash: string;
  timestamp: string | null;
  direction: "in" | "out" | "self";
  symbol: string;
  contract: string | null;
  amount: number;
  amount_exact?: string;
  usd_value: number | null;
  usd_basis?: string;
  from_addr: string;
  to_addr: string;
  method: string | null;
  explorer_url: string;
  evidence_id: string;
  block?: number | null;
  counterparty_label?: string | null;
  counterparty_label_source?: string | null;
};

export type FactSheetFlow = {
  chain: string;
  symbol: string;
  contract: string | null;
  in: number;
  out: number;
  net: number;
  count_in: number;
  count_out: number;
  usd_in: number | null;
  usd_out: number | null;
  usd_net?: number | null;
  usd_basis?: string;
  balance_now: number | null;
  usd_balance_now?: number | null;
};

export type FactSheet = {
  flows?: FactSheetFlow[];
  labels?: {
    address?: string;
    chain?: string;
    label?: string;
    class?: string;
    source?: string;
  }[];
  largest_outflow?: Record<string, unknown> | null;
  top_inflows?: Record<string, unknown>[];
  [key: string]: unknown;
};

export type GraphNode = {
  id: string;
  address: string;
  hop: number;
  kind: string;
  label: string;
  label_class: string;
  label_source: string;
  chain: string;
};

export type GraphEdge = {
  from: string;
  to: string;
  symbol: string;
  chain: string;
  count: number;
  amount: number;
  usd_value: number | null;
  usd_basis: string;
  tx_hashes: string[];
  evidence_ids: string[];
};

export type TimelineBucket = {
  date: string;
  in: number;
  out: number;
  usd_in: number;
  usd_out: number;
  count: number;
};

export type TxInfo = {
  hash: string;
  chain: string;
  block: number | null;
  timestamp: string | null;
  success: boolean | null;
  method: string | null;
  from: string | null;
  to: string | null;
  value: number | null;
  symbol: string | null;
  explorer_url: string;
  evidence_id: string;
};

export type Pivot = {
  address: string;
  role: "sender" | "recipient";
  chain: string;
};

export type EvidenceIndexEntry = {
  evidence_id?: string;
  kind: string;
  chain: string;
  subject?: string;
  source_name?: string;
  source_url: string;
  observed_at?: string;
  tx_hash: string | null;
  block?: number | null;
  payload_sha256?: string;
  summary: string;
  query?: Record<string, unknown>;
};

export type Metrics = {
  wall_clock_ms: number;
  llm_turns: number;
  tool_calls: number;
  claims_total: number;
  claims_kept: number;
  claims_dropped: number;
  tokens_in: number;
  tokens_out: number;
  tokens_cached: number;
  cost_usd_est: number | null;
  cost_basis: string;
  models_served: string[];
};

export type InvestigationResult = {
  investigation_id: string;
  created_at: string;
  status: "done" | "partial" | "failed";
  provenance?: {
    mode?: string;
    measured?: string[];
    estimated?: string[];
    prompt_fingerprint?: string | null;
    recorded_at?: string;
    recorded_prompt_version?: string;
  };
  subject: { address: string; chain: string; kind: string };
  verdict: Verdict;
  summary: string;
  claims: Claim[];
  validation: {
    claims_total: number;
    claims_kept: number;
    claims_dropped: number;
    drop_reasons: Record<string, number>;
    dropped: { claim_id: string; reason: string; text: string }[];
  };
  flows: Flow[];
  transfers?: TransferRow[];
  fact_sheet?: FactSheet;
  graph: { nodes: GraphNode[]; edges: GraphEdge[] };
  timeline: { symbol: string | null; basis: string; buckets: TimelineBucket[] };
  tx: TxInfo | null;
  pivots: Pivot[];
  evidence_index: Record<string, EvidenceIndexEntry>;
  coverage: Coverage;
  routing_log: RoutingEntry[];
  metrics: Metrics;
  warnings: string[];
  notes: string[];
  steps: { seq: number; state: string; at: string }[];
  followups?: { question: string; answer: string; refused: boolean; at: string }[];
};

export type Evidence = {
  evidence_id: string;
  kind: string;
  chain: string;
  subject: string;
  tx_hash: string | null;
  block: number | null;
  observed_at: string;
  source_name: string;
  source_url: string;
  query: Record<string, unknown>;
  payload_sha256: string;
  summary: string;
};

export type FollowUpResponse = {
  investigation_id: string;
  answer: string;
  claims: Claim[];
  evidence_ids: string[];
  refused: boolean;
  refusal_reason: string | null;
  routing: RoutingEntry | null;
};

export type DemoCase = {
  id: string;
  label: string;
  subject: string;
  chain: string;
  available: boolean;
  note: string;
};

export type Health = {
  status: string;
  mode: string;
  adapters: { chain: string; ok: boolean; detail: string; capabilities: string[] }[];
  keys: Record<string, boolean>;
  lanes: { auto: string; fast: string };
  prompt_version: string;
  prompt_fingerprint: string;
  sanctions?: { available: boolean; fetched_at: string | null; counts: Record<string, number> };
};

export type WatchedWallet = {
  id: string;
  address: string;
  chain: string;
  label: string | null;
  webhook_url: string | null;
  last_tx_hash: string | null;
  last_tx_at: string | null;
  last_checked_at: string | null;
  created_at: string;
};

export type WatchAlert = {
  id: string;
  watch_id: string;
  address: string;
  chain: string;
  tx_hash: string;
  direction: string | null;
  symbol: string | null;
  amount: string | null;
  usd_value: string | null;
  counterparty: string | null;
  timestamp: string | null;
  explorer_url: string | null;
  seen: boolean;
  created_at: string;
};

export type WatchListResponse = {
  watches: WatchedWallet[];
  alerts: WatchAlert[];
  unread_count: number;
};

export type WatchCheckResponse = {
  checked: number;
  new_alerts: WatchAlert[];
};

export type WatchTestPingResponse = {
  ok: boolean;
  webhook_sent: boolean;
  alert: WatchAlert;
};
