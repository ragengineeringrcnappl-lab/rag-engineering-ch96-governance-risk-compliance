import React from "react";

export function Panel({ title, sub, actions, children, className = "" }) {
  return (
    <section className={`panel fade-in ${className}`}>
      {(title || actions) && (
        <header className="panel-head">
          <div>
            {title && <h2>{title}</h2>}
            {sub && <p className="muted">{sub}</p>}
          </div>
          {actions && <div className="panel-actions">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

export function Notice({ kind = "info", children }) {
  if (!children) return null;
  return <div className={`notice ${kind} fade-in`} role={kind === "error" ? "alert" : "status"}>{children}</div>;
}

export function Badge({ tone = "neutral", children }) {
  return <span className={`badge ${tone}`}>{children}</span>;
}

export function statusTone(status) {
  if (["pass", "live", "approved", "deployed", "accepted", "resolved", "ok", "waived"].includes(status)) return "good";
  if (["fail", "failed", "critical", "high", "missing", "blocked", "expired", "rejected"].includes(status)) return "bad";
  if (["pending_review", "stale", "in_review", "evidence_pending", "submitted", "requested", "medium", "assessing"].includes(status)) return "warn";
  return "neutral";
}

export function Field({ label, children }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  );
}

export function Empty({ children }) {
  return <p className="empty">{children}</p>;
}
