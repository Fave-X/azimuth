import type { EvidenceIndexEntry, InvestigationResult } from "../api/types";
import { explorerAddr, explorerTx, fmtAmount, fmtMs, fmtTime, fmtUsd, shortAddr } from "./format";

const cell = (value: string): string => value.replace(/\|/g, "\\|").replace(/\n/g, " ");

function evidenceLink(id: string, index: Record<string, EvidenceIndexEntry>,
                      fallbackChain: string, subject: string): string {
  const entry = index[id];
  const url = entry?.kind === "account" && entry.chain
    ? explorerAddr(entry.chain, subject)
    : entry?.source_url || (entry?.tx_hash ? explorerTx(entry.chain || fallbackChain, entry.tx_hash) : "");
  return url ? `[${id}](${url})` : `[${id}]`;
}

/** Deterministic Markdown report built only from the stored result. No network, no model. */
export function toMarkdown(result: InvestigationResult): string {
  const index = result.evidence_index ?? {};
  const lines: string[] = [];
  const chain = result.subject.chain;

  lines.push(`# Azimuth investigation report`);
  lines.push("");
  lines.push(`- **Subject:** \`${result.subject.address}\``);
  lines.push(`- **Chain:** ${chain}`);
  lines.push(`- **Status:** ${result.status}`);
  lines.push(`- **Generated:** ${result.created_at}`);
  lines.push("");

  lines.push("## Verdict");
  lines.push("");
  lines.push(`- **Band:** ${result.verdict.band}`);
  lines.push(`- **Score:** ${result.verdict.score} / 100`);
  lines.push(`- **Confidence:** ${result.verdict.confidence}`);
  if (result.verdict.fired.length > 0) {
    lines.push("");
    lines.push("Fired rubric signals:");
    for (const signal of result.verdict.fired) {
      const inputs = JSON.stringify(signal.inputs ?? {});
      lines.push(`- **${signal.id}** (+${signal.weight}) ${signal.label} — ${signal.detail} \`inputs=${inputs}\``);
    }
  } else {
    lines.push("");
    lines.push("Fired rubric signals: none.");
  }
  lines.push("");
  lines.push(`_${result.verdict.method}_`);
  lines.push("");

  lines.push("## Executive summary");
  lines.push("");
  lines.push(result.summary || "(no summary)");
  lines.push("");

  if (result.tx) {
    const tx = result.tx;
    lines.push("## Transaction");
    lines.push("");
    lines.push(`- **Hash:** [\`${tx.hash}\`](${tx.explorer_url || explorerTx(tx.chain, tx.hash)})`);
    lines.push(`- **Chain:** ${tx.chain}`);
    lines.push(`- **Block:** ${tx.block ?? "unknown"}`);
    lines.push(`- **Time:** ${tx.timestamp ? fmtTime(tx.timestamp) : "unknown"}`);
    lines.push(`- **From:** \`${tx.from ?? "unknown"}\``);
    lines.push(`- **To:** \`${tx.to ?? "unknown"}\``);
    lines.push(`- **Value:** ${tx.value !== null && tx.value !== undefined ? `${fmtAmount(tx.value)} ${tx.symbol ?? ""}` : "no native value"}`);
    lines.push(`- **Method:** ${tx.method ?? "unknown"}`);
    lines.push("");
  }

  lines.push("## Claims");
  lines.push("");
  if (result.claims.length === 0) {
    lines.push("No claim survived validation.");
  }
  result.claims.forEach((claim, position) => {
    const refs = claim.evidence_ids.length > 0
      ? ` — evidence: ${claim.evidence_ids.map((id) => evidenceLink(id, index, chain, result.subject.address)).join(", ")}`
      : "";
    lines.push(`${position + 1}. **[${claim.claim_type} / ${claim.confidence}]** ${claim.text}${refs}`);
  });
  lines.push("");
  if (result.validation.claims_dropped > 0) {
    lines.push(`Validator removed ${result.validation.claims_dropped} claim(s) before display.`);
    lines.push("");
  }

  lines.push("## Largest flows");
  lines.push("");
  if (result.flows.length === 0) {
    lines.push("No transfers recorded in the queried window.");
  } else {
    lines.push("| direction | chain | amount | USD (current spot) | counterparty | transaction |");
    lines.push("|---|---|---:|---:|---|---|");
    for (const flow of result.flows) {
      const txUrl = explorerTx(flow.chain || chain, flow.tx_hash);
      const usd = flow.usd_value !== null && flow.usd_value !== undefined ? fmtUsd(flow.usd_value) : "n/a";
      lines.push(`| ${flow.direction} | ${flow.chain || chain} | ${cell(`${flow.amount_text} ${flow.symbol}`)} | ${usd} | \`${flow.counterparty}\` | [${shortAddr(flow.tx_hash, 10, 6)}](${txUrl}) |`);
    }
  }
  lines.push("");

  lines.push("## Coverage and explicit gaps");
  lines.push("");
  lines.push(`- **Chains checked:** ${result.coverage.chains_checked.join(", ") || "none"}`);
  if (result.coverage.chains_unavailable.length > 0) {
    lines.push("- **Unavailable:**");
    for (const row of result.coverage.chains_unavailable) {
      lines.push(`  - ${row.chain} — ${row.reason}`);
    }
  } else {
    lines.push("- **Unavailable:** none");
  }
  lines.push(`- **Transfers truncated:** ${result.coverage.truncated?.transfers ? "yes" : "no"}`);
  for (const note of result.coverage.notes ?? []) {
    lines.push(`- ${note}`);
  }
  for (const warning of result.warnings ?? []) {
    lines.push(`- Warning: ${warning}`);
  }
  lines.push("");

  lines.push("## Routing log");
  lines.push("");
  const metrics = result.metrics;
  const reported = result.routing_log.filter((entry) => entry.tokens_cached !== null && entry.tokens_in > 0);
  const cachedRatio = reported.length > 0
    ? reported.reduce((sum, entry) => sum + (entry.tokens_cached ?? 0), 0) /
      reported.reduce((sum, entry) => sum + entry.tokens_in, 0)
    : null;
  const models = Array.from(new Set(result.routing_log.map((entry) => entry.model_served)));
  lines.push(`- **Models served:** ${models.join(", ") || "none"}`);
  lines.push(`- **LLM turns:** ${metrics.llm_turns}`);
  lines.push(`- **Cached input:** ${cachedRatio === null ? "unknown" : `${Math.round(cachedRatio * 100)}%`}`);
  lines.push(`- **Cost (estimated):** ${fmtUsd(metrics.cost_usd_est)}`);
  lines.push("");
  if (result.routing_log.length > 0) {
    lines.push("| turn | task | lane | model served | in | out | cached | latency | cost est. |");
    lines.push("|---:|---|---|---|---:|---:|---:|---:|---:|");
    for (const entry of result.routing_log) {
      lines.push(`| ${entry.turn} | ${entry.task} | ${entry.lane_requested} | \`${entry.model_served}\` | ${entry.tokens_in} | ${entry.tokens_out} | ${entry.tokens_cached ?? "unknown"} | ${fmtMs(entry.latency_ms)} | ${fmtUsd(entry.cost_usd_est)} |`);
    }
  }
  lines.push("");

  lines.push("## Provenance");
  lines.push("");
  lines.push(`- **Mode:** ${result.provenance?.mode ?? "unknown"}`);
  lines.push(`- **Prompt fingerprint:** \`${result.provenance?.prompt_fingerprint ?? "unknown"}\``);
  lines.push(`- **Measured:** ${(result.provenance?.measured ?? []).join(", ")}`);
  lines.push(`- **Estimated:** ${(result.provenance?.estimated ?? []).join(", ")}`);
  lines.push(`- **Timestamp:** ${result.created_at}`);
  lines.push(`- **Tool calls:** ${metrics.tool_calls}; **wall clock:** ${fmtMs(metrics.wall_clock_ms)}`);
  lines.push("");
  lines.push("_Azimuth reports observable on-chain behaviour with citations. It does not identify people, assert intent, or provide legal or compliance advice._");
  lines.push("");
  return lines.join("\n");
}

function download(filename: string, content: string, mime: string): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function slug(result: InvestigationResult): string {
  return result.subject.address.replace(/[^a-zA-Z0-9]/g, "").slice(0, 12).toLowerCase() || "report";
}

export function downloadMarkdown(result: InvestigationResult): void {
  download(`azimuth-${slug(result)}.md`, toMarkdown(result), "text/markdown;charset=utf-8");
}

export function downloadJson(result: InvestigationResult): void {
  download(`azimuth-${slug(result)}.json`, JSON.stringify(result, null, 2), "application/json");
}
