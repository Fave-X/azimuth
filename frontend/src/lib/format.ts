export const shortAddr = (value: string, head = 6, tail = 4): string =>
  value.length <= head + tail + 1 ? value : `${value.slice(0, head)}…${value.slice(-tail)}`;

export const fmtInt = (value: number): string => new Intl.NumberFormat("en-US").format(value);

export const fmtAmount = (value: number): string =>
  value >= 1000
    ? value.toLocaleString("en-US", { maximumFractionDigits: 2 })
    : Number(value.toPrecision(6)).toString();

export const fmtUsd = (value: number | null): string => {
  if (value === null || value === undefined) return "n/a";
  if (value === 0) return "$0";
  if (value < 0.01) return `$${value.toFixed(6)}`;
  if (value >= 1_000_000) return `$${(value / 1_000_000).toFixed(2)}M`;
  if (value >= 1_000) return `$${(value / 1_000).toFixed(1)}k`;
  return `$${value.toFixed(2)}`;
};

export const fmtCost = (value: number | null): string => {
  if (value === null || value === undefined) return "n/a";
  if (value === 0) return "$0.0000";
  if (value < 1) return `$${value.toFixed(4)}`;
  return fmtUsd(value);
};

export const fmtMs = (value: number): string =>
  value < 1000 ? `${value} ms` : `${(value / 1000).toFixed(2)} s`;

export const fmtTime = (iso: string): string => iso.replace("T", " ").slice(0, 19) + "Z";

export const fmtDateTimeParts = (iso: string | null | undefined): { date: string; time: string } => {
  if (!iso) return { date: "Unknown", time: "Unknown" };
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return {
      date: iso.length >= 10 ? iso.slice(0, 10) : "Unknown",
      time: iso.length >= 19 ? `${iso.slice(11, 19)} UTC` : "Unknown",
    };
  }
  const normalized = parsed.toISOString();
  return {
    date: normalized.slice(0, 10),
    time: `${normalized.slice(11, 19)} UTC`,
  };
};

export const fmtSignedAmount = (value: number): string => {
  if (value === 0) return "0";
  return `${value > 0 ? "+" : "−"}${fmtAmount(Math.abs(value))}`;
};

export const explorerName = (chain: string): string => {
  const names: Record<string, string> = {
    tron: "Tronscan",
    ethereum: "Etherscan",
    arbitrum: "Arbiscan",
    polygon: "Polygonscan",
    avalanche: "Snowtrace",
    optimism: "Optimism Explorer",
    base: "Basescan",
    bsc: "BscScan",
    bitcoin: "Mempool",
    solana: "Solscan",
    thorchain: "THORChain",
  };
  return names[chain.toLowerCase()] ?? "Explorer";
};

const EXPLORERS: Record<string, string> = {
  tron: "https://tronscan.org/#/transaction/{hash}",
  ethereum: "https://etherscan.io/tx/{hash}",
  bsc: "https://bscscan.com/tx/{hash}",
  base: "https://basescan.org/tx/{hash}",
  arbitrum: "https://arbiscan.io/tx/{hash}",
  optimism: "https://optimistic.etherscan.io/tx/{hash}",
  polygon: "https://polygonscan.com/tx/{hash}",
  avalanche: "https://snowtrace.io/tx/{hash}",
  bitcoin: "https://mempool.space/tx/{hash}",
  solana: "https://solscan.io/tx/{hash}",
  thorchain: "https://thorchain.net/tx/{hash}",
};

const ADDRESS_EXPLORERS: Record<string, string> = {
  tron: "https://tronscan.org/#/address/{addr}",
  ethereum: "https://etherscan.io/address/{addr}",
  bsc: "https://bscscan.com/address/{addr}",
  base: "https://basescan.org/address/{addr}",
  arbitrum: "https://arbiscan.io/address/{addr}",
  optimism: "https://optimistic.etherscan.io/address/{addr}",
  polygon: "https://polygonscan.com/address/{addr}",
  avalanche: "https://snowtrace.io/address/{addr}",
  bitcoin: "https://mempool.space/address/{addr}",
  solana: "https://solscan.io/account/{addr}",
  thorchain: "https://thorchain.net/address/{addr}",
};

export const explorerTx = (chain: string, hash: string): string =>
  (EXPLORERS[chain] ?? EXPLORERS.ethereum).replace("{hash}", hash);

export const explorerAddr = (chain: string, address: string): string =>
  (ADDRESS_EXPLORERS[chain] ?? ADDRESS_EXPLORERS.ethereum).replace("{addr}", address);

export const detectChain = (value: string): string => {
  const text = value.trim();
  if (/^(0x)?[a-fA-F0-9]{64}$/.test(text)) return "TX HASH";
  if (/^T[1-9A-HJ-NP-Za-km-z]{33}$/.test(text)) return "TRON";
  if (/^0x[a-fA-F0-9]{40}$/.test(text)) return "EVM";
  if (/^(bc1[a-z0-9]{8,}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})$/.test(text)) return "BTC";
  if (/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(text)) return "SOL";
  return "AUTO";
};

export const chainDisplay = (chain: string): string => {
  const names: Record<string, string> = {
    ethereum: "Ethereum",
    arbitrum: "Arbitrum",
    polygon: "Polygon",
    avalanche: "Avalanche",
    optimism: "Optimism",
    base: "Base",
    bsc: "BSC",
    doge: "DOGE",
    litecoin: "LTC",
    "bitcoin-cash": "BCH",
    xrp: "XRP",
    tron: "TRON",
    bitcoin: "Bitcoin",
    solana: "Solana",
    thorchain: "THORChain",
  };
  return names[chain.toLowerCase()] ?? chain;
};
