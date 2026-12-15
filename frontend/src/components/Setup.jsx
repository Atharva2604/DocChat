import React, { useEffect, useRef, useState } from "react";
import { getWhoami, signupTenant } from "../api.js";

export default function Setup({ initialError, onAuthenticated, onNotify }) {
  const [mode, setMode] = useState("create"); // "create" | "existing"
  const [tenantName, setTenantName] = useState("");
  const [existingKey, setExistingKey] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(initialError || "");
  const [createdKey, setCreatedKey] = useState("");
  const [createdTenant, setCreatedTenant] = useState("");
  const [copied, setCopied] = useState(false);

  const abortRef = useRef(null);

  useEffect(() => {
    if (initialError) {
      setError(initialError);
    }
  }, [initialError]);

  useEffect(() => {
    return () => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
    };
  }, []);

  async function handleSignup(e) {
    e.preventDefault();
    const trimmed = tenantName.trim();
    if (!trimmed) {
      setError("Please enter a workspace name.");
      return;
    }

    if (abortRef.current) abortRef.current.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError("");

    try {
      const data = await signupTenant(trimmed, controller.signal);
      setCreatedKey(data.api_key);
      setCreatedTenant(trimmed);
      setCopied(false);
      onNotify("Workspace created. Save your API key now.", "success");
    } catch (err) {
      if (err.name === "AbortError") return;
      setError(err.message || "Could not create workspace.");
    } finally {
      setLoading(false);
    }
  }

  async function handleExistingSubmit(e) {
    e.preventDefault();
    const trimmed = existingKey.trim();
    if (!trimmed) {
      setError("Please paste your API key.");
      return;
    }

    if (abortRef.current) abortRef.current.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError("");

    try {
      const info = await getWhoami(trimmed, controller.signal);
      onNotify(`Signed in as ${info.tenant}`, "success");
      onAuthenticated(trimmed, info.tenant);
    } catch (err) {
      if (err.name === "AbortError") return;
      setError(err.message || "Could not verify that API key.");
    } finally {
      setLoading(false);
    }
  }

  async function handleCopyKey() {
    if (!createdKey) return;
    try {
      await navigator.clipboard.writeText(createdKey);
      setCopied(true);
      onNotify("API key copied to clipboard.", "success");
    } catch {
      onNotify("Copy failed — please select and copy the key manually.", "warning");
    }
  }

  function handleContinue() {
    if (!createdKey) return;
    onAuthenticated(createdKey, createdTenant);
  }

  return (
    <section className="setup-wrap" aria-label="Workspace setup">
      <div className="clay-card setup-card">
        <div className="setup-header">
          <h1 className="h1-title">Welcome to DocChat</h1>
          <p className="caption" style={{ fontSize: "14px" }}>
            Upload your documents, watch live processing, and ask grounded questions with source citations.
          </p>
        </div>

        {error && (
          <div className="clay-alert clay-alert-card clay-alert--error" role="alert">
            <span className="clay-alert-icon">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <circle cx="12" cy="12" r="10" />
                <line x1="12" y1="8" x2="12" y2="12" />
                <line x1="12" y1="16" x2="12.01" y2="16" />
              </svg>
            </span>
            <span>{error}</span>
          </div>
        )}

        {createdKey ? (
          <div className="key-reveal-card" aria-live="polite">
            <div className="clay-alert clay-alert-card clay-alert--warning">
              <span className="clay-alert-icon">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
                  <line x1="12" y1="9" x2="12" y2="13" />
                  <line x1="12" y1="17" x2="12.01" y2="17" />
                </svg>
              </span>
              <span>
                <strong>Save this now, it won&apos;t be shown again.</strong> Store this API key somewhere safe before continuing.
              </span>
            </div>

            <div className="key-code-box">
              <code className="key-code-text">{createdKey}</code>
              <button
                type="button"
                className="btn btn-sm"
                onClick={handleCopyKey}
              >
                {copied ? "Copied" : "Copy key"}
              </button>
            </div>

            <button
              type="button"
              className="btn btn-primary"
              onClick={handleContinue}
            >
              I&apos;ve saved my key — Continue to Documents
            </button>
          </div>
        ) : (
          <>
            <div className="setup-mode-switch" role="tablist" aria-label="Setup mode">
              <button
                type="button"
                role="tab"
                aria-selected={mode === "create"}
                className={`mode-btn ${mode === "create" ? "is-active" : ""}`}
                onClick={() => {
                  setMode("create");
                  setError("");
                }}
              >
                Create workspace
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "existing"}
                className={`mode-btn ${mode === "existing" ? "is-active" : ""}`}
                onClick={() => {
                  setMode("existing");
                  setError("");
                }}
              >
                I already have a key
              </button>
            </div>

            {mode === "create" ? (
              <form onSubmit={handleSignup} className="field" style={{ gap: "18px" }}>
                <div className="field">
                  <label htmlFor="tenant-name" className="field-label">
                    Tenant / Workspace Name
                  </label>
                  <input
                    id="tenant-name"
                    type="text"
                    className="clay-input"
                    placeholder="e.g. acme-research"
                    value={tenantName}
                    onChange={(e) => setTenantName(e.target.value)}
                    disabled={loading}
                    autoFocus
                  />
                </div>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={loading}
                >
                  {loading ? "Creating workspace..." : "Generate API Key"}
                </button>
              </form>
            ) : (
              <form onSubmit={handleExistingSubmit} className="field" style={{ gap: "18px" }}>
                <div className="field">
                  <label htmlFor="existing-api-key" className="field-label">
                    Existing API Key
                  </label>
                  <input
                    id="existing-api-key"
                    type="password"
                    className="clay-input mono"
                    placeholder="dc_live_..."
                    value={existingKey}
                    onChange={(e) => setExistingKey(e.target.value)}
                    disabled={loading}
                    autoFocus
                  />
                </div>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={loading}
                >
                  {loading ? "Verifying key..." : "Connect Workspace"}
                </button>
              </form>
            )}
          </>
        )}
      </div>
    </section>
  );
}
