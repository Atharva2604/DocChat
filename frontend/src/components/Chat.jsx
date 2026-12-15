import React, { useEffect, useRef, useState } from "react";
import {
  deleteChat,
  getChatMessages,
  listChats,
  queryChat,
} from "../api.js";

const ACTIVE_CHAT_STORAGE_KEY = "docchat_active_chat_id";

const SUGGESTED_QUESTIONS = [
  "Summarize the main points of my documents.",
  "What key dates, numbers, or metrics are mentioned?",
  "What are the main conclusions or recommendations?",
];

function formatChatTime(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
    });
  } catch {
    return "";
  }
}

/**
 * Renders assistant answer text with clickable superscript citation badges [1], [2].
 * Falls back to appending citation pills if the answer text does not contain inline [N] markers.
 */
function AnswerWithCitations({ text, citations, selectedCitationKey, messageId, onSelectCitation }) {
  if (!citations || citations.length === 0) {
    return <span>{text}</span>;
  }

  const parts = [];
  const regex = /\[(\d+)\]/g;
  let lastIndex = 0;
  let match;
  let foundInline = false;

  while ((match = regex.exec(text)) !== null) {
    const num = Number(match[1]);
    const citation = citations[num - 1];
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }

    if (citation) {
      foundInline = true;
      const key = `${messageId}-${num - 1}`;
      parts.push(
        <button
          key={key}
          type="button"
          className={`citation-sup ${selectedCitationKey === key ? "is-selected" : ""}`}
          onClick={() => onSelectCitation({ key, index: num, citation })}
          aria-label={`View source citation ${num}`}
        >
          [{num}]
        </button>
      );
    } else {
      parts.push(match[0]);
    }

    lastIndex = regex.lastIndex;
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }

  return (
    <>
      <span>{parts}</span>
      {!foundInline && (
        <div className="citation-bar" aria-label="Source citations">
          {citations.map((citation, idx) => {
            const key = `${messageId}-${idx}`;
            return (
              <button
                key={key}
                type="button"
                className={`citation-sup ${selectedCitationKey === key ? "is-selected" : ""}`}
                onClick={() => onSelectCitation({ key, index: idx + 1, citation })}
                aria-label={`View source citation ${idx + 1}`}
              >
                [{idx + 1}]
              </button>
            );
          })}
        </div>
      )}
    </>
  );
}

