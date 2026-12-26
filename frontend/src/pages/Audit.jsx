import React, { useEffect, useState } from "react";
import { control, errorText } from "../api.js";
import { Panel, Notice, Badge, Field, Empty } from "../components/UI.jsx";

export default function Audit({ token, actor }) {
  const [events, setEvents] = useState([]);
  const [chain, setChain] = useState(null);
  const [packs, setPacks] = useState([]);
  const [verify, setVerify] = useState({});
  const [productId, setProductId] = useState("");
  const [notice, setNotice] = useState({ kind: "info", text: "" });
  const canExport = actor.roles.includes("auditor");

  const load = () => {
    control.auditEvents(token, 60).then((r) => r.ok ? setEvents(r.data) : setEvents([]));
    control.verifyAudit(token).then((r) => setChain(r.ok ? r.data : null));
    control.packs(token).then((r) => r.ok && setPacks(r.data));
  };
  useEffect(load, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  async function createPack() {
    const res = await control.createPack(token, productId ? { product_id: productId } : {});
    setNotice(res.ok ? { kind: "good", text: `Pack ${res.data.pack_id} exported. SHA-256 ${res.data.sha256.slice(0, 16)}…` } : { kind: "error", text: errorText(res) });
    load();
  }
  async function reverify(id) {
    const res = await control.verifyPack(token, id);
    setVerify({ ...verify, [id]: res.ok ? res.data.reproducible : false });
  }

  return (
    <div className="stack">
      <h1>Audit trail and evidence packs</h1>
      <Notice kind={notice.kind}>{notice.text}</Notice>
      <div className="stats">
        <div className="stat"><span className="stat-label">Hash chain</span><strong>{chain ? (chain.ok ? "intact" : "broken") : "n/a"}</strong></div>
        <div className="stat"><span className="stat-label">Rows checked</span><strong>{chain?.checked ?? 0}</strong></div>
        <div className="stat"><span className="stat-label">Packs exported</span><strong>{packs.length}</strong></div>
      </div>
      <Panel title="Audit events" sub="Append-only and hash-chained. Denials are recorded with their reason. Question text is never stored.">
        <div className="table-wrap">
          <table className="table compact">
            <thead><tr><th>#</th><th>Time (UTC)</th><th>Actor</th><th>Action</th><th>Decision</th><th>Reason</th><th>Product</th></tr></thead>
            <tbody>
              {events.map((e, i) => (
                <tr key={e.id} className="fade-in" style={{ animationDelay: `${Math.min(i, 20) * 20}ms` }}>
                  <td>{e.id}</td>
                  <td className="small">{new Date(e.event_time).toISOString().replace("T", " ").slice(0, 19)}</td>
                  <td className="small">{e.actor_id || e.service}</td>
                  <td className="small">{e.action}</td>
                  <td><Badge tone={e.decision === "allow" ? "good" : "bad"}>{e.decision}</Badge></td>
                  <td className="small">{e.reason_code}</td>
                  <td className="small">{e.product_id || ""}</td>
                </tr>
              ))}
              {events.length === 0 && <tr><td colSpan={7}><Empty>No audit events visible to this account.</Empty></td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel title="Evidence packs" sub="Auditor only. Each pack freezes its snapshot and can be reproduced for verification." actions={canExport && (
        <div className="row">
          <Field label="Scope">
            <select value={productId} onChange={(e) => setProductId(e.target.value)}>
              <option value="">all products</option>
              <option value="invops-assistant">invops-assistant</option>
              <option value="retail-complaints">retail-complaints</option>
            </select>
          </Field>
          <button className="btn" onClick={createPack}>Export pack</button>
        </div>)}>
        {!canExport && <p className="muted small">Only the internal auditor can export packs. Sign in as aud-patel.</p>}
        <table className="table compact">
          <thead><tr><th>Pack</th><th>Scope</th><th>Snapshot</th><th>SHA-256</th><th></th></tr></thead>
          <tbody>
            {packs.map((p) => (
              <tr key={p.pack_id}>
                <td>{p.pack_id}</td>
                <td className="small">{p.product_id || "all"}</td>
                <td className="small">{new Date(p.as_of).toISOString().slice(0, 19)}</td>
                <td className="small mono">{p.sha256.slice(0, 20)}…</td>
                <td>
                  <button className="btn ghost small-btn" onClick={() => reverify(p.pack_id)}>Reproduce</button>
                  {verify[p.pack_id] !== undefined && <Badge tone={verify[p.pack_id] ? "good" : "bad"}>{verify[p.pack_id] ? "reproducible" : "differs"}</Badge>}
                </td>
              </tr>
            ))}
            {packs.length === 0 && <tr><td colSpan={5}><Empty>No packs exported yet.</Empty></td></tr>}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
