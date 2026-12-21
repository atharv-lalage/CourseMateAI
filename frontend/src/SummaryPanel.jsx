import { useEffect, useState } from "react";
import { AlignLeft, BookOpen, ChartNoAxesColumn, Check, ChevronDown, CircleHelp, Copy, History, Lightbulb, List, LoaderCircle, RefreshCw, WandSparkles } from "lucide-react";
import illustration from "./summary.svg";

function pages(concept) {
  const numbers = concept.source_pages || [];
  return numbers.length ? (numbers.length === 1 ? "Page " : "Pages ") + numbers.join(", ") : "";
}

function CopySummary({ guide }) {
  const [status, setStatus] = useState("");
  useEffect(() => {
    if (!status) return;
    const timer = setTimeout(() => setStatus(""), 2200);
    return () => clearTimeout(timer);
  }, [status]);

  async function copy() {
    const list = items => items.map(item => "- " + item).join("\n");
    try {
      await navigator.clipboard.writeText([
        guide.title, guide.summary,
        ...(guide.concepts || []).map(item => [
          item.title, pages(item), item.explanation, item.example && "Example — " + item.example,
        ].filter(Boolean).join("\n")),
        (guide.concepts ? "Quick revision" : "Key topics") + "\n" + list(guide.key_topics),
        "Study tips\n" + list(guide.study_tips),
        ...(guide.self_check || []).map(item => item.question + "\n" + item.answer),
      ].join("\n\n"));
      setStatus("Copied");
    } catch {
      setStatus("Copy failed");
    }
  }

  return (
    <button type="button" onClick={copy} aria-label="Copy summary" title="Copy summary">
      {status === "Copied" ? <Check size={17} /> : <Copy size={17} />}
      <span aria-live="polite">{status || "Copy"}</span>
    </button>
  );
}

function Guide({ guide }) {
  return (
    <article className="summary-guide">
      <header>
        <div className="summary-level"><ChartNoAxesColumn size={16} />{guide.difficulty}</div>
        <h3>{guide.title}</h3>
      </header>
      <div className="summary-body">
        <section>
          <h4><AlignLeft size={19} /> Overview</h4>
          <p>{guide.summary}</p>
        </section>
        {guide.concepts?.length > 0 && <section>
          <h4><BookOpen size={19} /> Key concepts</h4>
          {guide.concepts.map((item, i) => <div className="guide-concept" key={i}>
            <div><h5>{item.title}</h5>{pages(item) && <small>{pages(item)}</small>}</div>
            <p>{item.explanation}</p>
            {item.example && <p className="guide-example"><strong>Example</strong> {item.example}</p>}
          </div>)}
        </section>}
        <section className={guide.concepts ? "guide-revision" : undefined}>
          <h4><List size={19} /> {guide.concepts ? "Quick revision" : "Key topics"}</h4>
          <ul>{guide.key_topics.map((topic, i) => <li key={i}>{topic}</li>)}</ul>
        </section>
        <section>
          <h4><Lightbulb size={19} /> Study tips</h4>
          <ol>{guide.study_tips.map((tip, i) => <li key={i}>{tip}</li>)}</ol>
        </section>
        {guide.self_check?.length > 0 && <section className="guide-recall">
          <h4><CircleHelp size={19} /> Test yourself</h4>
          <p>Try answering from memory, then select a question to check your answer.</p>
          {guide.self_check.map((item, i) => <details key={i}>
            <summary>{item.question}<ChevronDown size={18} /></summary>
            <p>{item.answer}</p>
          </details>)}
        </section>}
      </div>
    </article>
  );
}

export default function SummaryPanel({ history, summary, generating, disabled, onGenerate, onSelect }) {
  const current = summary || history[0];
  const guide = current?.payload;
  const generate = (
    <button className="primary-button" onClick={onGenerate} disabled={disabled}>
      {generating ? <LoaderCircle className="summary-spinner" size={18} /> :
        guide ? <RefreshCw size={16} /> : <WandSparkles size={18} />}
      {generating ? "Generating…" : guide ? "Regenerate" : "Generate summary"}
    </button>
  );

  return (
    <section className="summary-panel" aria-label="Document summary" aria-busy={generating}>
      {!guide ? (
        <div className="summary-start">
          <div>
            <span className="eyebrow"><BookOpen size={16} /> Study guide</span>
            <h2>Document summary</h2>
            <p>Understand the main ideas, revise key facts and test yourself with questions from your PDF.</p>
            {generate}
            <small role="status">{generating ? "Reading your notes and preparing your guide…" : "Uses up to 20 passages sampled across your PDF."}</small>
          </div>
          <img src={illustration} alt="" />
        </div>
      ) : (
        <>
          <div className="summary-toolbar">
            <h2><BookOpen size={21} /> Summary</h2>
            <div className="summary-actions">
              {history.length > 0 && <details className="summary-history">
                <summary><History size={17} /> Saved ({history.length}) <ChevronDown size={14} /></summary>
                <div>
                  {history.map(asset => (
                    <button key={asset.id} disabled={generating} aria-pressed={asset.id === current.id}
                      onClick={event => {
                        onSelect(asset);
                        event.currentTarget.closest("details").open = false;
                      }}>
                      <strong>{asset.payload.title}</strong>
                      <small>{new Date(asset.created_at).toLocaleString()}</small>
                    </button>
                  ))}
                </div>
              </details>}
              <CopySummary key={current?.id} guide={guide} />
              {generate}
            </div>
          </div>
          <Guide key={current?.id} guide={guide} />
          <p className="summary-note">Based on up to 20 passages sampled across your PDF. Check the original for details.</p>
        </>
      )}
    </section>
  );
}
