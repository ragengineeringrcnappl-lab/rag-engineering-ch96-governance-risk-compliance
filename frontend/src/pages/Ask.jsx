import React, { useEffect, useState } from "react";
import { data, errorText } from "../api.js";
import { Panel, Notice, Badge, statusTone, Field, Empty } from "../components/UI.jsx";

export default function Ask({ token, actor }) {
  const [products, setProducts] = useState([]);
  const [productId, setProductId] = useState("invops-assistant");
  const [question, setQuestion] = useState("What is the custodian cut-off for same-day settlement instructions?");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => { data.products(token).then((r) => r.ok && setProducts(r.data)); }, [token]);

  async function ask(e) {
    e.preventDefault();
    setBusy(true); setError("");
    const res = await data.ask(token, productId, question);
    setBusy(false);
    setResult(res.data);
    if (!res.ok && res.status !== 409 && res.status !== 403 && res.status !== 422) setError(errorText(res));
  }

  const selected = products.find((p) => p.product_id === productId);
  return (
    <div className="stack">
      <h1>Ask the governed knowledge base</h1>
      <p className="muted">Answers come only from a live product whose gate passes, from sources approved for that product and readable at your clearance. Refusals are audited without the question text.</p>
      <div className="grid-2">
        <Panel title="Question" sub={`Signed in as ${actor.user_id} · cohort ${actor.cohorts.join(", ") || "none"} · clearance ${actor.clearance}`}>
          <form onSubmit={ask} className="form-grid">
            <Field label="Product">
              <select aria-label="product" value={productId} onChange={(e) => setProductId(e.target.value)}>
                {products.map((p) => <option key={p.product_id} value={p.product_id}>{p.name} {p.gate_passed ? "" : "(blocked)"}</option>)}
              </select>
            </Field>
            <Field label="Question"><textarea aria-label="question" rows={3} value={question} onChange={(e) => setQuestion(e.target.value)} /></Field>
            <button className="btn" type="submit" disabled={busy}>{busy ? "Checking gate…" : "Ask"}</button>
          </form>
          {selected && (
            <div className="detail small">
              <div className="row between"><span>Lifecycle</span><Badge tone={statusTone(selected.lifecycle_state)}>{selected.lifecycle_state}</Badge></div>
              <div className="row between"><span>Gate</span><Badge tone={selected.gate_passed ? "good" : "bad"}>{selected.gate_passed ? "passed" : "blocked"}</Badge></div>
              {selected.blockers.slice(0, 3).map((b) => <div key={b} className="muted">· {b}</div>)}
            </div>
          )}
          <Notice kind="error">{error}</Notice>
        </Panel>
        <Panel title="Governed answer" sub="Identity, gate, lineage-restricted retrieval, cited generation, citation check, audit">
          {!result && <Empty>Ask a question to see the governed path.</Empty>}
          {result && (
            <div className="fade-in">
              <div className="row between">
                <Badge tone={result.allowed ? "good" : "bad"}>{result.allowed ? "answered" : "refused"}</Badge>
                <span className="small muted">{result.reason_code} · {result.request_id}</span>
              </div>
              {result.answer && <p className="answer">{result.answer}</p>}
              {result.citations?.length > 0 && (
                <>
                  <h3>Citations</h3>
                  <ul className="citations">
                    {result.citations.map((c, i) => (
                      <li key={`${c.source_id}-${i}`} className="fade-in" style={{ animationDelay: `${i * 80}ms` }}>
                        <strong>{c.title}</strong> <Badge tone="neutral">{c.classification}</Badge> <span className="muted small">chunk {c.chunk_index} · score {c.score}</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {result.gate && (
                <>
                  <h3>Gate at the moment of the question</h3>
                  <ul className="checklist">
                    {result.gate.checks.map((c, i) => (
                      <li key={c.control_id} className="fade-in" style={{ animationDelay: `${i * 40}ms` }}>
                        <Badge tone={statusTone(c.status)}>{c.status}</Badge> {c.control_id}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
