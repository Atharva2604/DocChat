import React, { useEffect, useRef, useState } from "react";
import { queryChat } from "../api.js";

const SUGGESTED_QUESTIONS = [
  "Summarize the main points of my documents.",
  "What key dates, numbers, or metrics are mentioned?",
  "What are the main conclusions or recommendations?",
];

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
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [rateLimited, setRateLimited] = useState(false);
  const [error, setError] = useState("");
  const [activeCitation, setActiveCitation] = useState(null);
  const [queriesThisSession, setQueriesThisSession] = useState(0);

  const transcriptEndRef = useRef(null);
  const abortRef = useRef(null);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  useEffect(() => {
    return () => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
    };
  }, []);

  async function sendQuestion(rawText) {
    const query = rawText.trim();
    if (!query || sending || rateLimited) return;

    if (abortRef.current) abortRef.current.abort();
    const controller = new AbortController();
    abortRef.current = controller;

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
      const data = await queryChat(apiKey, query, controller.signal);
      const assistantMsg = {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        text: data.answer || "No answer returned.",
        citations: Array.isArray(data.citations) ? data.citations : [],
      };
      setMessages((prev) => [...prev, assistantMsg]);
      setQueriesThisSession((c) => c + 1);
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
      <div className="clay-card chat-main">
        <div className="chat-transcript" aria-live="polite">
          {messages.length === 0 && !sending ? (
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
