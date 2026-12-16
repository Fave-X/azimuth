import {
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  Legend,
  LinearScale,
  Tooltip,
  type ChartOptions,
} from "chart.js";
import { Bar } from "react-chartjs-2";
import type { TimelineBucket } from "../api/types";
import { fmtUsd } from "../lib/format";

ChartJS.register(CategoryScale, LinearScale, BarElement, Tooltip, Legend);

type Props = {
  symbol: string | null;
  basis: string;
  buckets: TimelineBucket[];
};

export default function Timeline({ symbol, basis, buckets }: Props) {
  const useUsd = basis === "current";
  const unit = useUsd ? "USD" : symbol ?? "units";

  const data = {
    labels: buckets.map((bucket) => bucket.date),
    datasets: [
      {
        label: `Inbound ${unit}`,
        data: buckets.map((bucket) => (useUsd ? bucket.usd_in : bucket.in)),
        backgroundColor: "#10B981",
        borderColor: "#10B981",
        borderWidth: 0,
        borderRadius: 4,
        borderSkipped: false,
        maxBarThickness: 26,
      },
      {
        label: `Outbound ${unit}`,
        data: buckets.map((bucket) => (useUsd ? bucket.usd_out : bucket.out)),
        backgroundColor: "#F43F5E",
        borderColor: "#F43F5E",
        borderWidth: 0,
        borderRadius: 4,
        borderSkipped: false,
        maxBarThickness: 26,
      },
    ],
  };

  const options: ChartOptions<"bar"> = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: "index", intersect: false },
    plugins: {
      legend: {
        labels: {
          color: "#334155",
          boxWidth: 10,
          boxHeight: 10,
          usePointStyle: false,
          font: { size: 11, family: "Geist, system-ui, sans-serif" },
        },
      },
      tooltip: {
        backgroundColor: "#FFFFFF",
        titleColor: "#111827",
        bodyColor: "#334155",
        borderColor: "#E4E7F2",
        borderWidth: 1,
        padding: 10,
        displayColors: true,
        callbacks: {
          label: (context) => {
            const value = Number(context.raw ?? 0);
            return `${context.dataset.label}: ${
              useUsd
                ? fmtUsd(value)
                : value.toLocaleString("en-US", { maximumFractionDigits: 4 })
            }`;
          },
        },
      },
    },
    scales: {
      x: {
        stacked: true,
        ticks: {
          color: "#6B7280",
          maxTicksLimit: 8,
          font: { size: 10, family: "Geist, system-ui, sans-serif" },
        },
        grid: { display: false },
        border: { color: "#E4E7F2" },
      },
      y: {
        stacked: true,
        ticks: {
          color: "#6B7280",
          font: { size: 10, family: "Geist, system-ui, sans-serif" },
        },
        grid: { color: "#E4E7F2" },
        border: { display: false },
      },
    },
  };

  if (buckets.length === 0) {
    return (
      <div className="flex h-[180px] items-center justify-center rounded-xl border border-az-hairline bg-az-subtle text-sm text-az-muted">
        No activity in the queried window.
      </div>
    );
  }

  return (
    <div>
      <div className="h-[220px]">
        <Bar data={data} options={options} />
      </div>
      <p className="mt-2 text-xs text-az-muted">
        {buckets.length} day{buckets.length === 1 ? "" : "s"} with activity ·{" "}
        {useUsd ? "USD at current prices (estimated)" : `amounts in ${symbol ?? "token units"}`}
      </p>
    </div>
  );
}
