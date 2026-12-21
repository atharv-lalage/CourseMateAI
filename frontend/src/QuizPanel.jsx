import { useRef, useState } from "react";
import { ArrowDown, Check, ChevronDown, CircleCheck, CircleMinus, CircleX, ClipboardCheck, FileText, History, LoaderCircle, Plus, RotateCcw, Sparkles } from "lucide-react";
import artwork from "./quiz.svg";

function QuizSetup({ onGenerate, onCancel, disabled, generating }) {
  const [count, setCount] = useState(5);
  return (
    <div className="deck-setup">
      <div>
        <span className="eyebrow"><ClipboardCheck size={16} /> Knowledge check</span>
        <h2>Create a quiz</h2>
        <p>Apply what you learned, check the reasoning behind each answer and retry missed questions.</p>
        <fieldset disabled={disabled}>
          <legend>Number of questions</legend>
          <div className="deck-count">
            {[3, 5, 8, 10, 15].map(size => (
              <label key={size}>
                <input type="radio" name="quiz-size" checked={count === size} onChange={() => setCount(size)} />
                <span>{size}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="deck-create">
          <button className="primary-button" onClick={() => onGenerate(count)} disabled={disabled}>
            {generating ? <LoaderCircle className="deck-spinner" size={18} /> : <Sparkles size={18} />}
            {generating ? "Creating quiz…" : "Generate quiz"}
          </button>
          {onCancel && <button disabled={generating} onClick={onCancel}>Cancel</button>}
        </div>
        <small role="status">{generating ? "Preparing questions and explanations…" : "Uses up to 20 passages sampled across your PDF."}</small>
      </div>
      <img src={artwork} alt="" />
    </div>
  );
}

function Question({ item, index, answer, onChange, correct, disabled }) {
  const choice = item.question_type === "multiple_choice";
  const answered = Boolean(answer.trim());
  const reviewing = correct !== undefined;
  const pages = [...new Set(item.source_pages)];
  const title = "quiz-question-" + index;
  return (
    <article className="quiz-question" aria-labelledby={title}>
      <div className="quiz-meta">
        <span className="quiz-number">{index + 1}</span>
        {choice ? "Multiple choice" : "Short answer"}
        <span className={`deck-level ${item.difficulty}`}>{item.difficulty}</span>
      </div>
      <h3 id={title}>{item.question}</h3>
      {choice ? (
        <div className="quiz-options" role="radiogroup" aria-labelledby={title}>
          {item.options.map((option, i) => (
            <label key={i} className={`quiz-option ${reviewing && option === item.correct_answer ? "quiz-right" : reviewing && answer === option ? "quiz-wrong" : ""}`}>
              <input type="radio" name={title} value={option} checked={answer === option}
                disabled={disabled} onChange={() => onChange(option)} />
              <span aria-hidden="true">{String.fromCharCode(65 + i)}</span>
              <span>{option}</span>
              {reviewing && option === item.correct_answer ? <CircleCheck aria-hidden="true" size={18} /> :
                answer === option && (reviewing ? <CircleX aria-hidden="true" size={18} /> : <Check aria-hidden="true" size={18} />)}
            </label>
          ))}
        </div>
      ) : (
        <textarea rows={2} value={answer} aria-labelledby={title} disabled={disabled}
          onChange={event => onChange(event.target.value)} placeholder="Enter a term, number or short phrase…" />
      )}
      {reviewing && (
        <div className={`quiz-feedback ${correct ? "correct" : ""}`}>
          <strong>{correct ? <CircleCheck size={17} /> : answered ? <CircleX size={17} /> : <CircleMinus size={17} />}
            {correct ? "Correct" : answered ? (choice ? "Incorrect" : "Answer didn’t match") : "Unanswered"}
          </strong>
          {!correct && <p><b>Expected answer</b> {item.correct_answer}</p>}
          <p><b>Why this works</b> {item.explanation}</p>
          {!correct && item.common_mistake && <p><b>Watch out for</b> {item.common_mistake}</p>}
        </div>
      )}
      {pages.length > 0 && <small><FileText size={14} /> {pages.length === 1 ? "Page" : "Pages"} {pages.join(", ")}</small>}
    </article>
  );
}

export default function QuizPanel({ history, active, onSelect, onGenerate, onScore, disabled, pending, hidden }) {
  const [creating, setCreating] = useState(false);
  const [answers, setAnswers] = useState({});
  const [submission, setSubmission] = useState(null);
  const [practice, setPractice] = useState(null);
  const start = useRef(null);
  const list = useRef(null);
  const current = active || history[0];
  const questions = practice || current?.payload.questions || [];
  const firstMissing = questions.findIndex((_, i) => !answers[i]?.trim());
  const answered = questions.filter((_, i) => answers[i]?.trim()).length;
  // Only display a result for the exact attempt sent to the server.
  const score = submission?.answers === answers && submission.quiz === current?.id ? submission.result : null;
  const missed = score ? questions.filter((_, i) => !score.correct_answers.includes(i)) : [];
  const topics = [...new Set(missed.map(item => item.topic).filter(Boolean))];

  function reset(subset = null) {
    setPractice(subset);
    setAnswers({});
    setSubmission(null);
    setCreating(false);
    start.current?.scrollIntoView({ block: "nearest" });
  }

  async function submit(event) {
    event.preventDefault();
    if (disabled) return;
    const result = await onScore({ questions }, answers);
    if (result) {
      setSubmission({ answers, quiz: current.id, result });
      start.current?.scrollIntoView({ block: "nearest" });
    }
  }

  if (hidden) return null;
  if (creating || !current) {
    return <section className="quiz-panel" aria-label="Quiz">
      <QuizSetup disabled={disabled} generating={pending === "generate"} onCancel={current ? () => setCreating(false) : null}
        onGenerate={async count => { if (await onGenerate(count)) reset(); }} />
    </section>;
  }

  return (
    <section className="quiz-panel" aria-label="Quiz">
      <div className="deck-toolbar" ref={start}>
        <h2><ClipboardCheck size={22} /> Quiz</h2>
        {history.length > 0 && (
          <label className="deck-saved">
            <History size={17} /> Saved ({history.length}) <ChevronDown size={15} />
            <select aria-label="Saved quizzes" value={current.id || ""} disabled={disabled}
              onChange={event => {
                onSelect(history.find(item => item.id === event.target.value));
                reset();
              }}>
              {!current.id && <option value="">Current quiz</option>}
              {history.map(item => <option key={item.id} value={item.id}>
                {item.payload.questions.length} questions · {new Date(item.created_at).toLocaleString()}
              </option>)}
            </select>
          </label>
        )}
        <button className="primary-button" disabled={disabled} onClick={() => setCreating(true)}><Plus size={17} /> New quiz</button>
      </div>
      <form onSubmit={submit}>
        <div className="quiz-progress">
          <div role="status">
            {score ? <><strong>Score: {score.score}/{score.total}</strong> · {score.percentage}% correct</>
              : <><strong>{answered} of {questions.length}</strong> answered</>}
          </div>
          {score ? <button type="button" onClick={() => reset()}><RotateCcw size={16} /> {practice ? "Full quiz" : "Retry"}</button> :
            firstMissing >= 0 && <button type="button" onClick={() => {
              const question = list.current.children[firstMissing];
              question.scrollIntoView({ block: "start" });
              question.querySelector("input,textarea").focus({ preventScroll: true });
            }}>Unanswered <ArrowDown size={16} /></button>}
          <div className="quiz-track"><span style={{ width: (score ? score.percentage : answered / questions.length * 100) + "%" }} /></div>
        </div>
        {(score || practice) && <div className="quiz-review">
          <div>
            <h3>{practice ? "Missed questions practice" : missed.length ? "Review your mistakes" : "All answers correct"}</h3>
            {score && <p>{score.score} correct · {answered - score.score} incorrect · {questions.length - answered} skipped</p>}
            {topics.length > 0 && <p><b>Revisit</b> {topics.join(" · ")}</p>}
            {score && !missed.length && practice && <p>You answered every question in this round correctly.</p>}
            {!score && <p>Try these again from memory. This round has its own score.</p>}
          </div>
          {missed.length > 0 && <button type="button" className="primary-button" onClick={() => reset(missed)}>
            <RotateCcw size={16} /> Retry missed ({missed.length})
          </button>}
          {!score && <button type="button" disabled={disabled} onClick={() => reset()}>Full quiz</button>}
        </div>}
        <div className="quiz-list" ref={list}>
          {questions.map((item, index) => (
            <Question key={index} item={item} index={index} answer={answers[index] || ""} disabled={disabled}
              correct={score?.correct_answers.includes(index)}
              onChange={value => setAnswers(previous => ({ ...previous, [index]: value }))} />
          ))}
        </div>
        {!score && <div className="quiz-submit">
          <span>{firstMissing < 0 ? "All questions answered." : "Unanswered questions count as incorrect."}</span>
          <button className="primary-button" type="submit" disabled={disabled}>
            <ClipboardCheck size={18} /> {pending === "score" ? "Scoring…" : "Submit quiz"}
          </button>
        </div>}
      </form>
    </section>
  );
}
