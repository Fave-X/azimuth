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
  return `$${value.toFixed(4)}`;
};

export const fmtMs = (value: number): string =>
  value < 1000 ? `${value} ms` : `${(value / 1000).toFixed(2)} s`;

export const fmtTime = (iso: string): string => iso.replace("T", " ").slice(0, 19) + "Z";

export const explorerTx = (chain: string, hash: string): string =>
  chain === "tron" ? `https://tronscan.org/#/transaction/${hash}` : `https://etherscan.io/tx/${hash}`;

export const explorerAddr = (chain: string, address: string): string =>
  chain === "tron" ? `https://tronscan.org/#/address/${address}` : `https://etherscan.io/address/${address}`;
