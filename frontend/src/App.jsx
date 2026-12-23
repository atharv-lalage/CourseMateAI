import { useEffect, useId, useMemo, useRef, useState } from "react";
import { AnalyticsSettings } from "./Analytics.jsx";
import { BookOpen, FileText, Layers, LayoutDashboard, ArrowUpRight, LogOut, Plus, FolderOpen, MessageCircle, RefreshCw, Sparkles, Trash2, Upload, WandSparkles, ClipboardCheck, Eye, X, PanelLeftClose, PanelLeftOpen, ChevronDown, Pencil } from "lucide-react";
import tutor from "./tutor.svg";
import QuizPanel from "./QuizPanel";
import FlashcardsPanel from "./FlashcardsPanel";
import SummaryPanel from "./SummaryPanel";
import ChatPanel from "./ChatPanel";
import { createConversation, deleteConversation, deleteDocument, documentFileUrl, generateFlashcards, generateQuiz, generateSummary, getConversation, listAssets, listConversations, listDocuments, listVersions, renameConversation, scoreQuiz, sendMessage, uploadDocument } from "./api";

function getStoredPreference(name) {
  const key = `coursemateai.${name}`;
  const value = window.localStorage.getItem(key);
  if (value !== null) return value;

  const legacyKey = `notebot.${name}`;
  const legacyValue = window.localStorage.getItem(legacyKey);
  if (legacyValue !== null) {
    window.localStorage.setItem(key, legacyValue);
    window.localStorage.removeItem(legacyKey);
  }
  return legacyValue;
}

function removeStoredPreference(name) {
  window.localStorage.removeItem(`coursemateai.${name}`);
  window.localStorage.removeItem(`notebot.${name}`);
}

const studyTools = [
  { id: "chat", name: "Chat", Icon: MessageCircle, hint: "Ask questions and check the source pages." },
  { id: "summary", name: "Summary", Icon: WandSparkles, hint: "Review key topics and study tips." },
  { id: "flashcards", name: "Flashcards", Icon: Layers, hint: "Practice one concept at a time." },
  { id: "quiz", name: "Quiz", Icon: ClipboardCheck, hint: "Test your knowledge and see your score." },
];

function PdfUpload({ children, ...props }) {
  const limitsId = useId();
  return (
    <div className="pdf-upload">
      <button type="button" {...props} aria-describedby={limitsId}>{children}</button>
      <small id={limitsId}>Max 5 MB · 100 pages</small>
    </div>
  );
}

