import React from "react";

// Animated SVG architecture diagram: the governed question path and the governance records it reads.
export default function Architecture() {
  const nodes = [
    { x: 20, y: 40, label: "Product owner", sub: "register, evidence" },
    { x: 20, y: 150, label: "Control owner", sub: "review pass/fail" },
    { x: 20, y: 260, label: "Approver", sub: "SoD decisions" },
    { x: 300, y: 95, label: "Control plane", sub: "FastAPI · governance agents" },
    { x: 580, y: 40, label: "PostgreSQL", sub: "gov · audit (hash chain)" },
    { x: 580, y: 150, label: "Data plane", sub: "LangGraph question path" },
    { x: 580, y: 260, label: "pgvector", sub: "approved sources only" },
  ];
  return (
    <svg className="arch" viewBox="0 0 760 320" role="img" aria-label="architecture diagram">
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" fill="#7c8db5" />
        </marker>
      </defs>
      {[[0, 3], [1, 3], [2, 3], [3, 4], [3, 5], [5, 6], [5, 4]].map(([a, b], i) => {
        const A = nodes[a], B = nodes[b];
        return (
          <line key={i} className="flow" x1={A.x + 150} y1={A.y + 25} x2={B.x} y2={B.y + 25}
            markerEnd="url(#arrow)" style={{ animationDelay: `${i * 0.25}s` }} />
        );
      })}
      {nodes.map((n, i) => (
        <g key={n.label} className="node" style={{ animationDelay: `${i * 0.12}s` }}>
          <rect x={n.x} y={n.y} width="150" height="50" rx="10" />
          <text x={n.x + 75} y={n.y + 22} textAnchor="middle" className="node-title">{n.label}</text>
          <text x={n.x + 75} y={n.y + 38} textAnchor="middle" className="node-sub">{n.sub}</text>
        </g>
      ))}
    </svg>
  );
}
