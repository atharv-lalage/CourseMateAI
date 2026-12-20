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
        <p>Turn your PDF into questions you can answer at your own pace.</p>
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
  const card = cards[order[index]];
  const last = index === cards.length - 1;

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
    if (next[0] === order[index]) [next[0], next[1]] = [next[1], next[0]];
    setOrder(next);
    goTo(0);
  }

  return (
    <div className="deck-study">
      <div className="deck-tools">
        <strong aria-live="polite">{list ? `${cards.length} cards` : `Card ${index + 1} of ${cards.length}`}</strong>
        {!list && <button onClick={shuffle} disabled={cards.length < 2} aria-label="Shuffle cards" title="Shuffle cards">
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
            </article>
          ))}
        </div>
      ) : (
        <>
          <div aria-hidden="true" className="deck-track"><div style={{ width: `${100 * (index + 1) / cards.length}%` }} /></div>
          <button className={`deck-face ${revealed ? "revealed" : ""}`} onClick={() => setRevealed(!revealed)}
            aria-pressed={revealed} aria-label={revealed ? "Show question" : "Show answer"} aria-describedby="deck-content">
            <CardInfo card={card} />
            <span className="deck-content" id="deck-content" aria-live="polite">
              <span className="eyebrow">{revealed ? "Answer" : "Question"}</span>
              <span key={order[index] + "-" + revealed}>{revealed ? card.answer : card.question}</span>
            </span>
            <span className="deck-flip"><RotateCw size={16} />{revealed ? "Show question" : "Show answer"}</span>
          </button>
          <div className="deck-nav">
            <button disabled={!index} onClick={() => goTo(index - 1)}><ArrowLeft size={18} /> Previous</button>
            <button className="primary-button" onClick={() => goTo(last ? 0 : index + 1)}>
              {last ? <>Restart <RotateCcw size={17} /></> : <>Next <ArrowRight size={18} /></>}
            </button>
          </div>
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
        <Practice key={active.id || "generated"} cards={cards} />
      </div>}
    </section>
  );
}
