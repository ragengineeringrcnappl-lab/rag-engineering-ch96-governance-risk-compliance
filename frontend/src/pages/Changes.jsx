import React, { useEffect, useState } from "react";
import { control, errorText } from "../api.js";
import { Panel, Notice, Badge, statusTone, Field, Empty } from "../components/UI.jsx";

const REASSESS = {
  model: ["CTL-EVAL-01", "CTL-CHG-01"], prompt: ["CTL-EVAL-01", "CTL-CHG-01"], retriever: ["CTL-DATA-02", "CTL-CHG-01"],
  index: ["CTL-DATA-02", "CTL-CHG-01"], corpus: ["CTL-DATA-01", "CTL-DATA-02", "CTL-CHG-01"], access_policy: ["CTL-ACC-01", "CTL-CHG-01"],
};

export default function Changes({ token, actor }) {
  const [products, setProducts] = useState([]);
  const [items, setItems] = useState([]);
  const [notice, setNotice] = useState({ kind: "info", text: "" });
  const [form, setForm] = useState({ product_id: "invops-assistant", change_type: "prompt", description: "Prompt v3.3: clearer escalation wording for settlement breaks." });

  const load = () => control.changes(token).then((r) => r.ok && setItems(r.data));
  useEffect(() => { control.products(token).then((r) => r.ok && setProducts(r.data)); load(); }, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  async function submit(e) {
    e.preventDefault();
    const res = await control.submitChange(token, form);
    setNotice(res.ok ? { kind: "good", text: `Change ${res.data.change_id} submitted. Reassessment required: ${res.data.required_reassessments.join(", ")}. The product stays blocked. Approval will supersede evidence for those controls, which must then be re-evidenced.` } : { kind: "error", text: errorText(res) });
    load();
  }
  async function act(fn, label) {
    const res = await fn();
    setNotice(res.ok ? { kind: "good", text: `${label} done.` } : { kind: "error", text: errorText(res) });
    load();
  }

  return (
    <div className="stack">
      <h1>Change reviews</h1>
      <Notice kind={notice.kind}>{notice.text}</Notice>
      <Panel title="Changes and reassessment" sub="Model, prompt, retriever, index, corpus and access-policy changes trigger the reassessment map.">
        <div className="timeline">
          {items.map((c, i) => (
            <div key={c.change_id} className="timeline-item fade-in" style={{ animationDelay: `${i * 70}ms` }}>
              <div className="dot-line" />
              <div className="timeline-body">
                <div className="row between">
                  <strong>{c.change_id} · {c.change_type}</strong>
                  <Badge tone={statusTone(c.status)}>{c.status}</Badge>
                </div>
                <p className="small">{c.description}</p>
                <p className="small muted">Requested by {c.requested_by}{c.reviewer_id ? ` · decided by ${c.reviewer_id}` : ""}</p>
                <div className="chips">{c.required_reassessments.map((r) => <span key={r} className="chip">{r}</span>)}</div>
                <div className="row">
                  {c.status === "submitted" && <>
                    <button className="btn small-btn" onClick={() => act(() => control.decideChange(token, c.change_id, "approve"), "Approval")}>Approve as {actor.user_id}</button>
                    <button className="btn ghost small-btn" onClick={() => act(() => control.decideChange(token, c.change_id, "reject"), "Rejection")}>Reject</button>
                  </>}
                  {c.status === "approved" && <button className="btn small-btn" onClick={() => act(() => control.deployChange(token, c.change_id), "Deployment")}>Deploy</button>}
                </div>
              </div>
            </div>
          ))}
          {items.length === 0 && <Empty>No changes recorded.</Empty>}
        </div>
      </Panel>
      <Panel title="Submit a change" sub="The requester is the product owner. Approval must come from someone else.">
        <form className="form-grid" onSubmit={submit}>
          <Field label="Product"><select value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })}>{products.map((p) => <option key={p.product_id} value={p.product_id}>{p.name}</option>)}</select></Field>
          <Field label="Change type"><select aria-label="change type" value={form.change_type} onChange={(e) => setForm({ ...form, change_type: e.target.value })}>{Object.keys(REASSESS).map((t) => <option key={t}>{t}</option>)}</select></Field>
          <Field label="Description"><textarea required minLength={10} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          <div className="reassess-preview"><span className="muted small">Will reassess:</span> {(REASSESS[form.change_type] || []).map((r) => <span key={r} className="chip">{r}</span>)}</div>
          <button className="btn" type="submit">Submit change</button>
        </form>
      </Panel>
    </div>
  );
}
