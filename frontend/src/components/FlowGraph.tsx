import {
  Background,
  Controls,
  MarkerType,
  ReactFlow,
  useReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Maximize2 } from "lucide-react";
import { useEffect, useMemo } from "react";
import type { GraphEdge, GraphNode } from "../api/types";
import { fmtAmount, fmtUsd, shortAddr } from "../lib/format";

const CLASS_COLORS: Record<string, string> = {
  subject: "#4F46E5",
  exchange: "#059669",
  bridge: "#B45309",
  sanctioned: "#BE123C",
  mixer: "#BE123C",
  service: "#B45309",
  counterparty: "#6B7280",
};

const LEGEND: { label: string; color: string }[] = [
  { label: "Subject", color: CLASS_COLORS.subject },
  { label: "Exchange", color: CLASS_COLORS.exchange },
  { label: "Bridge", color: CLASS_COLORS.bridge },
  { label: "Sanctioned", color: CLASS_COLORS.sanctioned },
  { label: "Mixer", color: CLASS_COLORS.mixer },
  { label: "Counterparty", color: CLASS_COLORS.counterparty },
];

function FitButton() {
  const { fitView } = useReactFlow();
  return (
    <button
      type="button"
      onClick={() => {
        void fitView({ padding: 0.2, duration: 200, maxZoom: 1 });
      }}
      className="absolute right-3 top-3 z-10 inline-flex items-center gap-1.5 rounded-lg border border-az-hairline bg-white px-2.5 py-1.5 text-xs font-medium text-az-body shadow-sm transition-colors hover:border-az-hairline-strong hover:text-az-indigo"
    >
      <Maximize2 size={13} strokeWidth={1.5} />
      Fit view
    </button>
  );
}

function AutoFit({ count }: { count: number }) {
  const { fitView } = useReactFlow();
  useEffect(() => {
    const timer = window.setTimeout(() => {
      void fitView({ padding: 0.2, duration: 0, maxZoom: 1 });
    }, 140);
    return () => window.clearTimeout(timer);
  }, [count, fitView]);
  return null;
}

type Props = {
  nodes: GraphNode[];
  edges: GraphEdge[];
  onEvidence: (evidenceId: string) => void;
  onNodeClick: (node: GraphNode) => void;
};

