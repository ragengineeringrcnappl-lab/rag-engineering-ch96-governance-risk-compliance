import React, { useEffect, useState } from "react";
import { control, errorText } from "../api.js";
import { Panel, Notice, Badge, statusTone, Field, Empty } from "../components/UI.jsx";

export default function Incidents({ token, actor }) {
  const [products, setProducts] = useState([]);
  const [incidents, setIncidents] = useState([]);
  const [findings, setFindings] = useState([]);
  const [notice, setNotice] = useState({ kind: "info", text: "" });
  const [form, setForm] = useState({ product_id: "invops-assistant", kind: "near_miss", severity: "medium", summary: "" });

  const load = () => {
    control.incidents(token).then((r) => r.ok && setIncidents(r.data));
    control.findings(token).then((r) => r.ok && setFindings(r.data));
  };
  useEffect(() => { control.products(token).then((r) => r.ok && setProducts(r.data)); load(); }, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  async function report(e) {
    e.preventDefault();
    const res = await control.reportIncident(token, form);
    setNotice(res.ok ? { kind: "good", text: `${res.data.kind.replace("_", " ")} ${res.data.incident_id} logged.${form.severity === "high" || form.severity === "critical" ? " A remediation finding was opened." : ""}` } : { kind: "error", text: errorText(res) });
    load();
  }
  async function resolve(id) {
    const res = await control.resolveIncident(token, id, { resolution: "Prompt rolled back and index re-tested under CTL-DATA-02.", residual_rating: "low" });
    setNotice(res.ok ? { kind: "good", text: `Incident ${id} resolved with residual rating low.` } : { kind: "error", text: errorText(res) });
    load();
  }

  return (
    <div className="stack">
      <h1>Incidents and findings</h1>
      <Notice kind={notice.kind}>{notice.text}</Notice>
      <div className="grid-2">
        <Panel title="Incidents and near misses" sub="Residual rating is recorded when the event is resolved.">
          <table className="table">
            <thead><tr><th>Event</th><th>Severity</th><th>Status</th><th></th></tr></thead>
            <tbody>
              {incidents.map((i, n) => (
                <tr key={i.incident_id} className="fade-in" style={{ animationDelay: `${n * 40}ms` }}>
                  <td><strong>{i.incident_id}</strong> <Badge tone="neutral">{i.kind.replace("_", " ")}</Badge><div className="small">{i.summary}</div></td>
                  <td><Badge tone={statusTone(i.severity)}>{i.severity}</Badge></td>
                  <td><Badge tone={statusTone(i.status)}>{i.status}</Badge>{i.residual_rating && <div className="small muted">residual {i.residual_rating}</div>}</td>
                  <td>{i.status === "open" && <button className="btn ghost small-btn" onClick={() => resolve(i.incident_id)}>Resolve</button>}</td>
                </tr>
              ))}
              {incidents.length === 0 && <tr><td colSpan={4}><Empty>No incidents logged.</Empty></td></tr>}
            </tbody>
          </table>
        </Panel>
        <Panel title="Findings" sub="Expired exceptions, failed evidence, overdue risks and incidents become findings.">
          <div className="evidence-list">
            {findings.map((f, i) => (
              <div key={f.finding_id} className="evidence-row fade-in" style={{ animationDelay: `${i * 40}ms` }}>
                <div><strong className="small">{f.title}</strong><div className="small muted">{f.source_type} · due {f.due_date} · owner {f.owner_id}</div></div>
                <div className="row">
                  <Badge tone={statusTone(f.severity)}>{f.severity}</Badge>
                  {f.overdue ? <Badge tone="bad">overdue</Badge> : <Badge tone={statusTone(f.status)}>{f.status}</Badge>}
                </div>
              </div>
            ))}
            {findings.length === 0 && <Empty>No findings.</Empty>}
          </div>
        </Panel>
      </div>
      <Panel title="Report an incident or near miss" sub="Describe the event without customer personal data.">
        <form className="form-grid" onSubmit={report}>
          <Field label="Product"><select value={form.product_id} onChange={(e) => setForm({ ...form, product_id: e.target.value })}>{products.map((p) => <option key={p.product_id} value={p.product_id}>{p.name}</option>)}</select></Field>
          <Field label="Kind"><select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}><option value="near_miss">near miss</option><option value="incident">incident</option></select></Field>
          <Field label="Severity"><select value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}>{["low", "medium", "high", "critical"].map((s) => <option key={s}>{s}</option>)}</select></Field>
          <Field label="Summary"><textarea required minLength={10} value={form.summary} onChange={(e) => setForm({ ...form, summary: e.target.value })} /></Field>
          <button className="btn" type="submit">Report</button>
        </form>
      </Panel>
    </div>
  );
}
