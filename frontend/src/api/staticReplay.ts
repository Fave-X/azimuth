import type { DemoCase, Evidence, InvestigationResult } from "./types";

/**
 * Static replay mode: when the app is built with VITE_STATIC_REPLAY=1 it serves
 * recorded bundles from ./replay/ instead of calling the FastAPI backend. Used
 * by the GitHub Pages demo.
 */
export const STATIC_MODE = import.meta.env.VITE_STATIC_REPLAY === "1";

export type ReplayBundle = {
  subject: string;
  recorded_at: string;
  prompt_version: string;
  result: InvestigationResult;
  evidence: Evidence[];
};

export const STATIC_CASES: DemoCase[] = [
  {
    id: "tron-drain-2026-11",
    label: "TRON USDT drain, November 2026",
    subject: "TXPryvpXUqruHnx4hbgXrDYKN8wTkfMq73",
    chain: "tron",
    available: true,
    note: "recorded case: drain victim, elevated 40",
  },
  {
    id: "tron-collector-2026-11",
    label: "TRON drain collector",
    subject: "TJCY7r7shYmy3yWncGB9MvwWa8QS6du2C5",
    chain: "tron",
    available: true,
    note: "recorded case: collector, pivot target from Case 2A",
  },
  {
    id: "thorchain-2026-05",
    label: "THORChain nine-chain exploit (EVM leg)",
    subject: "0x82fc0d5150f3548027e971ec04c065f3c93154eb",
    chain: "ethereum",
    available: true,
    note: "recorded case: exploit proceeds, five chains checked",
  },
  {
    id: "thorchain-btc-leg",
    label: "THORChain exploit - BTC leg",
    subject: "bc1ql4u94klk265lnfur2ujk9p6uh52f2a8jhf6f37",
    chain: "bitcoin",
    available: true,
    note: "recorded case: Bitcoin leg",
  },
  {
    id: "tron-fee-wallet-2026-11",
    label: "TRON drain network fee wallet",
    subject: "TUYFAa8hHjeEW6bPqBJ4v3RjQR2uKM1Svk",
    chain: "tron",
    available: true,
    note: "recorded case: fee wallet, elevated 30",
  },
  {
    id: "benign-binance14",
    label: "Benign exchange hot wallet - Binance 14",
    subject: "0x28c6c06298d514db089934071355e5743bf21d60",
    chain: "ethereum",
    available: true,
    note: "recorded case: benign, low 0",
  },
  {
    id: "benign-bybit-tron",
    label: "Benign exchange hot wallet - Bybit (TRON)",
    subject: "TU4vEruvZwLLkSfV9bNw12EJTPvNr7Pvaa",
    chain: "tron",
    available: true,
    note: "recorded case: benign, low 0",
  },
];

let indexPromise: Promise<Record<string, string>> | null = null;

async function loadIndex(): Promise<Record<string, string>> {
  if (!indexPromise) {
    indexPromise = fetch("./replay/index.json").then((response) => {
      if (!response.ok) throw new Error("Static replay index is missing.");
      return response.json() as Promise<Record<string, string>>;
    });
  }
  return indexPromise;
}

export async function loadBundle(subject: string): Promise<ReplayBundle> {
  const index = await loadIndex();
  const file = index[subject] ?? index[subject.toLowerCase()];
  if (!file) {
    throw new Error(
      "No recorded investigation for this address in the static demo. Use one of the demo cases; " +
      "investigating an arbitrary address needs the hosted backend.",
    );
  }
  const response = await fetch(`./replay/${file}`);
  if (!response.ok) throw new Error("Recorded bundle could not be loaded.");
  return (await response.json()) as ReplayBundle;
}
