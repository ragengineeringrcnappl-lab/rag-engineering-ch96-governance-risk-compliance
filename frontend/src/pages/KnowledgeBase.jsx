import React, { useState } from "react";
import { ABOUT, GLOSSARY, TOOLS, CODE_STEPS } from "../content/kb.js";
import { Panel, Badge } from "../components/UI.jsx";
import Architecture from "../components/Architecture.jsx";

export function About() {
  return (
    <div className="stack">
      <div className="hero fade-in">
        <div>
          <h1>{ABOUT.title}</h1>
          <p className="muted">{ABOUT.chapter}</p>
          <p>{ABOUT.summary}</p>
          <p className="small"><strong>Domain:</strong> {ABOUT.domain}</p>
        </div>
      </div>
      <Panel title="Personas and what each may do">
        <div className="cards">
          {ABOUT.personas.map(([name, text], i) => (
            <div key={name} className="card fade-in" style={{ animationDelay: `${i * 60}ms` }}><strong>{name}</strong><p className="small">{text}</p></div>
          ))}
        </div>
      </Panel>
      <Panel title="Acceptance criteria and where they are enforced">
        <table className="table">
          <thead><tr><th>Criterion</th><th>How it is enforced</th></tr></thead>
          <tbody>{ABOUT.acceptance.map(([c, h]) => <tr key={c}><td>{c}</td><td className="small">{h}</td></tr>)}</tbody>
        </table>
      </Panel>
      <div className="grid-2">
        <Panel title="Learner lab">
          <ol className="steps">{ABOUT.learnerLab.map((s) => <li key={s}>{s}</li>)}</ol>
        </Panel>
        <Panel title="Limitations (stated honestly)">
          <ul className="blockers">{ABOUT.limitations.map((s) => <li key={s}>{s}</li>)}</ul>
        </Panel>
      </div>
      <Panel title="Architecture"><Architecture /></Panel>
    </div>
  );
}

export function Glossary() {
  const [filter, setFilter] = useState("");
  const rows = GLOSSARY.filter(([t, d]) => (t + d).toLowerCase().includes(filter.toLowerCase()));
  return (
    <div className="stack">
      <h1>Term Glossary</h1>
      <input aria-label="filter glossary" className="search" placeholder="Filter terms" value={filter} onChange={(e) => setFilter(e.target.value)} />
      <div className="cards">
        {rows.map(([term, def], i) => (
          <div key={term} className="card glossary fade-in" style={{ animationDelay: `${Math.min(i, 12) * 30}ms` }}>
            <strong>{term}</strong><p className="small">{def}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

export function Tools() {
  return (
    <div className="stack">
      <h1>Tools &amp; Frameworks</h1>
      <p className="muted">Every technology used in this project, what it does here, and the file where it lives.</p>
      <table className="table">
        <thead><tr><th>Tool</th><th>What it does here</th><th>Where in the code</th></tr></thead>
        <tbody>
          {TOOLS.map((t, i) => (
            <tr key={t.name} className="fade-in" style={{ animationDelay: `${i * 25}ms` }}>
              <td><strong>{t.name}</strong></td><td className="small">{t.use}</td><td className="small mono">{t.where}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function CodeTour() {
  const [step, setStep] = useState(0);
  const current = CODE_STEPS[step];
  return (
    <div className="stack">
      <h1>Explain the Code</h1>
      <p className="muted">One governed question, followed through the files. Step through it, or read the list.</p>
      <div className="tour">
        <ol className="tour-steps">
          {CODE_STEPS.map((s, i) => (
            <li key={s.title}>
              <button className={`tour-btn ${i === step ? "active" : ""}`} onClick={() => setStep(i)}>
                <Badge tone={i === step ? "good" : "neutral"}>{i + 1}</Badge> {s.title}
              </button>
            </li>
          ))}
        </ol>
        <Panel className="tour-detail" title={`Step ${step + 1}: ${current.title}`}>
          <p>{current.body}</p>
          <p className="mono small">{current.file}</p>
          <div className="row">
            <button className="btn ghost" disabled={step === 0} onClick={() => setStep(step - 1)}>Previous</button>
            <button className="btn" disabled={step === CODE_STEPS.length - 1} onClick={() => setStep(step + 1)}>Next</button>
          </div>
        </Panel>
      </div>
      <Panel title="Other write paths in the code">
        <ul className="blockers">
          <li><span className="mono">product_registry_agent.transition</span>: legal lifecycle moves; a move to live runs gate_facts and evaluate_gate.</li>
          <li><span className="mono">exception_agent.decide</span>: SoD refusals raise GovError and are audited by governed().</li>
          <li><span className="mono">change_agent.submit / deploy</span>: reassessment map, supersession of evidence, deploy requires reassessed evidence.</li>
          <li><span className="mono">audit_pack_agent.create / verify</span>: canonical JSON, SHA-256, reproducibility check.</li>
        </ul>
      </Panel>
    </div>
  );
}
