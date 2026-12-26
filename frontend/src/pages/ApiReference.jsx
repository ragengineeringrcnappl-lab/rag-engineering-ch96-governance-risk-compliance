import React, { useEffect, useState } from "react";
import { control, data } from "../api.js";
import { Panel, Badge, Notice } from "../components/UI.jsx";

const METHOD_TONE = { get: "neutral", post: "good", put: "warn", delete: "bad" };

// Renders the live OpenAPI document of each service. Swagger UI is linked for interactive calls.
export default function ApiReference() {
  const [services, setServices] = useState([]);
  const [error, setError] = useState("");
  useEffect(() => {
    Promise.all([
      control.openapi().then((r) => ({ name: "Control plane", base: "/api/control", swagger: "http://localhost:8110/docs", doc: r.data })),
      data.openapi().then((r) => ({ name: "Data plane", base: "/api/data", swagger: "http://localhost:8111/docs", doc: r.data })),
    ]).then(setServices).catch((e) => setError(String(e)));
  }, []);
  return (
    <div className="stack">
      <h1>API reference</h1>
      <p className="muted">Generated from each service's OpenAPI document. Every operation has a summary, a description, tags and error responses. Interactive Swagger is at /docs on each service.</p>
      <Notice kind="error">{error}</Notice>
      {services.map((svc) => {
        const paths = Object.entries(svc.doc?.paths || {});
        return (
          <Panel key={svc.name} title={svc.name} sub={`${svc.doc?.info?.title || ""} · ${paths.length} paths`} actions={<a className="btn ghost" href={svc.swagger} target="_blank" rel="noreferrer">Open Swagger</a>}>
            {paths.map(([path, ops], pi) => Object.entries(ops).map(([method, op], oi) => (
              <details key={`${path}-${method}`} className="op fade-in" style={{ animationDelay: `${(pi * 3 + oi) * 20}ms` }}>
                <summary>
                  <Badge tone={METHOD_TONE[method] || "neutral"}>{method.toUpperCase()}</Badge>
                  <code>{`${svc.base}${path}`}</code>
                  <span className="muted small">{op.summary}</span>
                </summary>
                <p className="small">{op.description}</p>
                <div className="small muted">Tags: {(op.tags || []).join(", ") || "none"} · Responses: {Object.keys(op.responses || {}).join(", ")}</div>
              </details>
            )))}
          </Panel>
        );
      })}
    </div>
  );
}
