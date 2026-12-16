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
        backgroundColor: "#34d39966",
        borderColor: "#34d399",
        borderWidth: 1,
      },
      {
        label: `Outbound ${unit}`,
        data: buckets.map((bucket) => (useUsd ? bucket.usd_out : bucket.out)),
        backgroundColor: "#f8717166",
        borderColor: "#f87171",
        borderWidth: 1,
      },
    ],
  };

  const options: ChartOptions<"bar"> = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { labels: { color: "#8b98a9", boxWidth: 10, boxHeight: 10, font: { size: 10 } } },
      tooltip: {
        callbacks: {
          label: (context) => {
            const value = Number(context.raw ?? 0);
            return `${context.dataset.label}: ${useUsd ? fmtUsd(value) : value.toLocaleString("en-US", { maximumFractionDigits: 4 })}`;
          },
        },
      },
    },
    scales: {
      x: {
        ticks: { color: "#8b98a9", maxTicksLimit: 8, font: { size: 10 } },
        grid: { color: "#1a2330" },
      },
      y: {
        ticks: { color: "#8b98a9", font: { size: 10 } },
        grid: { color: "#1a2330" },
      },
    },
  };

  if (buckets.length === 0) {
    return <p className="muted">no activity</p>;
  }

  return (
    <div className="chart">
      <Bar data={data} options={options} />
      <p className="muted small">
        {buckets.length} day{buckets.length === 1 ? "" : "s"} with activity ·{" "}
        {useUsd ? "USD at current prices (estimated)" : `amounts in ${symbol ?? "token units"}`}
      </p>
    </div>
  );
}
