import React, { useEffect, useState } from "react";
import { control, errorText } from "../api.js";
import { Panel, Notice, Badge, statusTone } from "../components/UI.jsx";
import Counter from "../components/Counter.jsx";
import Stepper from "../components/Stepper.jsx";
import Architecture from "../components/Architecture.jsx";

export default function Posture({ token }) {
  const [posture, setPosture] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    control.posture(token).then((res) => (res.ok ? setPosture(res.data) : setError(errorText(res))));
  }, [token]);
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!posture) return <p className="muted">Loading posture…</p>;
  const m = posture.measures;
  return (
    <div className="stack">
      <div className="hero fade-in">
        <div>
          <h1>Compliance posture</h1>
          <p className="muted">Gate status, evidence completeness and remediation across every RAG product.</p>
        </div>
      </div>
      <div className="stats">
        <div className="stat"><span className="stat-label">Evidence completeness</span><strong><Counter value={m.evidence_completeness * 100} suffix="%" decimals={1} /></strong></div>
        <div className="stat"><span className="stat-label">Products live</span><strong><Counter value={m.products_live} /></strong></div>
        <div className="stat"><span className="stat-label">Open findings</span><strong><Counter value={m.open_findings} /></strong></div>
        <div className="stat warn"><span className="stat-label">Overdue findings</span><strong><Counter value={m.overdue_findings} /></strong></div>
        <div className="stat"><span className="stat-label">Change review coverage</span><strong><Counter value={m.change_review_coverage * 100} suffix="%" decimals={0} /></strong></div>
        <div className="stat"><span className="stat-label">Mean open exception age</span><strong><Counter value={m.mean_open_exception_age_days} suffix=" d" decimals={1} /></strong></div>
      </div>
      <div className="grid-2">
        <Panel title="Products" sub="Lifecycle stepper and gate result for each product">
          {posture.products.map((p) => (
            <div key={p.product_id} className="product-card fade-in">
              <div className="row between">
                <strong>{p.name}</strong>
                <Badge tone={p.gate_passed ? "good" : "bad"}>{p.gate_passed ? "gate passed" : "gate blocked"}</Badge>
              </div>
              <Stepper state={p.lifecycle_state} />
              <div className="bar" title={`${p.passing_controls} of ${p.required_controls} controls passing`}>
                <div className="bar-fill" style={{ width: `${Math.round(p.evidence_completeness * 100)}%` }} />
              </div>
              <p className="muted small">{p.passing_controls} of {p.required_controls} required controls passing · criticality {p.criticality} · {p.open_findings} open findings ({p.overdue_findings} overdue)</p>
              {p.blockers.length > 0 && <ul className="blockers">{p.blockers.slice(0, 4).map((b) => <li key={b}>{b}</li>)}</ul>}
            </div>
          ))}
        </Panel>
        <Panel title="Control pass rate by family" sub="Share of required controls currently passing">
          {Object.entries(posture.by_family).map(([family, v]) => (
            <div key={family} className="family-row">
              <span className="family-name">{family}</span>
              <div className="bar"><div className="bar-fill" style={{ width: `${Math.round(v.pass_rate * 100)}%` }} /></div>
              <Badge tone={statusTone(v.pass_rate === 1 ? "pass" : "pending_review")}>{Math.round(v.pass_rate * 100)}%</Badge>
            </div>
          ))}
          <h3>By domain</h3>
          {Object.entries(posture.by_domain).map(([d, v]) => (
            <div key={d} className="family-row">
              <span className="family-name">{d.replace("_", " ")}</span>
              <div className="bar"><div className="bar-fill domain" style={{ width: `${Math.round(v.pass_rate * 100)}%` }} /></div>
              <span className="muted small">{v.passing}/{v.required}</span>
            </div>
          ))}
        </Panel>
      </div>
      <Panel title="How a question is governed" sub="Architecture of the control plane, the data plane and the records they share">
        <Architecture />
      </Panel>
    </div>
  );
}
