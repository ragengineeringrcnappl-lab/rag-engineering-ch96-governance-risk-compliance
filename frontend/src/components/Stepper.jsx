import React from "react";

export const LIFECYCLE = ["draft", "assessing", "evidence_pending", "in_review", "approved", "live"];

// Animated lifecycle stepper. The current state pulses; completed steps fill in.
export default function Stepper({ state }) {
  const idx = LIFECYCLE.indexOf(state);
  return (
    <ol className="stepper" aria-label="lifecycle">
      {LIFECYCLE.map((step, i) => (
        <li key={step} className={i < idx ? "done" : i === idx ? "current" : "todo"} style={{ animationDelay: `${i * 80}ms` }}>
          <span className="dot" />
          <span className="step-label">{step.replace("_", " ")}</span>
        </li>
      ))}
      {state === "retired" && <li className="current retired"><span className="dot" /><span className="step-label">retired</span></li>}
    </ol>
  );
}
