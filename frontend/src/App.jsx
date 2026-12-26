import React, { useState } from "react";
import { control, errorText } from "./api.js";
import { Notice } from "./components/UI.jsx";
import Posture from "./pages/Posture.jsx";
import Products from "./pages/Products.jsx";
import Controls from "./pages/Controls.jsx";
import Risks from "./pages/Risks.jsx";
import Exceptions from "./pages/Exceptions.jsx";
import Changes from "./pages/Changes.jsx";
import Incidents from "./pages/Incidents.jsx";
import Approvals from "./pages/Approvals.jsx";
import Ask from "./pages/Ask.jsx";
import Audit from "./pages/Audit.jsx";
import ApiReference from "./pages/ApiReference.jsx";
import { About, Glossary, Tools, CodeTour } from "./pages/KnowledgeBase.jsx";
import CheckUnderstanding from "./pages/CheckUnderstanding.jsx";

export const DEMO_USERS = [
  { id: "prod-lin", label: "Lena Ortiz · product owner (investment ops)" },
  { id: "prod-kumar", label: "Ravi Kumar · product owner (retail)" },
  { id: "ctl-owen", label: "Maya Owen · control owner" },
  { id: "risk-novak", label: "Dana Novak · risk approver" },
  { id: "comp-diaz", label: "Elena Diaz · compliance officer" },
  { id: "sec-reyes", label: "Tomas Reyes · infosec lead (restricted)" },
  { id: "steward-park", label: "Grace Park · data steward" },
  { id: "plat-ops", label: "Sam Wu · platform owner" },
  { id: "aud-patel", label: "Priya Patel · internal auditor" },
  { id: "analyst-hale", label: "Noah Hale · analyst (investment ops)" },
  { id: "agent-zoe", label: "Zoe Mensah · contact-centre agent (retail)" },
  { id: "outsider-moss", label: "Ken Moss · wealth desk (no cohort)" },
];

const WORKSPACE = [
  { key: "posture", label: "Dashboard", icon: "◉", view: Posture },
  { key: "products", label: "Products", icon: "▣", view: Products },
  { key: "controls", label: "Controls & evidence", icon: "☑", view: Controls },
  { key: "risks", label: "Risk register", icon: "⚠", view: Risks },
  { key: "exceptions", label: "Exceptions", icon: "⏳", view: Exceptions },
  { key: "changes", label: "Change reviews", icon: "⇄", view: Changes },
  { key: "incidents", label: "Incidents & findings", icon: "✚", view: Incidents },
  { key: "approvals", label: "Approvals", icon: "✔", view: Approvals },
  { key: "ask", label: "Ask (governed)", icon: "?", view: Ask },
  { key: "audit", label: "Audit trail & packs", icon: "☰", view: Audit },
  { key: "api", label: "API reference", icon: "</>", view: ApiReference },
];
const KB = [
  { key: "kb-about", label: "About this Project", icon: "ⓘ", view: About },
  { key: "kb-glossary", label: "Term Glossary", icon: "Aa", view: Glossary },
  { key: "kb-tools", label: "Tools & Frameworks", icon: "⚙", view: Tools },
  { key: "kb-code", label: "Explain the Code", icon: "{ }", view: CodeTour },
];
const LAST = { key: "check", label: "Check My Understanding", icon: "✎", view: CheckUnderstanding };
const ALL = [...WORKSPACE, ...KB, LAST];

export default function App() {
  const [view, setView] = useState("posture");
  const [session, setSession] = useState(null);
  const [loginError, setLoginError] = useState("");
  const [menuOpen, setMenuOpen] = useState(true);

  async function signIn(id) {
    const res = await control.login(id);
    if (res.ok) { setSession(res.data); setLoginError(""); }
    else { setSession(null); setLoginError(errorText(res)); }
  }

  const current = ALL.find((v) => v.key === view) || WORKSPACE[0];
  const View = current.view;
  const actor = session ? { user_id: session.user_id, roles: session.roles, cohorts: session.cohorts, clearance: session.clearance, domain: session.domain } : null;

  const navItem = (item) => (
    <button key={item.key} className={`nav-item ${view === item.key ? "active" : ""}`} onClick={() => setView(item.key)}>
      <span className="nav-icon">{item.icon}</span>
      <span>{item.label}</span>
    </button>
  );

  return (
    <div className={`shell ${menuOpen ? "" : "collapsed"}`}>
      <aside className="sidebar">
        <div className="brand">
          <div className="logo">GRC</div>
          <div>
            <div className="brand-title">Governance Workbench</div>
            <div className="brand-sub">Chapter 96 · financial services</div>
          </div>
        </div>
        <nav aria-label="workspace">
          <div className="nav-group">Workspace</div>
          {WORKSPACE.map(navItem)}
          <div className="nav-group">Knowledge Base</div>
          {KB.map(navItem)}
          <div className="nav-group">Practice</div>
          {navItem(LAST)}
        </nav>
      </aside>
      <main className="main">
        <header className="topbar">
          <button className="btn ghost" aria-label="toggle menu" onClick={() => setMenuOpen(!menuOpen)}>☰</button>
          <div className="signin">
            <label>
              <span className="muted small">Demo identity (synthetic)</span>
              <select aria-label="demo identity" value={session?.user_id || ""} onChange={(e) => e.target.value && signIn(e.target.value)}>
                <option value="">sign in as…</option>
                {DEMO_USERS.map((u) => <option key={u.id} value={u.id}>{u.label}</option>)}
              </select>
            </label>
            {session && (
              <div className="chips">
                <span className="chip good">{session.user_id}</span>
                {session.roles.map((r) => <span key={r} className="chip">{r}</span>)}
                <span className="chip">clearance {session.clearance}</span>
              </div>
            )}
          </div>
        </header>
        <Notice kind="error">{loginError}</Notice>
        {!session && view !== "kb-about" && view !== "kb-glossary" && view !== "kb-tools" && view !== "kb-code" && view !== "check" && (
          <div className="welcome fade-in">
            <h1>Financial services RAG governance</h1>
            <p>Choose a synthetic identity above to sign in. Knowledge Base and Check My Understanding work without signing in.</p>
          </div>
        )}
        {(session || view.startsWith("kb-") || view === "check") && <View token={session?.access_token} actor={actor || { user_id: "", roles: [], cohorts: [], clearance: "public" }} />}
      </main>
    </div>
  );
}
