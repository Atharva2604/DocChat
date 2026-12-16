import React, { useEffect, useRef, useState } from "react";
import { loginUser, registerUser } from "../api.js";

function getPasswordStrength(password) {
  if (!password) return { label: "Minimum 8 characters", tone: "muted" };
  if (password.length < 8) return { label: "Too short (min 8 characters)", tone: "error" };

  let score = 0;
  if (password.length >= 10) score += 1;
  if (/[A-Z]/.test(password) && /[a-z]/.test(password)) score += 1;
  if (/\d/.test(password)) score += 1;
  if (/[^A-Za-z0-9]/.test(password)) score += 1;

  if (score >= 3) return { label: "Strong password", tone: "success" };
  if (score >= 1) return { label: "Fair password — add numbers or symbols", tone: "warning" };
  return { label: "Weak password — mix letters and numbers", tone: "warning" };
}

export default function Auth({ initialError, onAuthenticated, onNotify }) {
  const [tab, setTab] = useState("signin"); // "signin" | "register"

  // Sign in state
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");

  // Register state
  const [tenantName, setTenantName] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  // Feedback state
  const [loading, setLoading] = useState(false);
  const [bannerError, setBannerError] = useState(initialError || "");
  const [fieldErrors, setFieldErrors] = useState({});
  const [conflictEmail, setConflictEmail] = useState(false);

  // One-time API key reveal after registration
  const [pendingAuth, setPendingAuth] = useState(null);
  const [copied, setCopied] = useState(false);

  const abortRef = useRef(null);

  useEffect(() => {
    if (initialError) {
      setBannerError(initialError);
    }
  }, [initialError]);

  useEffect(() => {
    return () => {
      if (abortRef.current) abortRef.current.abort();
    };
  }, []);

  function switchTab(nextTab) {
    setTab(nextTab);
    setBannerError("");
    setFieldErrors({});
    setConflictEmail(false);
  }

  async function handleSignIn(e) {
    e.preventDefault();
    const nextErrors = {};
    if (!loginEmail.trim()) nextErrors.loginEmail = "Email is required.";
    if (!loginPassword) nextErrors.loginPassword = "Password is required.";
    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      return;
    }

    if (abortRef.current) abortRef.current.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setBannerError("");
    setFieldErrors({});

    try {
      const data = await loginUser(
        { email: loginEmail.trim(), password: loginPassword },
        controller.signal
      );
      onNotify(`Signed in as ${data.email}`, "success");
      onAuthenticated({
        token: data.access_token,
        apiKey: "",
        user: { email: data.email, tenant: data.tenant },
      });
    } catch (err) {
      if (err.name === "AbortError") return;
      setBannerError(err.message || "Invalid email or password");
    } finally {
      setLoading(false);
    }
  }

  async function handleRegister(e) {
    e.preventDefault();
    const nextErrors = {};
    if (!tenantName.trim()) {
      nextErrors.tenantName = "Company or workspace name is required.";
    }
    if (!regEmail.trim()) {
      nextErrors.regEmail = "Email is required.";
    }
    if (!regPassword || regPassword.length < 8) {
      nextErrors.regPassword = "Password must be at least 8 characters.";
    }
    if (confirmPassword !== regPassword) {
      nextErrors.confirmPassword = "Passwords do not match.";
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      return;
    }

    if (abortRef.current) abortRef.current.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setBannerError("");
    setFieldErrors({});
    setConflictEmail(false);

    try {
      const data = await registerUser(
        {
          tenant_name: tenantName.trim(),
          email: regEmail.trim(),
          password: regPassword,
        },
        controller.signal
      );

      setPendingAuth({
        token: data.access_token,
        apiKey: data.api_key || "",
        user: { email: data.email, tenant: data.tenant },
      });
      setCopied(false);
      onNotify("Account created. Save your API key now.", "success");
    } catch (err) {
      if (err.name === "AbortError") return;
      if (err.status === 409) {
        setConflictEmail(true);
        setFieldErrors({ regEmail: "That email is already registered" });
        return;
      }
      if (err.status === 400) {
        const msg = err.detail || err.message || "Please check your details.";
        const lower = msg.toLowerCase();
        if (lower.includes("email")) {
          setFieldErrors({ regEmail: msg });
        } else if (lower.includes("password")) {
          setFieldErrors({ regPassword: msg });
        } else if (lower.includes("tenant") || lower.includes("workspace") || lower.includes("name")) {
          setFieldErrors({ tenantName: msg });
        } else {
          setBannerError(msg);
        }
        return;
      }
      setBannerError(err.message || "Could not create account.");
    } finally {
      setLoading(false);
    }
  }

  async function handleCopyKey() {
    if (!pendingAuth?.apiKey) return;
    try {
      await navigator.clipboard.writeText(pendingAuth.apiKey);
      setCopied(true);
      onNotify("API key copied to clipboard.", "success");
    } catch {
      onNotify("Copy failed — please select and copy the key manually.", "warning");
    }
  }

  function handleContinueAfterRegister() {
    if (!pendingAuth) return;
    onAuthenticated(pendingAuth);
  }

  const strength = getPasswordStrength(regPassword);

  return (
    <section className="setup-wrap" aria-label="Authentication">
      <div className="clay-card setup-card">
        <div className="setup-header">
          <h1 className="h1-title">Welcome to DocChat</h1>
          <p className="caption" style={{ fontSize: "14px" }}>
            Sign in or create a workspace to upload documents and ask grounded questions.
          </p>
        </div>

        {bannerError && (
          <div className="clay-alert clay-alert-card clay-alert--error" role="alert">
            <span className="clay-alert-icon">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <circle cx="12" cy="12" r="10" />
                <line x1="12" y1="8" x2="12" y2="12" />
                <line x1="12" y1="16" x2="12.01" y2="16" />
              </svg>
            </span>
            <span>{bannerError}</span>
          </div>
        )}

        {pendingAuth ? (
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
                <strong>Save this now, it won&apos;t be shown again.</strong> Your workspace API key is shown once for programmatic access.
              </span>
            </div>

            {pendingAuth.apiKey && (
              <div className="key-code-box">
                <code className="key-code-text">{pendingAuth.apiKey}</code>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={handleCopyKey}
                >
                  {copied ? "Copied" : "Copy key"}
                </button>
              </div>
            )}

            <button
              type="button"
              className="btn btn-primary"
              onClick={handleContinueAfterRegister}
            >
              I&apos;ve saved my key — Continue to Documents
            </button>
          </div>
        ) : (
          <>
            <div className="setup-mode-switch" role="tablist" aria-label="Authentication tabs">
              <button
                type="button"
                role="tab"
                aria-selected={tab === "signin"}
                className={`mode-btn ${tab === "signin" ? "is-active" : ""}`}
                onClick={() => switchTab("signin")}
              >
                Sign in
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={tab === "register"}
                className={`mode-btn ${tab === "register" ? "is-active" : ""}`}
                onClick={() => switchTab("register")}
              >
                Register
              </button>
            </div>

            {tab === "signin" ? (
              <form onSubmit={handleSignIn} className="field" style={{ gap: "16px" }}>
                <div className="field">
                  <label htmlFor="signin-email" className="field-label">
                    Email
                  </label>
                  <input
                    id="signin-email"
                    type="email"
                    className="clay-input"
                    placeholder="you@company.com"
                    value={loginEmail}
                    onChange={(e) => setLoginEmail(e.target.value)}
                    disabled={loading}
                    autoComplete="email"
                    autoFocus
                  />
                  {fieldErrors.loginEmail && (
                    <span className="field-error">{fieldErrors.loginEmail}</span>
                  )}
                </div>

                <div className="field">
                  <label htmlFor="signin-password" className="field-label">
                    Password
                  </label>
                  <input
                    id="signin-password"
                    type="password"
                    className="clay-input"
                    placeholder="Enter your password"
                    value={loginPassword}
                    onChange={(e) => setLoginPassword(e.target.value)}
                    disabled={loading}
                    autoComplete="current-password"
                  />
                  {fieldErrors.loginPassword && (
                    <span className="field-error">{fieldErrors.loginPassword}</span>
                  )}
                </div>

                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={loading}
                >
                  {loading ? "Signing in..." : "Sign in"}
                </button>
              </form>
            ) : (
              <form onSubmit={handleRegister} className="field" style={{ gap: "16px" }}>
                <div className="field">
                  <label htmlFor="reg-tenant" className="field-label">
                    Company / workspace name
                  </label>
                  <input
                    id="reg-tenant"
                    type="text"
                    className="clay-input"
                    placeholder="e.g. Acme Research"
                    value={tenantName}
                    onChange={(e) => setTenantName(e.target.value)}
                    disabled={loading}
                    autoFocus
                  />
                  {fieldErrors.tenantName && (
                    <span className="field-error">{fieldErrors.tenantName}</span>
                  )}
                </div>

                <div className="field">
                  <label htmlFor="reg-email" className="field-label">
                    Email
                  </label>
                  <input
                    id="reg-email"
                    type="email"
                    className="clay-input"
                    placeholder="you@company.com"
                    value={regEmail}
                    onChange={(e) => setRegEmail(e.target.value)}
                    disabled={loading}
                    autoComplete="email"
                  />
                  {fieldErrors.regEmail && (
                    <span className="field-error">
                      {fieldErrors.regEmail}
                      {conflictEmail && (
                        <>
                          {" "}
                          <button
                            type="button"
                            className="inline-link-btn"
                            onClick={() => {
                              setLoginEmail(regEmail.trim());
                              switchTab("signin");
                            }}
                          >
                            Sign in instead
                          </button>
                        </>
                      )}
                    </span>
                  )}
                </div>

                <div className="field">
                  <label htmlFor="reg-password" className="field-label">
                    Password
                  </label>
                  <input
                    id="reg-password"
                    type="password"
                    className="clay-input"
                    placeholder="At least 8 characters"
                    value={regPassword}
                    onChange={(e) => setRegPassword(e.target.value)}
                    disabled={loading}
                    autoComplete="new-password"
                  />
                  <span className={`strength-hint strength-${strength.tone}`}>
                    {strength.label}
                  </span>
                  {fieldErrors.regPassword && (
                    <span className="field-error">{fieldErrors.regPassword}</span>
                  )}
                </div>

                <div className="field">
                  <label htmlFor="reg-confirm" className="field-label">
                    Confirm password
                  </label>
                  <input
                    id="reg-confirm"
                    type="password"
                    className="clay-input"
                    placeholder="Re-enter your password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    disabled={loading}
                    autoComplete="new-password"
                  />
                  {fieldErrors.confirmPassword && (
                    <span className="field-error">{fieldErrors.confirmPassword}</span>
                  )}
                </div>

                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={loading}
                >
                  {loading ? "Creating account..." : "Create account"}
                </button>
              </form>
            )}
          </>
        )}
      </div>
    </section>
  );
}
