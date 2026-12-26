import React, { useEffect, useState } from "react";
import { control, errorText } from "../api.js";
import { Panel, Notice, Badge, statusTone, Field, Empty } from "../components/UI.jsx";
import Counter from "../components/Counter.jsx";

export default function Risks({ token, actor }) {
  const [products, setProducts] = useState([]);
  const [risks, setRisks] = useState([]);
  const [notice, setNotice] = useState({ kind: "info", text: "" });
  const [form, setForm] = useState({ product_id: "invops-assistant", scenario: "", category: "operational", likelihood: 3, impact: 3, controls: [], owner_id: "", treatment: "mitigate", due_date: "2027-06-30", classification: "internal" });

  const load = () => control.risks(token).then((r) => (r.ok ? setRisks(r.data) : setNotice({ kind: "error", text: errorText(r) })));
  useEffect(() => { control.products(token).then((r) => r.ok && setProducts(r.data)); load(); }, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  async function create(e) {
    e.preventDefault();
    const res = await control.createRisk(token, { ...form, likelihood: Number(form.likelihood), impact: Number(form.impact), owner_id: form.owner_id || actor.user_id });
    setNotice(res.ok ? { kind: "good", text: `Risk ${res.data.risk_id} rated ${res.data.inherent_rating} (${res.data.inherent_score}).` } : { kind: "error", text: errorText(res) });
    load();
  }
  async function accept(id) {
    const res = await control.acceptRisk(token, id, { residual_likelihood: 2, residual_impact: 2 });
    setNotice(res.ok ? { kind: "good", text: `Risk ${id} accepted by ${actor.user_id}.` } : { kind: "error", text: errorText(res) });
    load();
  }

  const open = risks.filter((r) => r.status !== "accepted").length;
  const overdue = risks.filter((r) => r.overdue).length;
  return (
    <div className="stack">
      <h1>Risk register</h1>
      <Notice kind={notice.kind}>{notice.text}</Notice>
      <div className="stats">
        <div className="stat"><span className="stat-label">Risks visible to you</span><strong><Counter value={risks.length} /></strong></div>
        <div className="stat"><span className="stat-label">Awaiting treatment or acceptance</span><strong><Counter value={open} /></strong></div>
        <div className="stat warn"><span className="stat-label">Past review date</span><strong><Counter value={overdue} /></strong></div>
      </div>
      <Panel title="Risks" sub="Inherent = likelihood x impact. Material risks (high or critical) need an independent acceptor.">
        <table className="table">
          <thead><tr><th>Risk</th><th>Inherent</th><th>Owner / treatment</th><th>Review</th><th>Status</th><th></th></tr></thead>
          <tbody>
            {risks.map((r, i) => (
              <tr key={r.risk_id} className="fade-in" style={{ animationDelay: `${i * 40}ms` }}>
                <td><strong>{r.risk_id}</strong> <span className="muted small">{r.product_id}</span><div className="small">{r.scenario}</div>{r.classification === "restricted" && <Badge tone="warn">restricted</Badge>}</td>
                <td><Badge tone={statusTone(r.inherent_rating)}>{r.inherent_rating} · {r.inherent_score}</Badge>{r.material && <div className="small muted">material</div>}</td>
                <td className="small">{r.owner_id}<br />{r.treatment}</td>
                <td className="small">{r.due_date}{r.overdue && <div><Badge tone="bad">overdue</Badge></div>}</td>
                <td><Badge tone={statusTone(r.status)}>{r.status}</Badge></td>
                <td>{r.status !== "accepted" && actor.roles.includes("risk_approver") && <button className="btn small-btn" onClick={() => accept(r.risk_id)}>Accept</button>}</td>
              </tr>
            ))}
            {risks.length === 0 && <tr><td colSpan={6}><Empty>No risks visible.</Empty></td></tr>}
          </tbody>
        </table>
      </Panel>
      <Panel title="Register a risk" sub="Owner, treatment and review date are required. The review date is required for material risks.">
        <form className="form-grid" onSubmit={create}>
          <Field label="Product"><select value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })}>{products.map((p) => <option key={p.product_id} value={p.product_id}>{p.name}</option>)}</select></Field>
          <Field label="Scenario"><input aria-label="scenario" required minLength={10} value={form.scenario} onChange={(e) => setForm({ ...form, scenario: e.target.value })} /></Field>
          <Field label="Category"><input value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} /></Field>
          <Field label="Likelihood (1-5)"><input type="number" min={1} max={5} value={form.likelihood} onChange={(e) => setForm({ ...form, likelihood: e.target.value })} /></Field>
          <Field label="Impact (1-5)"><input type="number" min={1} max={5} value={form.impact} onChange={(e) => setForm({ ...form, impact: e.target.value })} /></Field>
          <Field label="Treatment"><select value={form.treatment} onChange={(e) => setForm({ ...form, treatment: e.target.value })}>{["mitigate", "accept", "transfer", "avoid"].map((t) => <option key={t}>{t}</option>)}</select></Field>
          <Field label="Review date"><input type="date" value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value })} /></Field>
          <Field label="Classification"><select value={form.classification} onChange={(e) => setForm({ ...form, classification: e.target.value })}><option>internal</option><option>restricted</option></select></Field>
          <button className="btn" type="submit">Register risk</button>
        </form>
      </Panel>
    </div>
  );
}
