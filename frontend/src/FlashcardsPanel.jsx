import { useState } from "react";
import { ArrowLeft, ArrowRight, ChevronDown, FileText, History, Layers, List, LoaderCircle, Plus, RotateCcw, RotateCw, Shuffle, Sparkles } from "lucide-react";
import artwork from "./flashcards.svg";

function cardsOf(asset) {
  const payload = asset?.payload;
  return payload?.flashcards || payload?.cards || payload || [];
}

function DeckSetup({ count, setCount, disabled, generating, onGenerate, onCancel }) {
  return (
    <div className="deck-setup">
      <div>
        <span className="eyebrow"><Layers size={16} /> Practice</span>
        <h2>Create flashcards</h2>
        <p>Recall the answer, check the explanation and practise the cards you missed.</p>
        <fieldset disabled={disabled}>
          <legend>Number of cards</legend>
          <div className="deck-count">
            {[3, 5, 8, 10, 15].map(size => (
              <label key={size}>
                <input type="radio" name="deck-size" checked={count === size} value={size} onChange={() => setCount(size)} />
                <span>{size}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="deck-create">
          <button className="primary-button" onClick={() => onGenerate(count)} disabled={disabled}>
            {generating ? <LoaderCircle className="deck-spinner" size={18} /> : <Sparkles size={18} />}
            {generating ? "Creating cards…" : "Generate cards"}
          </button>
          {onCancel && <button disabled={generating} onClick={onCancel}>Cancel</button>}
        </div>
        <small role="status">{generating ? "Reading your notes and building your set…" : "Uses up to 20 passages sampled across your PDF."}</small>
      </div>
      <img src={artwork} alt="" />
    </div>
  );
}

function CardInfo({ card }) {
  const pages = [...new Set(card.source_pages || [])];
  return (
    <span className="deck-meta">
      <span className={`deck-level ${card.difficulty}`}>{card.difficulty}</span>
      {pages.length > 0 && <span><FileText size={14} /> {pages.length === 1 ? "Page" : "Pages"} {pages.join(", ")}</span>}
    </span>
  );
}

function Practice({ cards }) {
  const [order, setOrder] = useState(() => cards.map((_, i) => i));
  const [index, setIndex] = useState(0);
  const [revealed, setRevealed] = useState(false);
  const [list, setList] = useState(false);
  const [ratings, setRatings] = useState({});
  const [finished, setFinished] = useState(false);
  const card = cards[order[index]];
  const last = index === order.length - 1;
  const missed = order.filter(id => ratings[id] === "again");
  const rated = Object.keys(ratings).length;

  function startRound(ids) {
    setOrder(ids);
    setRatings({});
    setFinished(false);
    goTo(0);
  }

  function rate(choice) {
    const updated = { ...ratings, [order[index]]: choice };
    setRatings(updated);
    // Include skipped cards, even after shuffling or going back.
    for (let step = 1; step < order.length; step++) {
      const next = (index + step) % order.length;
      if (!updated[order[next]]) {
        goTo(next);
        return;
      }
    }
    setFinished(true);
  }

  function goTo(position) {
    setIndex(position);
    setRevealed(false);
  }

  function shuffle() {
    const next = [...order];
    for (let i = next.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [next[i], next[j]] = [next[j], next[i]];
    }
    const fresh = next.findIndex(id => !ratings[id] && id !== order[index]);
    const first = fresh >= 0 ? fresh : next.findIndex(id => !ratings[id]);
    [next[0], next[first]] = [next[first], next[0]];
    setOrder(next);
    goTo(0);
  }

  if (finished) {
    return <div className="deck-study deck-results">
      <h3 role="status">{missed.length ? "Round complete" : "You recalled every card this round!"}</h3>
      <p>{order.length - missed.length} of {order.length} marked “Got it”</p>
      {missed.length > 0 && <button className="primary-button" onClick={() => startRound(missed)}>
        <RotateCcw size={16} /> Review missed ({missed.length})
      </button>}
      <button onClick={() => startRound(cards.map((_, i) => i))}>Practise full set</button>
    </div>;
  }

  return (
    <div className="deck-study">
      <div className="deck-tools">
        <strong aria-live="polite">{list ? `${order.length} cards` : `Card ${index + 1} of ${order.length}`}</strong>
        {!list && <button onClick={shuffle} disabled={order.length < 2} aria-label="Shuffle cards" title="Shuffle cards">
          <Shuffle size={17} /><span>Shuffle</span>
        </button>}
        <button onClick={() => setList(!list)}>
          {list ? <Layers size={17} /> : <List size={17} />}{list ? "Practice" : "All cards"}
        </button>
      </div>
      {list ? (
        <div className="deck-list">
          {order.map(i => (
            <article key={i}>
              <CardInfo card={cards[i]} />
              <h3>{cards[i].question}</h3>
              <p>{cards[i].answer}</p>
              {cards[i].explanation && <p><strong>Explanation</strong> {cards[i].explanation}</p>}
            </article>
          ))}
        </div>
      ) : (
        <>
          <div aria-hidden="true" className="deck-track"><div style={{ width: `${100 * (index + 1) / order.length}%` }} /></div>
          <button className={`deck-face ${revealed ? "revealed" : ""}`} onClick={() => setRevealed(!revealed)}
            aria-pressed={revealed} aria-label={revealed ? "Show question" : "Show answer"} aria-describedby="deck-content">
            <CardInfo card={card} />
            <span className="deck-content" id="deck-content" aria-live="polite">
              <span className="eyebrow">{revealed ? "Answer" : "Question"}</span>
              <span key={order[index] + "-" + revealed}>{revealed ? card.answer : card.question}</span>
              {revealed && card.explanation && <span className="deck-explanation">{card.explanation}</span>}
            </span>
            <span className="deck-flip"><RotateCw size={16} />{revealed ? "Show question" : "Show answer"}</span>
          </button>
          {!revealed && card.hint && <details className="deck-hint" key={order[index]}>
            <summary>Need a hint?</summary>
            <p>{card.hint}</p>
          </details>}
          {revealed && <div className="deck-rating" role="group" aria-label="How did you do?">
            <button onClick={() => rate("again")} aria-pressed={ratings[order[index]] === "again"}>Review again</button>
            <button onClick={() => rate("known")} aria-pressed={ratings[order[index]] === "known"}>Got it</button>
          </div>}
          {order.length > 1 && <div className="deck-nav">
            <button disabled={!index} onClick={() => goTo(index - 1)}><ArrowLeft size={18} /> Previous</button>
            <button className="primary-button" onClick={() => goTo(last ? 0 : index + 1)}>
              {last ? <>First card <RotateCcw size={17} /></> : <>Next <ArrowRight size={18} /></>}
            </button>
          </div>}
          <p className="deck-progress" aria-live="polite">
            {rated
              ? `${rated - missed.length} recalled · ${missed.length} to review · ${order.length - rated} unrated`
              : "Rate each answer to review missed cards at the end."}
          </p>
          {order.length < cards.length && <button className="deck-full" onClick={() => startRound(cards.map((_, i) => i))}>Practise full set</button>}
        </>
      )}
    </div>
  );
}

export default function FlashcardsPanel({ history, deck, onSelect, onGenerate, generating, disabled, hidden }) {
  const [count, setCount] = useState(5);
  const [creating, setCreating] = useState(false);
  const active = deck || history[0];
  const cards = cardsOf(active);
  const setup = creating || !cards.length;

  async function generate(size) {
    if (await onGenerate(size)) setCreating(false);
  }

  return (
    <section className="deck-panel" hidden={hidden} aria-label="Flashcards" aria-busy={generating}>
      {setup && <DeckSetup count={count} setCount={setCount} generating={generating} disabled={disabled}
        onGenerate={generate} onCancel={cards.length ? () => setCreating(false) : null} />}
      {cards.length > 0 && <div hidden={setup}>
        <div className="deck-toolbar">
          <h2><Layers size={22} /> Flashcards</h2>
          {history.length > 0 && (
            <label className="deck-saved">
              <History size={17} /> Saved ({history.length}) <ChevronDown size={15} />
              <select aria-label="Saved flashcard sets" value={active.id || ""} disabled={disabled}
                onChange={event => onSelect(history.find(item => item.id === event.target.value))}>
                {!active.id && <option value="">Current set</option>}
                {history.map(item => <option key={item.id} value={item.id}>
                  {cardsOf(item).length} cards · {new Date(item.created_at).toLocaleString()}
                </option>)}
              </select>
            </label>
          )}
          <button className="primary-button" disabled={disabled} onClick={() => setCreating(true)}><Plus size={17} /> New set</button>
        </div>
        {cards[0]?.from_excerpt && <p className="deck-fallback" role="status">
          AI generation was unavailable. Fill in the missing words from your PDF.
        </p>}
        <Practice key={active.id || "generated"} cards={cards} />
      </div>}
    </section>
  );
}
