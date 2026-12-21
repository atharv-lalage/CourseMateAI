import { memo, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpRight, BookOpen, Check, ChevronDown, Copy, FileText, Lightbulb, List, MessageSquarePlus, Sparkles } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import tutor from "./tutor.svg";

const modes = {
  tutor: {
    name: "Tutor Mode", hint: "Learn step by step with examples from your notes.",
    prompts: [
      [FileText, "Summarize this PDF", "Give me a concise overview of these notes."],
      [List, "Find key concepts", "What are the most important concepts?"],
      [Lightbulb, "Explain simply", "Explain the hardest topic simply."],
    ],
  },
  quick: {
    name: "Quick Answer", hint: "Get a direct answer in a few sentences.",
    prompts: [
      [FileText, "In one sentence", "What is the main idea in one sentence?"],
      [List, "Key terms", "Define the three most important terms briefly."],
      [Lightbulb, "Quick comparison", "Compare two related concepts in a small table."],
    ],
  },
  exam: {
    name: "Exam Mode", hint: "Include the mark count to guide the depth of your answer.",
    prompts: [
      [FileText, "2-mark definition", "Define the main concept for 2 marks."],
      [List, "5-mark answer", "Explain the main concept for 5 marks."],
      [Lightbulb, "10-mark answer", "Discuss the main topic for 10 marks with examples."],
    ],
  },
  revision: {
    name: "Revision Mode", hint: "Review key points and test what you remember.",
    prompts: [
      [FileText, "Revision sheet", "Make a short revision sheet for these notes."],
      [List, "Top five points", "List the five most important points to remember."],
      [Lightbulb, "Test my recall", "Ask me three short recall questions without answers."],
    ],
  },
};

const markdownComponents = {
  table: ({ children }) => (
    <div className="chat-table" tabIndex={0} role="region" aria-label="Comparison">
      <table>{children}</table>
    </div>
  ),
};

function CopyAnswer({ text }) {
  const [feedback, setFeedback] = useState("");
  useEffect(() => {
    if (!feedback) return;
    const timer = setTimeout(() => setFeedback(""), 2200);
    return () => clearTimeout(timer);
  }, [feedback]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setFeedback("Copied");
    } catch {
      setFeedback("Copy unavailable");
    }
  }

  return <button className="copy-answer" onClick={copy} aria-label="Copy answer" title="Copy answer">
    <span role="status">{feedback}</span>
    {feedback === "Copied" ? <Check size={16} /> : <Copy size={16} />}
  </button>;
}

const ChatMessage = memo(function ChatMessage({ message, streaming }) {
  if (message.role === "user") {
    return <article className="message user" aria-label="You">
      <div className="user-content">{message.content}</div>
    </article>;
  }
  // Multiple retrieved passages may point to the same PDF page.
  const pages = new Map();
  for (const citation of message.citations || []) {
    const key = JSON.stringify([citation.document_name, citation.version_number, citation.page_number]);
    pages.set(key, citation);
  }
  return (
    <article className="message assistant" aria-label="CourseMate AI">
      <div className="answer-heading">
        <span><BookOpen size={18} /></span> CourseMate AI
        {!streaming && message.content && <CopyAnswer text={message.content} />}
      </div>
      <div className="assistant-content">
        {message.content ? <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}
          disallowedElements={["img"]}>{message.content}</ReactMarkdown>
          : <span className="chat-thinking" role="status">Reading your notes…</span>}
      </div>
      {pages.size > 0 && (
        <details className="sources">
          <summary><FileText size={16} /> Sources <span>{pages.size}</span><ChevronDown size={16} /></summary>
          <div className="source-list">
            {Array.from(pages, ([key, citation]) => (
              <div className="source-entry" key={key}>
                <strong>{citation.document_name}</strong>
                <span>Version: {citation.version_number}</span>
                <b>Page: {citation.page_number}</b>
              </div>
            ))}
          </div>
        </details>
      )}
    </article>
  );
});

export default function ChatPanel({ messages, question, setQuestion, onSubmit, onNewChat, disabled, streaming, mode, onModeChange }) {
  const input = useRef(null);
  const feed = useRef(null);
  const follow = useRef(true);
  const [showLatest, setShowLatest] = useState(false);

  function jumpToLatest() {
    const el = feed.current;
    el.scrollTop = el.scrollHeight;
    follow.current = true;
    setShowLatest(false);
  }

  function trackScroll() {
    const el = feed.current;
    follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
    setShowLatest(!follow.current);
  }

  useLayoutEffect(() => {
    if (follow.current || messages.at(-1)?.role === "user" || !messages.length) jumpToLatest();
  }, [messages]);

  useLayoutEffect(() => {
    const field = input.current;
    field.style.height = "auto";
    field.style.height = field.scrollHeight + "px";
    if (follow.current && messages.length) jumpToLatest();
  }, [question]);

  function startChat() {
    onNewChat();
    input.current.focus();
  }

  function submit(event) {
    event.preventDefault();
    if (disabled || !question.trim()) return;
    follow.current = true;
    onSubmit();
  }

  return (
    <div className="chat-layout">
      <section className="chat-panel" aria-label="PDF chat">
        <div className="chat-heading">
          <label className="learning-mode">
            <Sparkles size={16} />
            <select aria-label="Learning mode" value={mode} disabled={disabled}
              onChange={event => onModeChange(event.target.value)}>
              {Object.entries(modes).map(([id, item]) => <option key={id} value={id}>{item.name}</option>)}
            </select>
            <ChevronDown size={15} />
          </label>
          {messages.length > 0 && <button aria-label="New chat" disabled={disabled} onClick={startChat}>
            <MessageSquarePlus size={17} /><span>New chat</span>
          </button>}
        </div>
        <div className="messages" ref={feed} onScroll={trackScroll} tabIndex={0} aria-label="Conversation" role="log" aria-busy={streaming}>
          {!messages.length && (
            <div className="chat-empty">
              <img src={tutor} alt="" />
              <h2>What would you like to learn?</h2>
              <p>{modes[mode].hint}</p>
              <div className="prompt-grid">
                {modes[mode].prompts.map(([Icon, label, prompt]) =>
                  <button key={label} disabled={disabled} onClick={() => {
                    setQuestion(prompt);
                    input.current.focus();
                  }}>
                    <Icon size={18} />{label}<ArrowUpRight size={15} />
                  </button>)}
              </div>
            </div>
          )}
          {messages.map((message, index) => (
            <ChatMessage key={index} message={message} streaming={streaming && index === messages.length - 1} />
          ))}
        </div>
        <div className="chat-dock">
          {showLatest && messages.length > 0 && <button className="jump-latest" onClick={jumpToLatest}>
            <ArrowDown size={15} /> Latest
          </button>}
          <form className="composer" onSubmit={submit}>
            <textarea ref={input} value={question} rows={1} maxLength={4000}
              onChange={event => setQuestion(event.target.value)}
              onKeyDown={event => {
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing &&
                    !window.matchMedia("(pointer: coarse)").matches) {
                  event.preventDefault();
                  event.currentTarget.form.requestSubmit();
                }
              }}
              aria-label="Ask a question about your notes" placeholder="Ask about your PDF…" />
            {question.length >= 3800 && <small>{4000 - question.length} left</small>}
            <button aria-label="Send question" disabled={disabled || !question.trim()}><ArrowUp size={21} /></button>
          </form>
        </div>
      </section>
    </div>
  );
}
