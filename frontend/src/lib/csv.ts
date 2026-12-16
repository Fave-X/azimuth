import type { TransferRow } from "../api/types";

const HEADERS = [
  "date_utc",
  "chain",
  "direction",
  "method",
  "amount",
  "symbol",
  "usd_value",
  "from",
  "to",
  "tx_hash",
  "explorer_url",
];

export function csvCell(value: unknown): string {
  const text = value === null || value === undefined ? "" : String(value);
  if (/[",\r\n]/.test(text)) {
    return `"${text.replace(/"/g, '""')}"`;
  }
  return text;
}

function utcIso(value: string | null | undefined): string {
  if (!value) return "";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function transfersToCsv(rows: TransferRow[]): string {
  const lines = [HEADERS.join(",")];
  for (const row of rows) {
    const values = [
      utcIso(row.timestamp),
      row.chain,
      row.direction,
      row.method ?? "",
      row.amount_exact ?? String(row.amount),
      row.symbol,
      row.usd_value === null || row.usd_value === undefined ? "" : String(row.usd_value),
      row.from_addr,
      row.to_addr,
      row.tx_hash,
      row.explorer_url || "",
    ];
    lines.push(values.map(csvCell).join(","));
  }
  return `${lines.join("\r\n")}\r\n`;
}

export function transferCsvFilename(subject: string): string {
  const slug = subject.replace(/[^a-zA-Z0-9]/g, "").slice(0, 12).toLowerCase() || "wallet";
  return `azimuth-${slug}-transfers.csv`;
}

export function downloadTransfersCsv(rows: TransferRow[], subject: string): void {
  const blob = new Blob([transfersToCsv(rows)], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = transferCsvFilename(subject);
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