export default function Chat({ apiKey, onAuthError, onNotify }) {
  const [chats, setChats] = useState([]);
  const [loadingChats, setLoadingChats] = useState(true);
  const [chatsError, setChatsError] = useState("");
  const [confirmDeleteChatId, setConfirmDeleteChatId] = useState(null);

  const [chatId, setChatId] = useState(
    () => localStorage.getItem(ACTIVE_CHAT_STORAGE_KEY) || null
  );
  const [messages, setMessages] = useState([]);
  const [loadingMessages, setLoadingMessages] = useState(false);

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [rateLimited, setRateLimited] = useState(false);
  const [error, setError] = useState("");
  const [activeCitation, setActiveCitation] = useState(null);
  const [queriesThisSession, setQueriesThisSession] = useState(0);

  const transcriptEndRef = useRef(null);
  const queryAbortRef = useRef(null);
  const chatsAbortRef = useRef(null);
  const msgsAbortRef = useRef(null);

  function persistChatId(nextId) {
    setChatId(nextId);
    if (nextId) {
      localStorage.setItem(ACTIVE_CHAT_STORAGE_KEY, nextId);
    } else {
      localStorage.removeItem(ACTIVE_CHAT_STORAGE_KEY);
    }
  }

  async function fetchChats(silent = false) {
    if (chatsAbortRef.current) chatsAbortRef.current.abort();
    const controller = new AbortController();
    chatsAbortRef.current = controller;

    if (!silent) setLoadingChats(true);
    setChatsError("");

    try {
      const items = await listChats(apiKey, controller.signal);
      setChats(Array.isArray(items) ? items : []);
    } catch (err) {
      if (err.name === "AbortError") return;
      if (err.isAuthError) {
        onAuthError(err.message);
        return;
      }
      setChatsError(err.message || "Could not load chat history.");
    } finally {
      setLoadingChats(false);
    }
  }

  async function loadChatMessages(targetChatId) {
    if (!targetChatId) return;
    if (msgsAbortRef.current) msgsAbortRef.current.abort();
    const controller = new AbortController();
    msgsAbortRef.current = controller;

    setLoadingMessages(true);
    setError("");
    setActiveCitation(null);

    try {
      const rows = await getChatMessages(apiKey, targetChatId, controller.signal);
      const mapped = (Array.isArray(rows) ? rows : []).map((m) => ({
        id: m.id,
        role: m.role,
        text: m.content ?? m.text ?? "",
        citations: Array.isArray(m.citations) ? m.citations : [],
      }));
      setMessages(mapped);
      persistChatId(targetChatId);
    } catch (err) {
      if (err.name === "AbortError") return;
      if (err.isAuthError) {
        onAuthError(err.message);
        return;
      }
      if (err.status === 404) {
        persistChatId(null);
        setMessages([]);
        return;
      }
      setError(err.message || "Could not load conversation messages.");
    } finally {
      setLoadingMessages(false);
    }
  }

  useEffect(() => {
    fetchChats();
    const savedChatId = localStorage.getItem(ACTIVE_CHAT_STORAGE_KEY);
    if (savedChatId) {
      loadChatMessages(savedChatId);
    }

    return () => {
      if (queryAbortRef.current) queryAbortRef.current.abort();
      if (chatsAbortRef.current) chatsAbortRef.current.abort();
      if (msgsAbortRef.current) msgsAbortRef.current.abort();
    };
  }, [apiKey]);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  function handleNewChat() {
    if (msgsAbortRef.current) msgsAbortRef.current.abort();
    persistChatId(null);
    setMessages([]);
    setActiveCitation(null);
    setError("");
    setConfirmDeleteChatId(null);
  }

  async function handleDeleteChat(targetId) {
    setConfirmDeleteChatId(null);
    try {
      await deleteChat(apiKey, targetId);
      if (chatId === targetId) {
        persistChatId(null);
        setMessages([]);
        setActiveCitation(null);
      }
      await fetchChats(true);
      onNotify("Conversation deleted.", "success");
    } catch (err) {
      if (err.isAuthError) {
        onAuthError(err.message);
        return;
      }
      onNotify(err.message || "Could not delete conversation.", "error");
    }
  }

  async function sendQuestion(rawText) {
    const query = rawText.trim();
    if (!query || sending || rateLimited) return;

    if (queryAbortRef.current) queryAbortRef.current.abort();
    const controller = new AbortController();
    queryAbortRef.current = controller;

    const userMsg = {
      id: `user-${Date.now()}`,
      role: "user",
      text: query,
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setError("");
    setSending(true);

    try {
      const data = await queryChat(apiKey, query, chatId, controller.signal);
      if (data?.chat_id) {
        persistChatId(data.chat_id);
      }
      const assistantMsg = {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        text: data.answer || "No answer returned.",
        citations: Array.isArray(data.citations) ? data.citations : [],
        source: data.source || "context",
      };
      setMessages((prev) => [...prev, assistantMsg]);
      setQueriesThisSession((c) => c + 1);
      fetchChats(true);
    } catch (err) {
      if (err.name === "AbortError") return;
      if (err.isAuthError) {
        onAuthError(err.message);
        return;
      }
      if (err.isRateLimit) {
        setRateLimited(true);
        onNotify("Daily query limit reached (100 queries/day).", "warning");
        return;
      }
      setError(err.message || "Failed to get an answer.");
    } finally {
      setSending(false);
    }
  }

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendQuestion(input);
    }
  }

  return (
    <section
      className={`chat-layout ${activeCitation ? "has-drawer" : ""}`}
      aria-label="Document chat"
    >
      {/* Left Conversations Sidebar */}
      <aside className="clay-card chat-sidebar" aria-label="Chat history">
        <div className="chat-sidebar-head">
          <h2 className="h3-title">History</h2>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={handleNewChat}
          >
            + New chat
          </button>
        </div>

        {chatsError && (
          <div className="clay-alert clay-alert-card clay-alert--error" role="alert">
            <span className="clay-alert-icon">!</span>
            <span>{chatsError}</span>
          </div>
        )}

        {loadingChats && chats.length === 0 ? (
          <div className="chat-sidebar-empty">
            <p className="caption">Loading conversations...</p>
          </div>
        ) : chats.length === 0 ? (
          <div className="chat-sidebar-empty">
            <div className="clay-sculpture" style={{ width: "62px", height: "62px", borderRadius: "20px" }} aria-hidden="true">
              <div className="clay-sculpture-inner" style={{ width: "38px", height: "38px", borderRadius: "12px" }}>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                </svg>
              </div>
            </div>
            <div style={{ fontWeight: 600, fontSize: "13.5px" }}>No conversations yet</div>
            <p className="caption">
              Ask your first question to start a persistent chat thread.
            </p>
          </div>
        ) : (
          <div className="chat-list">
            {chats.map((c) => {
              const isActive = c.id === chatId;
              return (
                <div
                  key={c.id}
                  className={`chat-item ${isActive ? "is-active" : ""}`}
                >
                  <button
                    type="button"
                    className="chat-item-select"
                    onClick={() => loadChatMessages(c.id)}
                  >
                    <span className="chat-item-title">
                      {c.title || "Untitled conversation"}
                    </span>
                    <span className="chat-item-meta">
                      <span className="mono tabular">{c.message_count ?? 0} msgs</span>
                      <span>{formatChatTime(c.created_at)}</span>
                    </span>
                  </button>

                  <div className="chat-item-actions">
                    {confirmDeleteChatId === c.id ? (
                      <div className="confirm-inline">
                        <span>Delete?</span>
                        <button
                          type="button"
                          className="btn btn-sm btn-danger-tint"
                          onClick={() => handleDeleteChat(c.id)}
                        >
                          Confirm
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => setConfirmDeleteChatId(null)}
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => setConfirmDeleteChatId(c.id)}
                        aria-label={`Delete conversation ${c.title || ""}`}
                      >
                        Delete
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </aside>

      {/* Main Chat Transcript & Composer */}
      <div className="clay-card chat-main">
        <div className="chat-transcript" aria-live="polite">
          {loadingMessages ? (
            <div className="empty-state">
              <p className="caption" style={{ fontSize: "14px" }}>
                Restoring conversation...
              </p>
            </div>
          ) : messages.length === 0 && !sending ? (
            <div className="empty-state">
              <div className="clay-sculpture" aria-hidden="true">
                <div className="clay-sculpture-inner">
                  <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                  </svg>
                </div>
              </div>
              <h2 className="h2-title">Ask your documents anything</h2>
              <p className="caption" style={{ maxWidth: "420px", fontSize: "14px" }}>
                Answers are grounded in your uploaded files and include clickable source citations.
              </p>
              <div className="chips-wrap">
                {SUGGESTED_QUESTIONS.map((q) => (
                  <button
                    key={q}
                    type="button"
                    className="clay-chip"
                    onClick={() => sendQuestion(q)}
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`msg-row ${msg.role === "user" ? "is-user" : "is-assistant"}`}
              >
                <div className="msg-bubble">
                  {msg.role === "assistant" ? (
                    <AnswerWithCitations
                      text={msg.text}
                      citations={msg.citations}
                      messageId={msg.id}
                      selectedCitationKey={activeCitation?.key}
                      onSelectCitation={setActiveCitation}
                    />
                  ) : (
                    msg.text
                  )}
                </div>
              </div>
            ))
          )}

          {sending && (
            <div className="msg-row is-assistant" aria-label="Assistant is thinking">
              <div className="msg-bubble">
                <div className="thinking-dots">
                  <span className="thinking-dot" />
                  <span className="thinking-dot" />
                  <span className="thinking-dot" />
                </div>
              </div>
            </div>
          )}

          <div ref={transcriptEndRef} />
        </div>

        {error && (
          <div className="clay-alert clay-alert--error" role="alert">
            <span className="clay-alert-icon">!</span>
            <span>{error}</span>
          </div>
        )}

        {rateLimited ? (
          <div className="clay-alert clay-alert-card clay-alert--warning" role="alert">
            <span className="clay-alert-icon">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
                <line x1="12" y1="9" x2="12" y2="13" />
                <line x1="12" y1="17" x2="12.01" y2="17" />
              </svg>
            </span>
            <div>
              <strong>Daily limit reached (100 queries/day)</strong>
              <div className="caption">
                Your conversation above is preserved. Please try again tomorrow.
              </div>
            </div>
          </div>
        ) : (
          <form
            className="composer-wrap"
            onSubmit={(e) => {
              e.preventDefault();
              sendQuestion(input);
            }}
          >
            <div className="composer-row">
              <label htmlFor="chat-composer" className="field-label" style={{ display: "none" }}>
                Ask a question
              </label>
              <textarea
                id="chat-composer"
                className="clay-input composer-input"
                placeholder="Ask a question about your documents... (Enter to send, Shift+Enter for newline)"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                disabled={sending}
                rows={1}
              />
              <button
                type="submit"
                className="btn btn-primary"
                disabled={sending || !input.trim()}
              >
                {sending ? "Thinking..." : "Send"}
              </button>
            </div>
            <div className="composer-footer">
              <span className="caption">
                Enter to send · Shift+Enter for newline
              </span>
              <span className="caption mono tabular">
                {queriesThisSession} sent this session · 100/day quota
              </span>
            </div>
          </form>
        )}
      </div>

      {activeCitation && (
        <aside className="clay-card citation-drawer" aria-label="Grounded source citation">
          <div className="drawer-header">
            <div>
              <span className="status-pill status-ready">
                Citation [{activeCitation.index}]
              </span>
              {activeCitation.citation?.chunk_id && (
                <div className="caption mono" style={{ marginTop: "6px" }}>
                  chunk: {activeCitation.citation.chunk_id}
                </div>
              )}
            </div>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setActiveCitation(null)}
              aria-label="Close citation drawer"
            >
              Close
            </button>
          </div>
          <div className="drawer-chunk-box">
            {activeCitation.citation?.text || "No source text available."}
          </div>
        </aside>
      )}
    </section>
  );
}
