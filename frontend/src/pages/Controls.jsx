import React, { useEffect, useState } from "react";
import { control, errorText } from "../api.js";
import { Panel, Notice, Badge, statusTone, Field, Empty } from "../components/UI.jsx";

const SAMPLE = { source: "steward review", note: "synthetic artifact for the workbench" };

export default function Controls({ token, actor }) {
  const [products, setProducts] = useState([]);
  const [productId, setProductId] = useState("invops-assistant");
  const [matrix, setMatrix] = useState(null);
  const [catalogue, setCatalogue] = useState([]);
  const [evidence, setEvidence] = useState([]);
  const [integrity, setIntegrity] = useState({});
  const [notice, setNotice] = useState({ kind: "info", text: "" });
  const [form, setForm] = useState({ control_id: "", version: "", artifact: JSON.stringify(SAMPLE, null, 2) });

  const load = () => {
    control.matrix(token, productId).then((r) => setMatrix(r.ok ? r.data : null));
    control.evidence(token, productId).then((r) => setEvidence(r.ok ? r.data : []));
  };
  useEffect(() => {
    control.products(token).then((r) => r.ok && setProducts(r.data));
    control.catalogue(token).then((r) => r.ok && setCatalogue(r.data));
  }, [token]);
  useEffect(load, [productId, token]); // eslint-disable-line react-hooks/exhaustive-deps

  const spec = catalogue.find((c) => c.control_id === form.control_id);
  const canSubmit = actor.roles.includes("product_owner") || actor.roles.includes("data_steward");
  const canReview = actor.roles.includes("control_owner") || actor.roles.includes("risk_approver");

  async function submit(e) {
    e.preventDefault();
    let artifact;
    try { artifact = JSON.parse(form.artifact); } catch { setNotice({ kind: "error", text: "Artifact must be valid JSON." }); return; }
    const res = await control.submitEvidence(token, { product_id: productId, control_id: form.control_id, evidence_type: spec?.evidence_type || "approval", version: form.version || "v1", artifact });
    setNotice(res.ok ? { kind: "good", text: `Evidence ${res.data.evidence_id} stored as ${res.data.artifact_ref.slice(0, 40)}… and awaits review.` } : { kind: "error", text: errorText(res) });
    load();
  }
  async function review(id, result) {
    const res = await control.reviewEvidence(token, id, result, `${result} after control test`);
    setNotice(res.ok ? { kind: "good", text: `Evidence ${id} recorded as ${result}.` } : { kind: "error", text: errorText(res) });
    load();
  }
  async function check(id) {
    const res = await control.resolveEvidence(token, id);
    setIntegrity({ ...integrity, [id]: res.ok ? res.data.integrity_ok : false });
  }

  return (
    <div className="stack">
      <h1>Controls and evidence</h1>
      <Notice kind={notice.kind}>{notice.text}</Notice>
      <Panel title="Control matrix" actions={
        <Field label="Product">
          <select aria-label="product" value={productId} onChange={(e) => setProductId(e.target.value)}>
            {products.map((p) => <option key={p.product_id} value={p.product_id}>{p.name}</option>)}
          </select>
        </Field>}>
        {!matrix && <Empty>No matrix available for this product.</Empty>}
        {matrix && (
          <table className="table matrix">
            <thead><tr><th>Control</th><th>Family</th><th>Owner role</th><th>Status</th><th>Why</th></tr></thead>
            <tbody>
              {matrix.controls.map((c, i) => (
                <tr key={c.control_id} className="fade-in" style={{ animationDelay: `${i * 40}ms` }}>
                  <td><strong>{c.control_id}</strong><div className="muted small">{c.title}</div></td>
                  <td>{c.family}</td>
                  <td>{c.owner_role}</td>
                  <td><Badge tone={statusTone(c.status)}>{c.status}</Badge></td>
                  <td className="small">{c.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
      <div className="grid-2">
        <Panel title="Attach evidence" sub="Stored once as an immutable, content-addressed artifact. Evidence type follows the control.">
          <form className="form-grid" onSubmit={submit}>
            <Field label="Control">
              <select aria-label="control" required value={form.control_id} onChange={(e) => setForm({ ...form, control_id: e.target.value })}>
                <option value="">choose a required control</option>
                {(matrix?.controls || []).map((c) => <option key={c.control_id} value={c.control_id}>{c.control_id} · {c.title}</option>)}
              </select>
            </Field>
            <Field label="Evidence type"><input readOnly value={spec?.evidence_type || ""} /></Field>
            <Field label="Version"><input required aria-label="version" value={form.version} onChange={(e) => setForm({ ...form, version: e.target.value })} placeholder="e.g. index-2026-12" /></Field>
            <Field label="Artifact (JSON)"><textarea aria-label="artifact" rows={5} value={form.artifact} onChange={(e) => setForm({ ...form, artifact: e.target.value })} /></Field>
            <button className="btn" type="submit" disabled={!canSubmit || !form.control_id}>Submit evidence</button>
          </form>
          {!canSubmit && <p className="muted small">Product owners and data stewards submit evidence.</p>}
        </Panel>
        <Panel title="Evidence register" sub="Control-owner review. The reviewer may not be the collector.">
          <div className="evidence-list">
            {evidence.slice(0, 14).map((e, i) => (
              <div key={e.evidence_id} className={`evidence-row fade-in ${e.superseded ? "dim" : ""}`} style={{ animationDelay: `${i * 30}ms` }}>
                <div>
                  <strong>{e.control_id}</strong> <span className="muted small">{e.evidence_id} · v {e.version}</span>
                  <div className="small muted">by {e.collected_by}{e.reviewer ? ` · reviewed by ${e.reviewer}` : ""}{e.superseded ? " · superseded" : ""}</div>
                </div>
                <div className="row">
                  <Badge tone={statusTone(e.result === "pass" ? "pass" : e.result === "fail" ? "fail" : "pending_review")}>{e.result}</Badge>
                  <button className="btn ghost small-btn" onClick={() => check(e.evidence_id)}>Verify hash</button>
                  {integrity[e.evidence_id] !== undefined && <Badge tone={integrity[e.evidence_id] ? "good" : "bad"}>{integrity[e.evidence_id] ? "hash ok" : "tampered"}</Badge>}
                  {e.result === "pending" && canReview && (
                    <>
                      <button className="btn small-btn" onClick={() => review(e.evidence_id, "pass")}>Pass</button>
                      <button className="btn danger small-btn" onClick={() => review(e.evidence_id, "fail")}>Fail</button>
                    </>
                  )}
                </div>
              </div>
            ))}
            {evidence.length === 0 && <Empty>No evidence yet for this product.</Empty>}
          </div>
        </Panel>
      </div>
    </div>
  );
}
