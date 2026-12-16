import { Coins } from "lucide-react";
import type { FactSheetFlow } from "../api/types";
import { chainDisplay, fmtAmount, fmtSignedAmount, shortAddr } from "../lib/format";

export type SelectedFlow = { chain: string; symbol: string };

type Props = {
  flows: FactSheetFlow[];
  selectedFlow: SelectedFlow | null;
  onSelectFlow: (flow: FactSheetFlow) => void;
};

export default function TokenSummaryTable({ flows, selectedFlow, onSelectFlow }: Props) {
  if (flows.length === 0) {
    return (
      <section className="mt-6" aria-label="Token summary">
        <h3 className="text-sm font-semibold text-az-ink">Token summary</h3>
        <p className="mt-2 rounded-xl border border-az-hairline bg-az-subtle px-3.5 py-3 text-xs text-az-muted">
          No token flows were returned in the fetched window.
        </p>
      </section>
    );
  }

  return (
    <section className="mt-6" aria-label="Token summary">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="inline-flex items-center gap-2 text-sm font-semibold text-az-ink">
          <Coins size={16} strokeWidth={1.5} className="text-az-indigo" />
          Token summary
        </h3>
        <p className="text-xs text-az-muted">
          Click a token row to filter the transaction ledger below.
        </p>
      </div>

      <div className="max-h-80 overflow-auto rounded-xl border border-az-hairline">
        <table className="w-full min-w-[660px] border-collapse text-left text-xs">
          <thead className="sticky top-0 z-10 bg-az-subtle text-[11px] text-az-muted">
            <tr>
              <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Token</th>
              <th className="border-b border-az-hairline px-3 py-2.5 font-semibold">Chain</th>
              <th className="border-b border-az-hairline px-3 py-2.5 text-right font-semibold">Total In</th>
              <th className="border-b border-az-hairline px-3 py-2.5 text-right font-semibold">Total Out</th>
              <th className="border-b border-az-hairline px-3 py-2.5 text-right font-semibold">
                Net / Remaining
              </th>
              <th className="border-b border-az-hairline px-3 py-2.5 text-right font-semibold">Transfers</th>
            </tr>
          </thead>
          <tbody>
            {flows.map((flow, index) => {
              const active =
                selectedFlow !== null &&
                selectedFlow.chain === flow.chain &&
                selectedFlow.symbol.toUpperCase() === flow.symbol.toUpperCase();
              const netTone =
                flow.net > 0
                  ? "text-az-safe"
                  : flow.net < 0
                    ? "text-az-coral"
                    : "text-az-muted";
              return (
                <tr
                  key={`${flow.chain}-${flow.symbol}-${flow.contract ?? "native"}-${index}`}
                  tabIndex={0}
                  role="button"
                  aria-pressed={active}
                  title={`Filter transaction ledger to ${flow.symbol} on ${chainDisplay(flow.chain)}`}
                  onClick={() => onSelectFlow(flow)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      onSelectFlow(flow);
                    }
                  }}
                  className={[
                    "cursor-pointer border-b border-az-hairline/70 transition-colors last:border-b-0",
                    active ? "bg-az-indigo-soft" : "bg-white hover:bg-az-subtle",
                  ].join(" ")}
                >
                  <td className="px-3 py-2.5">
                    <span className="font-mono text-xs font-semibold text-az-ink">{flow.symbol}</span>
                    {flow.contract ? (
                      <span className="ml-1.5 font-mono text-[10px] text-az-muted">
                        {shortAddr(flow.contract, 6, 4)}
                      </span>
                    ) : null}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-az-body">
                    {chainDisplay(flow.chain)}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-az-ink tabular-nums">
                    {fmtAmount(flow.in)}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-az-ink tabular-nums">
                    {fmtAmount(flow.out)}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right">
                    <div className={`font-mono font-semibold tabular-nums ${netTone}`}>
                      {fmtSignedAmount(flow.net)}
                    </div>
                    <div className="mt-0.5 text-[10px] text-az-muted">
                      {flow.balance_now === null
                        ? "Remaining unknown"
                        : `Remaining ${fmtAmount(flow.balance_now)}`}
                    </div>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-az-muted tabular-nums">
                    {flow.count_in + flow.count_out}
                    <span className="ml-1 text-[10px]">
                      ({flow.count_in} in / {flow.count_out} out)
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
