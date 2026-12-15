import { useMemo } from "react";
import {
  Background,
  Controls,
  MarkerType,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { GraphEdge, GraphNode } from "../api/types";
import { fmtAmount, fmtUsd, shortAddr } from "../lib/format";

const CLASS_COLORS: Record<string, string> = {
  subject: "#14b8a6",
  exchange: "#60a5fa",
  bridge: "#a78bfa",
  mixer: "#f87171",
  sanctioned: "#ef4444",
  service: "#fbbf24",
  counterparty: "#475569",
};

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
          background: isSubject ? "#0f2a33" : "#111821",
          color: "#e6edf3",
          border: `1px solid ${color}`,
          borderLeft: `4px solid ${color}`,
          borderRadius: 10,
          padding: "8px 10px",
          width: 176,
          fontSize: 11,
          whiteSpace: "pre-line",
          textAlign: "left" as const,
          boxShadow: isSubject ? "0 0 0 2px #14b8a655" : "none",
        },
      };
    });

    const rfEdges: Edge[] = edges.map((edge, index) => {
      const value = edge.usd_value ?? edge.amount;
      const width = Math.min(6, 1 + Math.log10(value + 1));
      const color = edge.symbol.toUpperCase().includes("USD") ? "#2dd4bf" : "#7dd3fc";
      return {
        id: `edge-${index}`,
        source: edge.from,
        target: edge.to,
        label: `${edge.symbol} ${edge.usd_value !== null ? fmtUsd(edge.usd_value) : fmtAmount(edge.amount)}`,
        labelStyle: { fill: "#8ba1b6", fontSize: 10 },
        labelBgStyle: { fill: "#0b1219", fillOpacity: 0.85 },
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
        <Background color="#1a2632" gap={22} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
