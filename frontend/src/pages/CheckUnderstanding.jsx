import React, { useState } from "react";
import { QUIZ } from "../content/quiz.js";
import Quiz from "../components/Quiz.jsx";

const TOPICS = [
  ["about", "About this Project"],
  ["glossary", "Term Glossary"],
  ["tools", "Tools & Frameworks"],
  ["code", "Explain the Code"],
];

export default function CheckUnderstanding() {
  const [topic, setTopic] = useState("about");
  const [attempt, setAttempt] = useState(0);
  return (
    <div className="stack">
      <h1>Check My Understanding</h1>
      <p className="muted">Eight questions per topic. Choose an answer to see feedback. Answers are not stored.</p>
      <div className="tabs" role="tablist">
        {TOPICS.map(([key, label]) => (
          <button key={key} role="tab" aria-selected={topic === key} className={`tab ${topic === key ? "active" : ""}`} onClick={() => { setTopic(key); setAttempt(attempt + 1); }}>
            {label} <span className="muted small">({QUIZ[key].length})</span>
          </button>
        ))}
      </div>
      <Quiz key={`${topic}-${attempt}`} topic={topic} questions={QUIZ[topic]} />
    </div>
  );
}
