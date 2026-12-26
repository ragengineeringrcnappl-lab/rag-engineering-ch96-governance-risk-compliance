import React, { useEffect, useState } from "react";
import { control, errorText } from "../api.js";
import { Panel, Notice, Badge, statusTone, Field, Empty } from "../components/UI.jsx";

export default function Exceptions({ token, actor }) {
  const [products, setProducts] = useState([]);
  const [matrix, setMatrix] = useState(null);
  const [items, setItems] = useState([]);
  const [notice, setNotice] = useState({ kind: "info", text: "" });
  const [form, setForm] = useState({ product_id: "invops-assistant", control_id: "", rationale: "", compensating_controls: "CTL-INC-01", expires_in_days: 30 });

  const load = () => control.exceptions(token).then((r) => r.ok && setItems(r.data));
  useEffect(() => { control.products(token).then((r) => r.ok && setProducts(r.data)); load(); }, [token]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { control.matrix(token, form.product_id).then((r) => setMatrix(r.ok ? r.data : null)); }, [form.product_id, token]);

  async function request(e) {
    e.preventDefault();
    const res = await control.requestException(token, { ...form, expires_in_days: Number(form.expires_in_days), compensating_controls: form.compensating_controls.split(",").map((s) => s.trim()).filter(Boolean) });
    setNotice(res.ok ? { kind: "good", text: `Exception ${res.data.exception_id} requested. Approval authority: ${res.data.approval_authority}.` } : { kind: "error", text: errorText(res) });
    load();
  }
  async function decide(id, decision) {
    const res = await control.decideException(token, id, decision);
    if (res.ok) setNotice({ kind: "good", text: `Exception ${id} ${res.data.status}.` });
    else setNotice({ kind: "error", text: `Refused: ${errorText(res)}. The attempt is recorded in the audit trail.` });
    load();
  }

  return (
    <div className="stack">
      <h1>Exceptions</h1>
      <Notice kind={notice.kind}>{notice.text}</Notice>
      <Panel title="Exception requests" sub="Time-boxed waivers. Material exceptions need a risk approver who is neither the requester nor the product owner.">
        <table className="table">
          <thead><tr><th>Exception</th><th>Control</th><th>Requested by</th><th>Expires</th><th>Status</th><th>Decision</th></tr></thead>
          <tbody>
            {items.map((x, i) => (
              <tr key={x.exception_id} className="fade-in" style={{ animationDelay: `${i * 40}ms` }}>
                <td><strong>{x.exception_id}</strong><div className="small muted">{x.rationale.slice(0, 90)}</div>{x.material && <Badge tone="warn">material</Badge>}</td>
                <td>{x.control_id}</td>
                <td className="small">{x.requested_by}</td>
                <td className="small">{new Date(x.expires_at).toLocaleDateString()}</td>
                <td><Badge tone={statusTone(x.status)}>{x.status}</Badge></td>
                <td>
                  {x.status === "requested" && (
                    <div className="row">
                      <button className="btn small-btn" onClick={() => decide(x.exception_id, "approve")}>Approve as {actor.user_id}</button>
                      <button className="btn ghost small-btn" onClick={() => decide(x.exception_id, "reject")}>Reject</button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
            {items.length === 0 && <tr><td colSpan={6}><Empty>No exceptions yet.</Empty></td></tr>}
          </tbody>
        </table>
      </Panel>
      <Panel title="Request an exception" sub="Expiry is at most 90 days. Material exceptions need a compensating control.">
        <form className="form-grid" onSubmit={request}>
          <Field label="Product"><select value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })}>{products.map((p) => <option key={p.product_id} value={p.product_id}>{p.name}</option>)}</select></Field>
          <Field label="Control"><select aria-label="exception control" required value={form.control_id} onChange={(e) => setForm({ ...form, control_id: e.target.value })}><option value="">choose</option>{(matrix?.controls || []).map((c) => <option key={c.control_id}>{c.control_id}</option>)}</select></Field>
          <Field label="Compensating controls"><input value={form.compensating_controls} onChange={(e) => setForm({ ...form, compensating_controls: e.target.value })} /></Field>
          <Field label="Expires in (days)"><input type="number" min={1} max={90} value={form.expires_in_days} onChange={(e) => setForm({ ...form, expires_in_days: e.target.value })} /></Field>
          <Field label="Rationale"><textarea required minLength={20} value={form.rationale} onChange={(e) => setForm({ ...form, rationale: e.target.value })} /></Field>
          <button className="btn" type="submit" disabled={!form.control_id}>Request exception</button>
        </form>
      </Panel>
    </div>
  );
}
