import { useEffect, useMemo } from "react";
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
import type { GraphEdge, GraphNode } from "../api/types";
import { fmtAmount, fmtUsd, shortAddr } from "../lib/format";

const CLASS_COLORS: Record<string, string> = {
  subject: "#5b9dff",
  exchange: "#38bdf8",
  bridge: "#a78bfa",
  sanctioned: "#ef4444",
  mixer: "#f87171",
  service: "#f5b942",
  counterparty: "#64748b",
};

const LEGEND: { label: string; color: string }[] = [
  { label: "Subject", color: CLASS_COLORS.subject },
  { label: "Exchange", color: CLASS_COLORS.exchange },
  { label: "Bridge", color: CLASS_COLORS.bridge },
  { label: "Sanctioned", color: CLASS_COLORS.sanctioned },
  { label: "Counterparty", color: CLASS_COLORS.counterparty },
];

function FitButton() {
  const { fitView } = useReactFlow();
  return (
    <button
      type="button"
      className="fit-btn"
      onClick={() => {
        void fitView({ padding: 0.2, duration: 200 });
      }}
    >
      Fit view
    </button>
  );
}

function AutoFit({ count }: { count: number }) {
  const { fitView } = useReactFlow();
  useEffect(() => {
    const timer = window.setTimeout(() => {
      void fitView({ padding: 0.18, duration: 0 });
    }, 80);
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
    const others = nodes.filter((node) => node.id !== subject?.id);
    const radius = 290;

    const rfNodes: Node[] = nodes.map((node) => {
      const isSubject = node.id === subject?.id;
      let position = { x: 0, y: 0 };
      if (!isSubject) {
        const index = others.findIndex((other) => other.id === node.id);
        const angle = (index / Math.max(others.length, 1)) * Math.PI * 2 - Math.PI / 2;
        position = { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius * 0.72 };
      }
      const color = CLASS_COLORS[node.label_class] ?? CLASS_COLORS.counterparty;
      return {
        id: node.id,
        position,
        data: { label: `${node.label}\n${shortAddr(node.address, 6, 4)}` },
        style: {
          background: isSubject ? "#141f2e" : "#161d26",
          color: "#e6edf3",
          border: `1px solid ${isSubject ? "#2f4a73" : "#1f2937"}`,
          borderLeft: `3px solid ${color}`,
          borderRadius: 6,
          padding: "7px 9px",
          width: 172,
          fontSize: 11,
          whiteSpace: "pre-line" as const,
          textAlign: "left" as const,
          fontFamily: "var(--mono)",
        },
      };
    });

    const rfEdges: Edge[] = edges.map((edge, index) => {
      const value = edge.usd_value ?? edge.amount;
      const width = Math.min(5, 1 + Math.log10(value + 1));
      const isStable = edge.symbol.toUpperCase().includes("USD");
      const color = isStable ? "#5b9dff" : "#4b5b70";
      return {
        id: `edge-${index}`,
        source: edge.from,
        target: edge.to,
        label: index < 8
          ? `${edge.symbol} ${edge.usd_value !== null ? fmtUsd(edge.usd_value) : fmtAmount(edge.amount)}`
          : undefined,
        labelStyle: { fill: "#8b98a9", fontSize: 10, fontFamily: "var(--mono)" },
        labelBgStyle: { fill: "#0b1017", fillOpacity: 0.9 },
        labelBgPadding: [3, 2] as [number, number],
        style: { stroke: color, strokeWidth: width },
        markerEnd: { type: MarkerType.ArrowClosed, color },
        data: { evidenceId: edge.evidence_ids[0] ?? "" },
      };
    });

    return { rfNodes, rfEdges };
  }, [nodes, edges]);

  if (nodes.length === 0) {
    return <p className="muted">no graph nodes</p>;
  }

  return (
    <div className="flowgraph">
      <div className="graph-legend" aria-label="Node legend">
        {LEGEND.map((item) => (
          <span key={item.label}>
            <i className="legend-dot" style={{ background: item.color }} />
            {item.label}
          </span>
        ))}
      </div>
      <ReactFlow
        nodes={rfNodes}
        edges={rfEdges}
        fitView
        minZoom={0.3}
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
        <Background color="#1a2330" gap={22} />
        <Controls showInteractive={false} />
        <FitButton />
        <AutoFit count={nodes.length} />
      </ReactFlow>
    </div>
  );
}
