import React, { useState } from "react";

// Multiple-choice quiz with per-answer feedback. `questions` items: {q, options[], answer (index), why}
export default function Quiz({ questions, topic }) {
  const [picked, setPicked] = useState({});
  const answered = Object.keys(picked).length;
  const correct = questions.filter((q, i) => picked[i] === q.answer).length;
  return (
    <div className="quiz" data-topic={topic}>
      {questions.map((q, i) => {
        const choice = picked[i];
        const done = choice !== undefined;
        return (
          <fieldset key={i} className="question fade-in" style={{ animationDelay: `${i * 60}ms` }}>
            <legend>{i + 1}. {q.q}</legend>
            {q.options.map((opt, j) => (
              <label key={j} className={`option ${done && j === q.answer ? "right" : ""} ${done && choice === j && j !== q.answer ? "wrong" : ""}`}>
                <input type="radio" name={`${topic}-${i}`} disabled={done} onChange={() => setPicked({ ...picked, [i]: j })} />
                <span>{opt}</span>
              </label>
            ))}
            {done && (
              <p className={`feedback ${choice === q.answer ? "ok" : "no"}`}>
                {choice === q.answer ? "Correct. " : "Not quite. "}{q.why}
              </p>
            )}
          </fieldset>
        );
      })}
      <div className="quiz-score" aria-live="polite">
        Answered {answered} of {questions.length}. Score {correct}.
        {answered === questions.length && <strong> {correct === questions.length ? "Well done, all correct." : "Review the explanations and try again."}</strong>}
      </div>
    </div>
  );
}
