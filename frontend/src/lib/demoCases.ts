import type { DemoCase } from "../api/types";

export type CaseMeta = {
  title: string;
  subtitle: string;
  chainPill: string;
};

const META: Record<string, CaseMeta> = {
  "tron-drain-2026-11": {
    title: "TRON Drain Victim",
    subtitle: "Nov 2026 drain",
    chainPill: "TRON",
  },
  "thorchain-2026-05": {
    title: "THORChain Exploit (EVM Leg)",
    subtitle: "5 EVM chains + honest gaps",
    chainPill: "EVM",
  },
  "benign-binance14": {
    title: "Safe Exchange Wallet",
    subtitle: "Binance hot wallet",
    chainPill: "EVM",
  },
  "thorchain-btc-leg": {
    title: "THORChain BTC Leg",
    subtitle: "Bitcoin exploit leg",
    chainPill: "BTC",
  },
  "tron-collector-2026-11": {
    title: "TRON Drain Collector",
    subtitle: "Where funds landed",
    chainPill: "TRON",
  },
  "tron-fee-wallet-2026-11": {
    title: "TRON Fee Wallet",
    subtitle: "Network fee source",
    chainPill: "TRON",
  },
  "benign-bybit-tron": {
    title: "Safe Exchange (TRON)",
    subtitle: "Bybit hot wallet",
    chainPill: "TRON",
  },
};

const COLLECTOR_CASE: DemoCase = {
  id: "tron-collector-2026-11",
  label: "TRON drain collector",
  subject: "TJCY7r7shYmy3yWncGB9MvwWa8QS6du2C5",
  chain: "tron",
  available: true,
  note: "collector wallet, pivot target from the TRON drain case",
};

const PRIMARY_IDS = ["tron-drain-2026-11", "thorchain-2026-05", "benign-binance14"];

const CHAIN_PILLS: Record<string, string> = {
  tron: "TRON",
  ethereum: "EVM",
  bitcoin: "BTC",
  solana: "SOL",
};

export function caseMeta(demo: DemoCase): CaseMeta {
  return (
    META[demo.id] ?? {
      title: demo.label,
      subtitle: demo.note,
      chainPill: CHAIN_PILLS[demo.chain] ?? demo.chain.toUpperCase(),
    }
  );
}

export function prepareDemoCases(demos: DemoCase[]): { primary: DemoCase[]; more: DemoCase[] } {
  const all = [...demos];
  if (all.length > 0 && !all.some((demo) => demo.subject === COLLECTOR_CASE.subject)) {
    all.push(COLLECTOR_CASE);
  }
  const primary = PRIMARY_IDS
    .map((id) => all.find((demo) => demo.id === id))
    .filter((demo): demo is DemoCase => Boolean(demo));
  const primarySubjects = new Set(primary.map((demo) => demo.subject));
  const more = all.filter((demo) => !primarySubjects.has(demo.subject));
  return { primary, more };
}
