import React, { useEffect, useRef, useState } from "react";
import {
  API_KEY_STORAGE_KEY,
  TOKEN_STORAGE_KEY,
  USER_STORAGE_KEY,
  getAuthMe,
} from "./api.js";
import Auth from "./components/Auth.jsx";
import Documents from "./components/Documents.jsx";
import Chat from "./components/Chat.jsx";
import Toast from "./components/Toast.jsx";

function maskKey(key) {
  if (!key) return "";
  if (key.length <= 12) return "••••••••";
  return `${key.slice(0, 8)}...${key.slice(-4)}`;
}

function readStoredUser() {
  try {
    const raw = localStorage.getItem(USER_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export default function App() {
  const [token, setToken] = useState(
    () => localStorage.getItem(TOKEN_STORAGE_KEY) || ""
  );
  const [apiKey, setApiKey] = useState(
    () => localStorage.getItem(API_KEY_STORAGE_KEY) || ""
  );
  const [user, setUser] = useState(() => readStoredUser());
  const [view, setView] = useState(() =>
    localStorage.getItem(TOKEN_STORAGE_KEY) || localStorage.getItem(API_KEY_STORAGE_KEY)
      ? "documents"
      : "auth"
  );
  const [authError, setAuthError] = useState("");
  const [toasts, setToasts] = useState([]);

  const toastTimersRef = useRef({});

  const isAuthenticated = Boolean(token || apiKey);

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

  // Verify stored session on mount via GET /auth/me
  useEffect(() => {
    if (!token && !apiKey) return;
    const controller = new AbortController();

    getAuthMe(token, apiKey, controller.signal)
      .then((data) => {
        if (data && (data.email || data.tenant)) {
          const nextUser = {
            email: data.email || "",
            tenant: data.tenant || "",
          };
          setUser(nextUser);
          localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(nextUser));
        }
      })
      .catch((err) => {
        if (err.name === "AbortError") return;
        if (err.isAuthError) {
          handleClearAuth("Your session expired — please sign in again");
        }
      });

    return () => controller.abort();
  }, [token, apiKey]);

  function handleAuthenticated({ token: newToken, apiKey: newApiKey, user: newUser }) {
    if (newToken) {
      localStorage.setItem(TOKEN_STORAGE_KEY, newToken);
    }
    if (newApiKey) {
      localStorage.setItem(API_KEY_STORAGE_KEY, newApiKey);
    } else {
      localStorage.removeItem(API_KEY_STORAGE_KEY);
    }
    if (newUser) {
      localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(newUser));
    }

    setToken(newToken || "");
    setApiKey(newApiKey || "");
    setUser(newUser || null);
    setAuthError("");
    setView("documents");
  }

  function handleClearAuth(reason = "") {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(API_KEY_STORAGE_KEY);
    localStorage.removeItem(USER_STORAGE_KEY);
    localStorage.removeItem("docchat_active_chat_id");
    localStorage.removeItem("docchat_tenant");

    setToken("");
    setApiKey("");
    setUser(null);
    setAuthError(reason);
    setView("auth");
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
              {user?.tenant && user?.email
                ? `${user.tenant} · ${user.email}`
                : user?.tenant || user?.email || "Document Intelligence"}
            </span>
          </div>
        </div>

        {isAuthenticated && (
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

        {isAuthenticated && (
          <div className="header-right">
            {apiKey && (
              <div className="key-pill" title="Stored workspace API key">
                <span className="key-dot" aria-hidden="true" />
                <span className="mono">{maskKey(apiKey)}</span>
              </div>
            )}
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                handleClearAuth("");
                notify("Signed out.", "success");
              }}
            >
              Sign out
            </button>
          </div>
        )}
      </header>

      {!isAuthenticated || view === "auth" ? (
        <Auth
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
