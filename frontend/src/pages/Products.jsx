import React, { useEffect, useState } from "react";
import { control, errorText } from "../api.js";
import { Panel, Notice, Badge, statusTone, Field, Empty } from "../components/UI.jsx";
import Stepper from "../components/Stepper.jsx";

const TARGETS = ["assessing", "evidence_pending", "in_review", "approved", "live", "retired"];

export default function Products({ token, actor }) {
  const [products, setProducts] = useState([]);
  const [selected, setSelected] = useState("");
  const [matrix, setMatrix] = useState(null);
  const [notice, setNotice] = useState({ kind: "info", text: "" });
  const [form, setForm] = useState({ product_id: "", name: "", domain: "investment_operations", purpose: "", user_cohort: "investment_operations" });
  const [criticality, setCriticality] = useState("medium");

  const load = () => control.products(token).then((r) => {
    if (r.ok) { setProducts(r.data); setSelected((s) => s || r.data[0]?.product_id || ""); }
  });
  useEffect(() => { load(); }, [token]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!selected) return;
    control.matrix(token, selected).then((r) => (r.ok ? setMatrix(r.data) : setMatrix(null)));
  }, [selected, token, products]);

  async function register(e) {
    e.preventDefault();
    const res = await control.registerProduct(token, { ...form, approved_sources: [], model_versions: { embedding: "local-hash-1536" } });
    setNotice(res.ok ? { kind: "good", text: `Registered ${res.data.product_id} in draft. You are its accountable owner.` } : { kind: "error", text: errorText(res) });
    if (res.ok) { setSelected(res.data.product_id); load(); }
  }
  async function classify() {
    const res = await control.classify(token, selected, criticality);
    setNotice(res.ok ? { kind: "good", text: `Criticality ${criticality} set. Required controls selected from the catalogue.` } : { kind: "error", text: errorText(res) });
    load();
  }
  async function move(target) {
    const res = await control.lifecycle(token, selected, target);
    if (res.ok) setNotice({ kind: "good", text: `Moved to ${target}.` });
    else setNotice({ kind: "error", text: `${errorText(res)}${res.data?.detail ? "" : ""}` });
    load();
  }

  const product = products.find((p) => p.product_id === selected);
  return (
    <div className="stack">
      <h1>Products</h1>
      <Notice kind={notice.kind}>{notice.text}</Notice>
      <div className="grid-2">
        <Panel title="Product register" sub="RAGProduct contract: owner, purpose, criticality, lifecycle, approved sources">
          <div className="list">
            {products.map((p) => (
              <button key={p.product_id} className={`list-item ${p.product_id === selected ? "active" : ""}`} onClick={() => setSelected(p.product_id)}>
                <span><strong>{p.name}</strong><span className="muted small"> · {p.domain}</span></span>
                <Badge tone={statusTone(p.lifecycle_state)}>{p.lifecycle_state}</Badge>
              </button>
            ))}
            {products.length === 0 && <Empty>No products visible to this account.</Empty>}
          </div>
          {product && (
            <div className="detail fade-in">
              <Stepper state={product.lifecycle_state} />
              <dl className="kv">
                <dt>Owner</dt><dd>{product.owner}</dd>
                <dt>Cohort</dt><dd>{product.user_cohort}</dd>
                <dt>Criticality</dt><dd>{product.criticality || "not classified"}</dd>
                <dt>Approved sources</dt><dd>{product.approved_sources.join(", ") || "none"}</dd>
                <dt>Purpose</dt><dd>{product.purpose}</dd>
              </dl>
            </div>
          )}
        </Panel>
        <Panel title="Lifecycle and gate" sub="Moves are validated. A move to live runs the production gate.">
          <div className="row wrap">
            <Field label="Criticality">
              <select aria-label="criticality" value={criticality} onChange={(e) => setCriticality(e.target.value)}>
                {["low", "medium", "high", "critical"].map((c) => <option key={c}>{c}</option>)}
              </select>
            </Field>
            <button className="btn" onClick={classify} disabled={!selected || actor.user_id !== product?.owner}>Classify criticality</button>
          </div>
          <div className="row wrap">
            {TARGETS.map((t) => (
              <button key={t} className="btn ghost" onClick={() => move(t)} disabled={!selected}>Move to {t.replace("_", " ")}</button>
            ))}
          </div>
          {matrix && (
            <div className="gate fade-in">
              <h3>Production gate: {matrix.gate_passed ? <Badge tone="good">passed</Badge> : <Badge tone="bad">blocked</Badge>}</h3>
              <p className="muted small">{matrix.passing} of {matrix.required} required controls passing</p>
              <ul className="checklist">
                {matrix.controls.map((c, i) => (
                  <li key={c.control_id} style={{ animationDelay: `${i * 50}ms` }} className="fade-in">
                    <Badge tone={statusTone(c.status)}>{c.status}</Badge> <strong>{c.control_id}</strong> <span className="muted small">{c.title}</span>
                  </li>
                ))}
              </ul>
              {matrix.blockers.length > 0 && <ul className="blockers">{matrix.blockers.map((b) => <li key={b}>{b}</li>)}</ul>}
            </div>
          )}
        </Panel>
      </div>
      <Panel title="Register a new product" sub="The caller becomes the accountable owner. Criticality is set afterwards.">
        <form className="form-grid" onSubmit={register}>
          <Field label="Product id"><input aria-label="product id" required pattern="[a-z0-9-]{3,40}" value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })} placeholder="fx-desk-assistant" /></Field>
          <Field label="Name"><input required minLength={3} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="Domain"><input required value={form.domain} onChange={(e) => setForm({ ...form, domain: e.target.value })} /></Field>
          <Field label="User cohort"><input required value={form.user_cohort} onChange={(e) => setForm({ ...form, user_cohort: e.target.value })} /></Field>
          <Field label="Purpose"><textarea required minLength={10} value={form.purpose} onChange={(e) => setForm({ ...form, purpose: e.target.value })} /></Field>
          <button className="btn" type="submit" disabled={!actor.roles.includes("product_owner")}>Register product</button>
        </form>
        {!actor.roles.includes("product_owner") && <p className="muted small">Sign in as a product owner (prod-lin or prod-kumar) to register.</p>}
      </Panel>
    </div>
  );
}