export default function FlowGraph({ nodes, edges, onEvidence, onNodeClick }: Props) {
  const { rfNodes, rfEdges } = useMemo(() => {
    const subject = nodes.find((node) => node.hop === 0) ?? nodes[0];
    const subjectId = subject?.id;
    const others = nodes.filter((node) => node.id !== subjectId);
    const nodeWidth = 150;
    const nodeHeight = 56;
    const centers: Record<string, { x: number; y: number }> = {};
    if (subject) centers[subject.id] = { x: 0, y: 0 };

    const half = Math.ceil(others.length / 2);
    const sideBuckets = (items: GraphNode[]) => {
      const columns: GraphNode[][] = [[], []];
      items.forEach((item, index) => columns[index % 2].push(item));
      return columns;
    };
    const leftBuckets = sideBuckets(others.slice(0, half));
    const rightBuckets = sideBuckets(others.slice(half));
    const maxRows = Math.max(
      1,
      ...[...leftBuckets, ...rightBuckets].map((bucket) => bucket.length),
    );
    const spacing = maxRows > 1 ? Math.min(112, (380 - nodeHeight) / (maxRows - 1)) : 0;
    const placeBuckets = (buckets: GraphNode[][], side: "left" | "right") => {
      buckets.forEach((bucket, columnIndex) => {
        if (bucket.length === 0) return;
        const x = side === "left" ? -160 : 160;
        const columnX = columnIndex === 0 ? x : side === "left" ? -320 : 320;
        bucket.forEach((item, rowIndex) => {
          const y = (rowIndex - (bucket.length - 1) / 2) * spacing;
          centers[item.id] = { x: columnX, y };
        });
      });
    };
    placeBuckets(leftBuckets, "left");
    placeBuckets(rightBuckets, "right");

    const rfNodes: Node[] = nodes.map((node) => {
      const isSubject = node.id === subjectId;
      const center = centers[node.id] ?? { x: 0, y: 0 };
      const position = {
        x: center.x - nodeWidth / 2,
        y: center.y - nodeHeight / 2,
      };
      const color = CLASS_COLORS[node.label_class] ?? CLASS_COLORS.counterparty;
      const isMixer = node.label_class === "mixer";
      return {
        id: node.id,
        position,
        data: { label: `${node.label}\n${shortAddr(node.address, 6, 4)}` },
        style: {
          background: isMixer ? "#FFF1F2" : "#FFFFFF",
          color: "#111827",
          border: `1px solid ${isMixer ? "#FECDD3" : "#E4E7F2"}`,
          borderLeft: `4px solid ${color}`,
          borderRadius: 10,
          padding: "8px 10px",
          width: nodeWidth,
          fontSize: 11,
          fontWeight: isSubject ? 600 : 400,
          whiteSpace: "pre-line" as const,
          textAlign: "left" as const,
          fontFamily: "var(--font-mono)",
          boxShadow: "0 1px 2px rgba(17, 24, 39, 0.05)",
        },
      };
    });

    const rfEdges: Edge[] = edges.map((edge, index) => {
      const value = edge.usd_value ?? edge.amount;
      const width = Math.min(5, 1 + Math.log10(value + 1));
      const color =
        edge.from === subjectId
          ? "#F43F5E"
          : edge.to === subjectId
            ? "#10B981"
            : "#4F46E5";
      return {
        id: `edge-${index}`,
        source: edge.from,
        target: edge.to,
        label:
          index < 8
            ? `${edge.symbol} ${edge.usd_value !== null ? fmtUsd(edge.usd_value) : fmtAmount(edge.amount)}`
            : undefined,
        labelStyle: { fill: "#334155", fontSize: 10, fontFamily: "var(--font-mono)" },
        labelBgStyle: { fill: "#FFFFFF", fillOpacity: 0.94 },
        labelBgPadding: [4, 2] as [number, number],
        labelBgBorderRadius: 4,
        style: { stroke: color, strokeWidth: width },
        markerEnd: { type: MarkerType.ArrowClosed, color },
        data: { evidenceId: edge.evidence_ids[0] ?? "" },
      };
    });

    return { rfNodes, rfEdges };
  }, [nodes, edges]);

  if (nodes.length === 0) {
    return (
      <div className="flex h-[300px] items-center justify-center rounded-xl border border-az-hairline bg-az-subtle text-sm text-az-muted">
        No flow graph was produced for this report.
      </div>
    );
  }

  return (
    <div className="flowgraph relative h-[460px] overflow-hidden rounded-xl border border-az-hairline bg-az-subtle">
      <div
        className="absolute left-3 top-3 z-10 flex max-w-[70%] flex-wrap gap-x-3 gap-y-1 rounded-lg border border-az-hairline bg-white/95 px-2.5 py-2 text-[11px] text-az-muted shadow-sm backdrop-blur"
        aria-label="Node legend"
      >
        {LEGEND.map((item) => (
          <span key={item.label} className="inline-flex items-center gap-1.5">
            <i className="inline-block h-2 w-2 rounded-sm" style={{ background: item.color }} />
            {item.label}
          </span>
        ))}
      </div>
      <ReactFlow
        nodes={rfNodes}
        edges={rfEdges}
        fitView
        fitViewOptions={{ padding: 0.2 }}
        minZoom={0.3}
        maxZoom={1}
        proOptions={{ hideAttribution: true }}
        onEdgeClick={(_, edge) => {
          const evidenceId = (edge.data as { evidenceId?: string } | undefined)?.evidenceId;
          if (evidenceId) onEvidence(evidenceId);
        }}
        onNodeClick={(_, node) => {
          const original = nodes.find((item) => item.id === node.id);
          if (original) onNodeClick(original);
        }}
      >
        <Background color="#E4E7F2" gap={22} />
        <Controls showInteractive={false} />
        <FitButton />
        <AutoFit count={nodes.length} />
      </ReactFlow>
    </div>
  );
}