function App({ account, onLogout }) {
  const [connection, setConnection] = useState("Connecting");
  const [documents, setDocuments] = useState([]);
  const [versions, setVersions] = useState({});
  const [assets, setAssets] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [conversations, setConversations] = useState([]);
  const [rename, setRename] = useState(null);
  const [pinnedVersion, setPinnedVersion] = useState(null);
  const [newVersionNotice, setNewVersionNotice] = useState(null);
  const [question, setQuestion] = useState("");
  const [learningMode, setLearningMode] = useState("tutor");
  const [tab, setTab] = useState(() => getStoredPreference("tab") || "chat");
  const [uploading, setUploading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [summary, setSummary] = useState(null);
  const [generatingSummary, setGeneratingSummary] = useState(false);
  const [deck, setDeck] = useState(null);
  const [generatingCards, setGeneratingCards] = useState(false);
  const [pdfOpen, setPdfOpen] = useState(false);
  const [pdfError, setPdfError] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [home, setHome] = useState(() => sessionStorage.getItem("coursemateai.view") !== "study");
  useEffect(() => {
    sessionStorage.setItem("coursemateai.view", home ? "dashboard" : "study");
  }, [home]);
  const drawer = useRef(null);
  const uploadInput = useRef(null);
  const uploadTab = useRef("chat");
  const [mobile, setMobile] = useState(() => window.matchMedia("(max-width: 900px)").matches);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 900px)");
    const resize = () => setMobile(media.matches);
    media.addEventListener("change", resize);
    return () => media.removeEventListener("change", resize);
  }, []);
  const [sidebarWidth, setSidebarWidth] = useState(() => Number(getStoredPreference("sidebarWidth")) || 300);
  const [pdfWidth, setPdfWidth] = useState(() => Number(getStoredPreference("pdfWidth")) || 42);
  const [resizing, setResizing] = useState(null);
  const [quiz, setQuiz] = useState(null);
  const [quizPending, setQuizPending] = useState(null);
  const skipConversationHydration = useRef(false);
  const [streaming, setStreaming] = useState(false);

  const selected = useMemo(() => {
    const direct = documents.find((doc) => doc.id === selectedId);
    if (direct) return direct;
    const version = Object.values(versions).flat().find((item) => item.id === selectedId);
    if (version) return version;
    const active = conversations.find((item) => item.id === conversationId);
    return documents.find((doc) => doc.document_id === active?.document_id);
  }, [documents, selectedId, conversations, conversationId]);

  const chatsByDocument = useMemo(() => {
    const groups = new Map();
    for (const chat of conversations) {
      if (!groups.has(chat.document_id)) groups.set(chat.document_id, []);
      groups.get(chat.document_id).push(chat);
    }
    return groups;
  }, [conversations]);

  const latestVersion = selected
    ? (versions[selected.document_id] || []).find((version) => version.is_current)
      || versions[selected.document_id]?.[0]
      || selected
    : null;
  const pinnedVersionIsOutdated = Boolean(
    pinnedVersion
    && latestVersion
    && latestVersion.version_number > pinnedVersion.version_number
  );
  const selectedAssets = selected
    ? assets.filter((asset) => asset.document_version_id === selected.id)
    : [];
  const assetHistory = (assetType) => selectedAssets
    .filter((asset) => asset.asset_type === assetType);

  async function refresh(restore = false) {
    try {
      const items = await listDocuments();
      const storedConversations = await listConversations();
      setDocuments(items);
      const versionLists = await Promise.all(
        items.map(async (item) => [item.document_id, await listVersions(item.document_id)])
      );
      setVersions(Object.fromEntries(versionLists));
      const assetLists = await Promise.all(
        items.map(async (item) => listAssets(item.document_id))
      );
      setAssets(assetLists.flat());
      setConversations(storedConversations);
      setConnection("Connected");
      if (restore !== true) return assetLists.flat();
      const savedConversationId = getStoredPreference("conversationId");
      const restored = storedConversations.find((item) => item.id === savedConversationId)
        || storedConversations[0];
      if (restored) {
        setConversationId(restored.id);
        setSelectedId(restored.document_version_id);
        setPinnedVersion(restored);
      } else if (items[0]) {
        setSelectedId(items[0].id);
      }
    } catch (err) {
      setConnection("Offline");
      setError(err.message);
    }
  }

  useEffect(() => { refresh(true); }, []);

  useEffect(() => {
    if (!conversationId) return;
    window.localStorage.setItem("coursemateai.conversationId", conversationId);
    if (skipConversationHydration.current) {
      skipConversationHydration.current = false;
      return;
    }
    let active = true;
    getConversation(conversationId)
      .then((conversation) => {
        if (!active) return;
        setMessages((conversation.messages || []).map((message) => ({
          ...message,
          citations: message.citations || message.sources || [],
        })));
        setPinnedVersion(conversation);
        setSelectedId(conversation.document_version_id);
      })
      .catch((err) => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [conversationId]);

  useEffect(() => {
    window.localStorage.setItem("coursemateai.tab", tab);
  }, [tab]);

  useEffect(() => {
    window.localStorage.setItem("coursemateai.sidebarWidth", String(sidebarWidth));
  }, [sidebarWidth]);

  useEffect(() => {
    window.localStorage.setItem("coursemateai.pdfWidth", String(pdfWidth));
  }, [pdfWidth]);

  useEffect(() => {
    if (!resizing) return undefined;
    const handlePointerMove = (event) => {
      if (resizing === "sidebar") {
        setSidebarWidth(Math.min(440, Math.max(220, event.clientX)));
      } else {
        const width = ((window.innerWidth - event.clientX) / window.innerWidth) * 100;
        setPdfWidth(Math.min(65, Math.max(28, width)));
      }
    };
    const stopResizing = () => setResizing(null);
    document.addEventListener("pointermove", handlePointerMove);
    document.addEventListener("pointerup", stopResizing);
    document.addEventListener("pointercancel", stopResizing);
    document.body.classList.add("is-resizing");
    return () => {
      document.removeEventListener("pointermove", handlePointerMove);
      document.removeEventListener("pointerup", stopResizing);
      document.removeEventListener("pointercancel", stopResizing);
      document.body.classList.remove("is-resizing");
    };
  }, [resizing]);

  function startResizing(event, panel) {
    event.currentTarget.setPointerCapture(event.pointerId);
    setResizing(panel);
  }

  useEffect(() => {
    setPdfOpen(false);
    setPdfError("");
    setNewVersionNotice((notice) => notice?.id === selectedId ? notice : null);
    setSummary(null);
    setDeck(null);
    setQuiz(null);
    setQuestion("");
  }, [selectedId]);

  async function openPdf() {
    if (!selected) return;
    setPdfError("");
    try {
      const response = await fetch(documentFileUrl(selected.id), { method: "HEAD" });
      if (response.status === 401) { window.dispatchEvent(new Event("session-ended")); return; }
      const contentType = response.headers.get("content-type") || "";
      if (!response.ok || !contentType.includes("application/pdf")) {
        setPdfError(
          "Unable to open the PDF. Refresh the workspace and try again."
        );
        setPdfOpen(true);
        return;
      }

      setPdfOpen(true);
    } catch (err) {
      setPdfError(`The PDF preview could not be opened: ${err.message}`);
      setPdfOpen(true);
    }
  }

  function togglePdf() {
    if (pdfOpen) {
      setPdfOpen(false);
      return;
    }
    openPdf();
  }

  function pickPdf(nextTab = "chat") {
    drawer.current?.close();
    uploadTab.current = nextTab;
    uploadInput.current.click();
  }

  function openTool(nextTab) {
    if (!selected) return pickPdf(nextTab);
    setHome(false);
    setTab(nextTab);
    if (nextTab === "quiz") setPdfOpen(false);
  }

  function showDashboard() {
    drawer.current?.close();
    setHome(true);
    setPdfOpen(false);
  }

  function openDocument(doc) {
    drawer.current?.close();
    setHome(false);
    setSelectedId(doc.id);
    setMessages([]);
    setConversationId(null);
    removeStoredPreference("conversationId");
    setPinnedVersion(null);
    setTab("chat");
  }

  async function handleUpload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    event.target.value = "";
    setUploading(true); setError("");
    try {
      const document = await uploadDocument(file);
      setNewVersionNotice(document.version_number > 1 ? document : null);
      removeStoredPreference("conversationId");
      setDocuments((current) => [document, ...current.filter((item) => item.document_id !== document.document_id)]);
      openDocument(document);
      setTab(uploadTab.current);
      await refresh();
    } catch (err) { setError(err.message); } finally { setUploading(false); }
  }

  async function startNewChatWithLatest() {
    if (!latestVersion) return;
    setBusy(true); setError("");
    try {
      const conversation = await createConversation(latestVersion.id);
      setConversations((current) => [conversation, ...current]);
      setConversationId(conversation.id);
      setPinnedVersion(conversation);
      setSelectedId(latestVersion.id);
      setMessages([]);
      setNewVersionNotice(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteDocument(document) {
    if (!window.confirm(`Delete ${document.name || document.filename} and all its versions and chats?`)) return;
    try {
      await deleteDocument(document.document_id || document.id);
      const remaining = documents.filter((item) => item.document_id !== document.document_id);
      setDocuments(remaining);
      setVersions((current) => {
        const next = { ...current };
        delete next[document.document_id];
        return next;
      });
      setAssets((current) => current.filter((asset) => asset.document_id !== document.document_id));
      setConversations((current) => current.filter((conversation) => conversation.document_id !== document.document_id));
      if (selected?.document_id === document.document_id) {
        setSelectedId(remaining[0]?.id || null);
        setMessages([]);
        setConversationId(null);
        setPinnedVersion(null);
        removeStoredPreference("conversationId");
        setPdfOpen(false);
      }
    } catch (err) {
      setError(err.message);
    }
  }

  async function saveTitle(event) {
    event.preventDefault();
    if (locked || !rename.title.trim()) return;
    setBusy(true);
    try {
      const { title } = await renameConversation(rename.id, rename.title.trim());
      setConversations(items => items.map(item => item.id === rename.id ? { ...item, title } : item));
      setRename(null);
    } catch (err) {
      setRename({ ...rename, error: err.message });
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteConversation(conversation, event) {
    event.stopPropagation();
    if (!window.confirm(`Delete conversation "${conversation.title}"?`)) return;
    try {
      await deleteConversation(conversation.id);
      const remaining = conversations.filter((item) => item.id !== conversation.id);
      setConversations(remaining);
      if (conversation.id === conversationId) {
        const next = remaining.find(item => item.document_id === conversation.document_id);
        setConversationId(next?.id || null);
        setSelectedId(next?.document_version_id || selectedId);
        setMessages([]);
        setPinnedVersion(null);
        removeStoredPreference("conversationId");
      }
    } catch (err) {
      setError(err.message);
    }
  }

  function startFreshChat() {
    removeStoredPreference("conversationId");
    setConversationId(null);
    setPinnedVersion(null);
    setMessages([]);
    setQuestion("");
    setError("");
  }

  async function handleChat() {
    if (uploading || busy || !question.trim() || !selected) return;
    const prompt = question.trim();
    setStreaming(true);
    setQuestion(""); setBusy(true); setError("");
    setMessages((current) => [...current, { role: "user", content: prompt }, { role: "assistant", content: "" }]);
    try {
      let activeConversationId = conversationId;
      if (!activeConversationId) {
        const conversation = await createConversation(selected.id);
        activeConversationId = conversation.id;
        skipConversationHydration.current = true;
        setConversationId(activeConversationId);
        setPinnedVersion(conversation);
        setConversations((current) => [conversation, ...current]);
      }
      const result = await sendMessage(activeConversationId, prompt, (answer) => setMessages((current) => {
        const next = [...current]; next[next.length - 1] = { role: "assistant", content: answer }; return next;
      }), learningMode, title => {
        setConversations(items => items.map(item =>
          item.id === activeConversationId ? { ...item, title } : item
        ));
      });
      setConversationId(result.conversationId || activeConversationId);
      setMessages((current) => {
        const next = [...current];
        next[next.length - 1] = { role: "assistant", content: result.answer, citations: result.citations };
        return next;
      });
    } catch (err) {
      setMessages((current) => {
        const next = [...current];
        if (next[next.length - 1]?.role === "assistant") {
          next[next.length - 1] = { role: "assistant", content: err.message };
        }
        return next;
      });
    } finally { setBusy(false); setStreaming(false); }
  }

  async function runSummary() {
    setBusy(true);
    setGeneratingSummary(true);
    setError("");
    try {
      const guide = await generateSummary(selected.id);
      setSummary({ payload: guide });
      const updated = await refresh();
      const saved = updated?.find(asset => asset.document_version_id === selected.id && asset.asset_type === "summary");
      if (saved) setSummary(saved);
    } catch (err) {
      setError(err.message);
    } finally {
      setGeneratingSummary(false);
      setBusy(false);
    }
  }

  async function runFlashcards(count) {
    setBusy(true);
    setGeneratingCards(true);
    setError("");
    try {
      const cards = await generateFlashcards(selected.id, count);
      const updated = await refresh();
      const saved = updated?.find(asset => asset.document_version_id === selected.id && asset.asset_type === "flashcards");
      setDeck(saved || { payload: cards });
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setGeneratingCards(false);
      setBusy(false);
    }
  }

  async function runQuiz(count) {
    setBusy(true);
    setQuizPending("generate");
    setError("");
    try {
      const payload = await generateQuiz(selected.id, count);
      const updated = await refresh();
      const saved = updated?.find(asset => asset.document_version_id === selected.id && asset.asset_type === "quiz");
      setQuiz(saved || { payload });
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setQuizPending(null);
      setBusy(false);
    }
  }

  async function submitQuiz(payload, answers) {
    setBusy(true);
    setQuizPending("score");
    setError("");
    try {
      return await scoreQuiz(selected.id, payload, answers);
    } catch (err) {
      setError(err.message);
    } finally {
      setQuizPending(null);
      setBusy(false);
    }
  }

  const dashboard = home || !selected;
  const locked = busy || uploading || connection === "Connecting";
  const notes = (
    <>
      <div className="sidebar-heading">
        <button className={dashboard ? "home-link selected" : "home-link"} onClick={showDashboard}>
          <LayoutDashboard size={18} /> Dashboard
        </button>
        {mobile && <button className="icon-button" aria-label="Close notes sidebar" onClick={() => drawer.current.close()}><X /></button>}
      </div>
      <PdfUpload className="upload-button" disabled={locked} onClick={() => pickPdf()}><Plus size={19} /> Upload PDF</PdfUpload>
      <div className="library-scroll">
        <h2 className="sidebar-section-label">Your notes <span>{documents.length}</span></h2>
        {!documents.length && <p className="empty-sidebar">Your PDFs will appear here.</p>}
        {documents.filter(doc => doc.is_current !== false).map(doc => {
          const chats = chatsByDocument.get(doc.document_id) || [];
          const name = doc.name || doc.filename;
          return (
            <div key={doc.document_id} className="document-group" role="group" aria-label={name}>
              <div className="document-row">
                <button disabled={locked} className={`document-item ${!dashboard && doc.document_id === selected?.document_id ? "selected" : ""}`} onClick={() => openDocument(doc)}>
                  <FileText size={18} /><span><b>{doc.name || doc.filename}</b><small>Current · {doc.page_count} pages</small></span>
                </button>
                <button className="item-delete-button" disabled={locked} onClick={() => handleDeleteDocument(doc)}
                  title={`Delete ${doc.name || doc.filename}`} aria-label={`Delete ${doc.name || doc.filename}`}><Trash2 size={16} /></button>
              </div>
              {versions[doc.document_id]?.length > 1 && <div className="version-list">
                {versions[doc.document_id].map(version =>
                  <button key={version.id} disabled={locked} className={version.id === selectedId ? "version-item selected" : "version-item"}
                    onClick={() => openDocument(version)}>Version {version.version_number}{version.is_current ? " · Current" : ""}</button>)}
              </div>}
              {chats.length > 0 && (
                <details className="document-chats" open key={chats[0].id}>
                  <summary>
                    <ChevronDown size={14} /> Conversations <span>{chats.length}</span>
                  </summary>
                  {chats.map(conversation => rename?.id === conversation.id ? (
                    <form key={conversation.id} className="rename-chat" onSubmit={saveTitle}
                      onKeyDown={event => {
                        if (event.key === "Escape" && !event.nativeEvent.isComposing) {
                          event.preventDefault();
                          if (!locked) setRename(null);
                        }
                      }}>
                      <input aria-label="Conversation title" autoFocus maxLength={512} disabled={locked}
                        onFocus={event => event.target.select()} value={rename.title}
                        onChange={event => setRename({ id: conversation.id, title: event.target.value })} />
                      {rename.error && <small role="alert">{rename.error}</small>}
                      <button type="button" disabled={locked} onClick={() => setRename(null)}>Cancel</button>
                      <button type="submit" className="primary-button" disabled={locked || !rename.title.trim()}>Save</button>
                    </form>
                  ) : (
                    <div className="conversation-row" key={conversation.id}>
                      <button disabled={locked} title={conversation.title} className={`conversation-item ${!dashboard && conversation.id === conversationId ? "selected" : ""}`}
                        onClick={() => {
                          drawer.current?.close();
                          setHome(false);
                          setTab("chat");
                          if (conversation.id !== conversationId) {
                            setMessages([]);
                            setQuestion("");
                            setError("");
                            setSelectedId(conversation.document_version_id);
                            setPinnedVersion(conversation);
                            setConversationId(conversation.id);
                          }
                        }}>
                        <MessageCircle size={15} />
                        <span>
                          <b>{conversation.title}</b>
                          <small>Version {conversation.version_number}{conversation.created_at && " · " + new Date(conversation.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}</small>
                        </span>
                      </button>
                      <button className="rename-button" disabled={locked} title="Rename conversation"
                        aria-label={`Rename ${conversation.title}`}
                        onClick={() => setRename({ id: conversation.id, title: conversation.title })}>
                        <Pencil size={15} />
                      </button>
                      <button className="item-delete-button" disabled={locked} onClick={event => handleDeleteConversation(conversation, event)}
                        title={`Delete ${conversation.title} from ${name}`} aria-label={`Delete ${conversation.title} from ${name}`}><Trash2 size={16} /></button>
                    </div>
                  ))}
                </details>
              )}
            </div>
          );
        })}
      </div>
      <AnalyticsSettings />
      <div className="sidebar-footer"><span className="profile-initial">{account.email?.[0]?.toUpperCase() || "C"}</span><span>{account.email}</span></div>
    </>
  );

  return (
    <div className="shell">
      {resizing && <div className="resize-overlay" aria-hidden="true" />}
      <input ref={uploadInput} type="file" accept="application/pdf" onChange={handleUpload} disabled={locked} hidden />
      <header className="topbar">
        <button className="icon-button" onClick={() => mobile ? drawer.current.showModal() : setSidebarOpen(open => !open)}
          aria-label={!mobile && sidebarOpen ? "Close notes sidebar" : "Open notes sidebar"}>
          {!mobile && sidebarOpen ? <PanelLeftClose size={21} /> : <PanelLeftOpen size={21} />}
        </button>
        <button className="brand" onClick={showDashboard}><span><BookOpen size={22} /></span>CourseMate AI</button>
        <div className="top-actions">
          <span className="connection"><i className={connection === "Connected" ? "online" : ""} />{connection}</span>
          <button className="icon-button" onClick={() => refresh()} disabled={locked} title="Refresh" aria-label="Refresh"><RefreshCw size={17} /></button>
          <button className="logout" title={account.email} aria-label="Sign out" onClick={onLogout}><LogOut size={17} /><span>Sign out</span></button>
        </div>
      </header>
      <main className="layout" style={{ "--pdf-width": `${pdfWidth}vw` }}>
        {mobile ? <dialog ref={drawer} aria-label="Notes" onClick={event => {
          if (event.target === drawer.current) drawer.current.close();
        }}><aside className="sidebar">{notes}</aside></dialog> : sidebarOpen && <>
          <aside className="sidebar" style={{ "--sidebar-width": `${sidebarWidth}px` }}>{notes}</aside>
          <div className="resize-handle" onPointerDown={event => startResizing(event, "sidebar")} role="separator" aria-label="Resize notes sidebar" />
        </>}
        <section className={`workspace ${dashboard ? "dashboard" : ""}`}>
          {connection === "Connecting" && <div className="uploading" role="status">Loading your notes…</div>}
          {uploading && <div className="uploading" role="status">Processing your PDF…</div>}
          {error && <div className="error" role="alert">{error}</div>}
          {dashboard ? <div className="welcome">
            <div className="welcome-banner">
              <div>
                <div className="eyebrow"><Sparkles size={16} /> Study dashboard</div>
                <h1>{selected ? "Welcome back!" : "Ready to study?"}</h1>
                <p>{selected ? "Pick up where you left off or upload a new PDF." : "Upload a text PDF to turn your notes into a personal study guide."}</p>
                {selected ? <button className="primary-button" onClick={() => openTool(tab)}>Continue studying <ArrowUpRight size={18} /></button>
                  : <PdfUpload className="primary-button" disabled={locked} onClick={() => pickPdf()}><Upload size={18} /> Upload your first PDF</PdfUpload>}
              </div>
              <img src={tutor} alt="" />
            </div>
            <h2>Study tools</h2>
            <p>{selected ? <>Using <strong>{selected.filename}</strong></> : "Choose a tool to start with a PDF."}</p>
            <div className="study-grid">
              {studyTools.map(({ id, name, Icon, hint }) => (
                <button key={id} disabled={locked} onClick={() => openTool(id)}>
                  <span className="tool-icon"><Icon size={22} /></span><ArrowUpRight className="tool-arrow" size={18} />
                  <strong>{name}</strong><small>{hint}</small>
                </button>
              ))}
            </div>
            {documents.length > 0 && <>
              <div className="library-title">
                <h2>Your notes</h2>
                <PdfUpload disabled={locked} onClick={() => pickPdf()}><Plus size={16} /> Upload PDF</PdfUpload>
              </div>
              <div className="note-grid">
                {documents.map(doc => <button disabled={locked} key={doc.id} onClick={() => openDocument(doc)}>
                  <FileText size={21} /><span><b>{doc.name || doc.filename}</b><small>{doc.page_count} pages · Version {doc.version_number}</small></span>
                  <ArrowUpRight size={17} />
                </button>)}
              </div>
            </>}
            <p className="privacy">Gemini processes your notes and questions. Avoid sensitive material.</p>
          </div> :
            <><div className="document-header">
              <button className="doc-icon" aria-label="Open notes" onClick={() => mobile ? drawer.current.showModal() : setSidebarOpen(true)}><FolderOpen size={22} /></button>
              <div><h1 title={selected.filename}>{selected.filename}</h1>
                <span>{selected.page_count} pages · Version {selected.version_number}{pinnedVersion ? " pinned" : ""} · {selected.status}</span>
              </div>
              {tab !== "quiz" && <button className="read-pdf" aria-pressed={pdfOpen} onClick={togglePdf}><Eye size={17} /> Read PDF</button>}
            </div>
              {(newVersionNotice || pinnedVersionIsOutdated) && <div className="version-notice"><div><strong>New version available: {latestVersion.name || latestVersion.filename} v{latestVersion.version_number}</strong>{pinnedVersionIsOutdated && <p>This conversation is using {selected.name || selected.filename} v{pinnedVersion.version_number}. A newer version is available.</p>}</div><div className="version-actions"><button className="secondary-button" onClick={() => setNewVersionNotice(null)}>Continue with v{pinnedVersion?.version_number || latestVersion.version_number}</button><button className="primary-button" onClick={startNewChatWithLatest} disabled={busy}>Start new chat with v{latestVersion.version_number}</button><button className="secondary-button" disabled title="Version comparison is coming soon">Compare versions</button></div></div>}
              <nav className="tabs" aria-label="Study tools">
                {studyTools.map(({ id, name, Icon }) =>
                  <button key={id} aria-pressed={tab === id} onClick={() => openTool(id)}><Icon size={17} />{name}</button>)}
              </nav>
              {tab === "chat" && (
                <ChatPanel
                  mode={learningMode}
                  onModeChange={setLearningMode}
                  key={selected.id}
                  messages={messages}
                  question={question}
                  setQuestion={setQuestion}
                  onSubmit={handleChat}
                  onNewChat={startFreshChat}
                  disabled={locked}
                  streaming={streaming}
                />
              )}
              {tab === "summary" && (
                <SummaryPanel
                  history={assetHistory("summary")}
                  summary={summary}
                  generating={generatingSummary}
                  disabled={locked}
                  onGenerate={runSummary}
                  onSelect={setSummary}
                />
              )}
              <FlashcardsPanel
                key={`deck-${selected.id}`}
                hidden={tab !== "flashcards"}
                history={assetHistory("flashcards")}
                deck={deck}
                onSelect={setDeck}
                onGenerate={runFlashcards}
                generating={generatingCards}
                disabled={locked}
              />
            </>}
          {selected && (
            <QuizPanel
              key={selected.id}
              hidden={dashboard || tab !== "quiz"}
              history={assetHistory("quiz")}
              active={quiz}
              onSelect={setQuiz}
              onGenerate={runQuiz}
              onScore={submitQuiz}
              pending={quizPending}
              disabled={locked}
            />
          )}
        </section>
        {!dashboard && pdfOpen && tab !== "quiz" && (
          <section className="pdf-section" aria-label="PDF viewer">
            <div className="resize-handle resize-handle-pdf" onPointerDown={event => startResizing(event, "pdf")}
              role="separator" aria-label="Resize PDF panel" />
            <aside className="pdf-side-panel">
              <div className="pdf-side-header">
                <div><strong>Document</strong><span>{selected.filename} · Version {selected.version_number}</span></div>
                {!pdfError && <a href={documentFileUrl(selected.id)} target="_blank" rel="noopener noreferrer">
                  Open PDF <ArrowUpRight size={16} />
                </a>}
                <button className="pdf-close" onClick={() => setPdfOpen(false)} aria-label="Close PDF"><X size={22} /></button>
              </div>
              {pdfError ? <div className="pdf-missing">
                <Eye size={28} /><h3>PDF preview unavailable</h3><p>{pdfError}</p>
                <PdfUpload className="primary-button" onClick={() => pickPdf()} disabled={locked}><Upload size={15} /> Re-upload PDF</PdfUpload>
              </div> : <iframe className="pdf-viewer" title={`Preview of ${selected.filename}`} src={documentFileUrl(selected.id)} />}
            </aside>
          </section>
        )}
      </main>
    </div>
  );
}

export default App;
