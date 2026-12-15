import React, { useEffect, useRef, useState } from "react";
import { getWhoami } from "./api.js";
import Setup from "./components/Setup.jsx";
import Documents from "./components/Documents.jsx";
import Chat from "./components/Chat.jsx";
import Toast from "./components/Toast.jsx";

const STORAGE_KEY = "docchat_api_key";
const STORAGE_TENANT = "docchat_tenant";

function maskKey(key) {
  if (!key) return "";
  if (key.length <= 12) return "••••••••";
  return `${key.slice(0, 8)}...${key.slice(-4)}`;
}

export default function App() {
  const [apiKey, setApiKey] = useState(() => localStorage.getItem(STORAGE_KEY) || "");
  const [tenant, setTenant] = useState(() => localStorage.getItem(STORAGE_TENANT) || "");
  const [view, setView] = useState(() =>
    localStorage.getItem(STORAGE_KEY) ? "documents" : "setup"
  );
  const [authError, setAuthError] = useState("");
  const [confirmReset, setConfirmReset] = useState(false);
  const [toasts, setToasts] = useState([]);

  const toastTimersRef = useRef({});

  function dismissToast(id) {
    if (toastTimersRef.current[id]) {
      clearTimeout(toastTimersRef.current[id]);
      delete toastTimersRef.current[id];
    }
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }

  function notify(message, type = "success") {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev, { id, message, type }]);
    toastTimersRef.current[id] = setTimeout(() => {
      dismissToast(id);
    }, 4000);
  }

  useEffect(() => {
    return () => {
      Object.values(toastTimersRef.current).forEach(clearTimeout);
    };
  }, []);

  // Verify stored API key on initial mount if present
  useEffect(() => {
    if (!apiKey) return;
    const controller = new AbortController();

    getWhoami(apiKey, controller.signal)
      .then((data) => {
        if (data?.tenant) {
          setTenant(data.tenant);
          localStorage.setItem(STORAGE_TENANT, data.tenant);
        }
      })
      .catch((err) => {
        if (err.name === "AbortError") return;
        if (err.isAuthError) {
          handleClearAuth(err.message);
        }
      });

    return () => controller.abort();
  }, [apiKey]);

  function handleAuthenticated(newKey, tenantName) {
    localStorage.setItem(STORAGE_KEY, newKey);
    if (tenantName) {
      localStorage.setItem(STORAGE_TENANT, tenantName);
    }
    setApiKey(newKey);
    setTenant(tenantName || "");
    setAuthError("");
    setConfirmReset(false);
    setView("documents");
  }

  function handleClearAuth(reason = "") {
    localStorage.removeItem(STORAGE_KEY);
    localStorage.removeItem(STORAGE_TENANT);
    localStorage.removeItem("docchat_active_chat_id");
    setApiKey("");
    setTenant("");
    setConfirmReset(false);
    setAuthError(reason);
    setView("setup");
  }

  return (
    <div className="app-shell">
      <Toast toasts={toasts} onDismiss={dismissToast} />

      <header className="app-header">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
              <polyline points="14 2 14 8 20 8" />
              <path d="M9 15l2 2 4-4" />
            </svg>
          </div>
          <div>
            <span className="brand-name">DocChat</span>
            <span className="brand-sub">
              {tenant ? `Workspace: ${tenant}` : "Document Intelligence"}
            </span>
          </div>
        </div>

        {apiKey && (
          <nav className="segmented-track" aria-label="Primary views">
            <div
              className="segmented-thumb"
              style={{
                transform: view === "chat" ? "translateX(100%)" : "translateX(0%)",
              }}
              aria-hidden="true"
            />
            <button
              type="button"
              className={`segmented-btn ${view === "documents" ? "is-active" : ""}`}
              onClick={() => setView("documents")}
            >
              Documents
            </button>
            <button
              type="button"
              className={`segmented-btn ${view === "chat" ? "is-active" : ""}`}
              onClick={() => setView("chat")}
            >
              Chat
            </button>
          </nav>
        )}

        {apiKey && (
          <div className="header-right">
            <div className="key-pill">
              <span className="key-dot" aria-hidden="true" />
              <span className="mono">{maskKey(apiKey)}</span>
              {confirmReset ? (
                <>
                  <button
                    type="button"
                    className="btn btn-sm btn-danger-tint"
                    onClick={() => {
                      handleClearAuth("");
                      notify("API key cleared.", "success");
                    }}
                  >
                    Confirm
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setConfirmReset(false)}
                  >
                    Cancel
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setConfirmReset(true)}
                >
                  Reset
                </button>
              )}
            </div>
          </div>
        )}
      </header>

      {!apiKey || view === "setup" ? (
        <Setup
          initialError={authError}
          onAuthenticated={handleAuthenticated}
          onNotify={notify}
        />
      ) : view === "documents" ? (
        <Documents
          apiKey={apiKey}
          onAuthError={handleClearAuth}
          onNotify={notify}
        />
      ) : (
        <Chat
          apiKey={apiKey}
          onAuthError={handleClearAuth}
          onNotify={notify}
        />
      )}
    </div>
  );
}
