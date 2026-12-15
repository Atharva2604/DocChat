import React, { useEffect, useRef, useState } from "react";
import {
  connectDocumentSocket,
  deleteDocument,
  listDocuments,
  uploadDocument,
} from "../api.js";

const ACCEPTED_EXTENSIONS = [".pdf", ".docx", ".txt"];
const MAX_BYTES = 10 * 1024 * 1024; // 10 MB

const STEPPER_STAGES = [
  { key: "uploaded", label: "Uploaded" },
  { key: "parsing", label: "Parsing" },
  { key: "chunking", label: "Chunking" },
  { key: "embedding", label: "Embedding" },
  { key: "ready", label: "Ready" },
];

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const idx = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / Math.pow(1024, idx);
  return `${value >= 10 || idx === 0 ? Math.round(value) : value.toFixed(1)} ${units[idx]}`;
}

function formatTime(iso) {
  if (!iso) return "Just now";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function getFileExt(name = "") {
  const idx = name.lastIndexOf(".");
  return idx >= 0 ? name.slice(idx + 1).toLowerCase() : "doc";
}

function validateFile(file) {
  if (!file) return "No file selected.";
  const lower = file.name.toLowerCase();
  const validExt = ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext));
  if (!validExt) {
    return "Unsupported file type. Only .pdf, .docx, and .txt files are allowed.";
  }
  if (file.size > MAX_BYTES) {
    return "File exceeds the 10 MB maximum size limit.";
  }
  return "";
}

function DocumentStepper({ status, progress }) {
  const isReady = status === "ready";
  const isFailed = status === "failed";
  const activeStep = isReady ? 4 : progress ? progress.step : status === "processing" ? 1 : 0;

  return (
    <div className="stepper" aria-label="Document processing progress">
      {STEPPER_STAGES.map((stage, idx) => {
        const isDone = isReady || idx < activeStep;
        const isActive = !isReady && !isFailed && idx === activeStep;
        const isStepFailed = isFailed && idx === activeStep;

        return (
          <div
            key={stage.key}
            className={`step-item ${isDone ? "is-done" : ""} ${isActive ? "is-active" : ""} ${
              isStepFailed ? "is-failed" : ""
            }`}
          >
            <div className="step-node">
              {isDone ? (
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <polyline points="20 6 9 17 4 12" />
                </svg>
              ) : isStepFailed ? (
                "!"
              ) : (
                idx + 1
              )}
            </div>
            <span className="step-label">{stage.label}</span>
            {stage.key === "embedding" && progress && progress.embeddingProgress && (
              <span className="step-sub">{progress.embeddingProgress}</span>
            )}
          </div>
        );
      })}
    </div>
  );
}

export default function Documents({ apiKey, onAuthError, onNotify }) {
  const [documents, setDocuments] = useState([]);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState("");
  const [uploadError, setUploadError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [isDragging, setIsDragging] = useState(false);

  // Per-document live WS state: { [id]: { step, stage, embeddingProgress, error, justReady } }
  const [liveState, setLiveState] = useState({});
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const [deletingIds, setDeletingIds] = useState({});

  const fileInputRef = useRef(null);
  const socketsRef = useRef({});
  const listAbortRef = useRef(null);
  const uploadAbortRef = useRef(null);

  function closeAllSockets() {
    Object.values(socketsRef.current).forEach((closeFn) => {
      if (typeof closeFn === "function") closeFn();
    });
    socketsRef.current = {};
  }

  async function fetchDocuments(silent = false) {
    if (listAbortRef.current) listAbortRef.current.abort();
    const controller = new AbortController();
    listAbortRef.current = controller;

    if (!silent) setLoadingList(true);
    setListError("");

    try {
      const items = await listDocuments(apiKey, controller.signal);
      setDocuments(Array.isArray(items) ? items : []);
    } catch (err) {
      if (err.name === "AbortError") return;
      if (err.isAuthError) {
        onAuthError(err.message);
        return;
      }
      setListError(err.message || "Could not load documents.");
    } finally {
      setLoadingList(false);
    }
  }

  useEffect(() => {
    fetchDocuments();
    return () => {
      if (listAbortRef.current) listAbortRef.current.abort();
      if (uploadAbortRef.current) uploadAbortRef.current.abort();
      closeAllSockets();
    };
  }, [apiKey]);

  function attachSocket(documentId) {
    if (socketsRef.current[documentId]) {
      socketsRef.current[documentId]();
    }

    const cleanup = connectDocumentSocket(documentId, apiKey, {
      onProgress: ({ step, stage, embeddingProgress }) => {
        setDocuments((prev) =>
          prev.map((doc) =>
            doc.id === documentId ? { ...doc, status: "processing" } : doc
          )
        );
        setLiveState((prev) => ({
          ...prev,
          [documentId]: {
            ...(prev[documentId] || {}),
            step,
            stage,
            embeddingProgress,
            error: "",
          },
        }));
      },
      onReady: () => {
        setDocuments((prev) =>
          prev.map((doc) =>
            doc.id === documentId ? { ...doc, status: "ready" } : doc
          )
        );
        setLiveState((prev) => ({
          ...prev,
          [documentId]: {
            ...(prev[documentId] || {}),
            step: 4,
            stage: "ready",
            justReady: true,
          },
        }));
        onNotify("Document is ready for chat!", "success");
        delete socketsRef.current[documentId];

        setTimeout(() => {
          setLiveState((prev) => {
            if (!prev[documentId]) return prev;
            return {
              ...prev,
              [documentId]: { ...prev[documentId], justReady: false },
            };
          });
        }, 2200);
      },
      onFailed: (reason) => {
        setDocuments((prev) =>
          prev.map((doc) =>
            doc.id === documentId ? { ...doc, status: "failed" } : doc
          )
        );
        setLiveState((prev) => ({
          ...prev,
          [documentId]: {
            ...(prev[documentId] || {}),
            error: reason,
          },
        }));
        onNotify("Document processing failed.", "error");
        delete socketsRef.current[documentId];
      },
      onAuthError: (msg) => {
        delete socketsRef.current[documentId];
        onAuthError(msg);
      },
      onError: () => {
        delete socketsRef.current[documentId];
        fetchDocuments(true);
      },
    });

    socketsRef.current[documentId] = cleanup;
  }

  async function handleFileSelected(file) {
    if (!file) return;
    const validationErr = validateFile(file);
    if (validationErr) {
      setUploadError(validationErr);
      return;
    }

    if (uploadAbortRef.current) uploadAbortRef.current.abort();
    const controller = new AbortController();
    uploadAbortRef.current = controller;

    setUploadError("");
    setUploading(true);

    try {
      const result = await uploadDocument(apiKey, file, controller.signal);
      const docId = result.document_id;

      // Insert optimistic card immediately and connect WebSocket without delay
      const optimisticDoc = {
        id: docId,
        file_name: file.name,
        size_bytes: file.size,
        status: result.status || "pending",
        created_at: new Date().toISOString(),
      };

      setDocuments((prev) => [optimisticDoc, ...prev.filter((d) => d.id !== docId)]);
      setLiveState((prev) => ({
        ...prev,
        [docId]: { step: 0, stage: "uploaded", embeddingProgress: null, error: "" },
      }));

      attachSocket(docId);
      onNotify(`Uploaded ${file.name}. Tracking live progress...`, "success");
    } catch (err) {
      if (err.name === "AbortError") return;
      if (err.isAuthError) {
        onAuthError(err.message);
        return;
      }
      setUploadError(err.message || "Upload failed.");
    } finally {
      setUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  }

  async function handleDeleteConfirmed(documentId) {
    setConfirmDeleteId(null);
    setDeletingIds((prev) => ({ ...prev, [documentId]: true }));

    if (socketsRef.current[documentId]) {
      socketsRef.current[documentId]();
      delete socketsRef.current[documentId];
    }

    try {
      await deleteDocument(apiKey, documentId);
      setTimeout(() => {
        setDocuments((prev) => prev.filter((doc) => doc.id !== documentId));
        setDeletingIds((prev) => {
          const next = { ...prev };
          delete next[documentId];
          return next;
        });
      }, 220);
      onNotify("Document deleted.", "success");
    } catch (err) {
      setDeletingIds((prev) => {
        const next = { ...prev };
        delete next[documentId];
        return next;
      });
      if (err.isAuthError) {
        onAuthError(err.message);
        return;
      }
      onNotify(err.message || "Could not delete document.", "error");
    }
  }

  function handleDrop(e) {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer?.files?.[0];
    if (file) handleFileSelected(file);
  }

  return (
    <section className="docs-view" aria-label="Documents">
      <div className="section-head">
        <div>
          <h1 className="h1-title">Documents</h1>
          <p className="caption" style={{ fontSize: "14px", marginTop: "4px" }}>
            Upload .pdf, .docx, or .txt files (up to 10 MB) to index them for grounded chat.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => fetchDocuments()}
          disabled={loadingList}
        >
          {loadingList ? "Refreshing..." : "Refresh"}
        </button>
      </div>

      {/* Upload Dropzone */}
      <div
        role="button"
        tabIndex={0}
        className={`dropzone ${isDragging ? "is-dragging" : ""}`}
        aria-label="Upload document dropzone. Press Enter or click to browse files."
        onClick={() => !uploading && fileInputRef.current?.click()}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === " ") && !uploading) {
            e.preventDefault();
            fileInputRef.current?.click();
          }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,.docx,.txt"
          style={{ display: "none" }}
          onChange={(e) => handleFileSelected(e.target.files?.[0])}
          aria-label="Choose document file"
        />
        <div className="dropzone-icon">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
            <polyline points="17 8 12 3 7 8" />
            <line x1="12" y1="3" x2="12" y2="15" />
          </svg>
        </div>
        <div>
          <div className="h3-title">
            {uploading ? "Uploading document..." : "Drop a file here, or click to browse"}
          </div>
          <p className="caption" style={{ marginTop: "4px" }}>
            Supports PDF, DOCX, and TXT · Maximum size 10 MB
          </p>
        </div>
      </div>

      {uploadError && (
        <div className="clay-alert clay-alert--error" role="alert">
          <span className="clay-alert-icon">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <circle cx="12" cy="12" r="10" />
              <line x1="12" y1="8" x2="12" y2="12" />
              <line x1="12" y1="16" x2="12.01" y2="16" />
            </svg>
          </span>
          <span>{uploadError}</span>
        </div>
      )}

      {listError && (
        <div className="clay-alert clay-alert--error" role="alert">
          <span className="clay-alert-icon">!</span>
          <span>{listError}</span>
        </div>
      )}

      {/* Document List / Loading / Empty State */}
      {loadingList && documents.length === 0 ? (
        <div className="clay-card empty-state">
          <p className="caption" style={{ fontSize: "14px" }}>
            Loading your documents...
          </p>
        </div>
      ) : documents.length === 0 ? (
        <div className="clay-card empty-state">
          <div className="clay-sculpture" aria-hidden="true">
            <div className="clay-sculpture-inner">
              <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                <polyline points="14 2 14 8 20 8" />
                <line x1="16" y1="13" x2="8" y2="13" />
                <line x1="16" y1="17" x2="8" y2="17" />
              </svg>
            </div>
          </div>
          <h2 className="h2-title">Drop your first document</h2>
          <p className="caption" style={{ maxWidth: "380px", fontSize: "14px" }}>
            Upload a PDF, Word document, or text file above to watch live parsing, chunking, and embedding.
          </p>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => fileInputRef.current?.click()}
          >
            Choose a file
          </button>
        </div>
      ) : (
        <div className="docs-grid">
          {documents.map((doc, index) => {
            const live = liveState[doc.id];
            const isRemoving = Boolean(deletingIds[doc.id]);
            const isJustReady = Boolean(live?.justReady);
            const showStepper =
              doc.status === "pending" ||
              doc.status === "processing" ||
              Boolean(live);

            return (
              <article
                key={doc.id}
                tabIndex={0}
                className={`clay-card doc-card ${isJustReady ? "is-just-ready" : ""} ${
                  isRemoving ? "is-removing" : ""
                }`}
                style={{ animationDelay: `${Math.min(index * 40, 240)}ms` }}
              >
                <div className="doc-card-top">
                  <div className="doc-file-info">
                    <div className="doc-file-badge">{getFileExt(doc.file_name)}</div>
                    <div>
                      <div className="doc-title">{doc.file_name}</div>
                      <div className="doc-meta">
                        <span className="mono">{formatBytes(doc.size_bytes)}</span>
                        <span>·</span>
                        <span>{formatTime(doc.created_at)}</span>
                        <span>·</span>
                        <span className="mono">{doc.id.slice(0, 8)}</span>
                      </div>
                    </div>
                  </div>

                  <div className="doc-actions">
                    <span className={`status-pill status-${doc.status}`}>
                      {doc.status}
                    </span>

                    {confirmDeleteId === doc.id ? (
                      <div className="confirm-inline">
                        <span>Delete?</span>
                        <button
                          type="button"
                          className="btn btn-sm btn-danger-tint"
                          onClick={() => handleDeleteConfirmed(doc.id)}
                        >
                          Confirm
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => setConfirmDeleteId(null)}
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => setConfirmDeleteId(doc.id)}
                        disabled={isRemoving}
                        aria-label={`Delete ${doc.file_name}`}
                      >
                        Delete
                      </button>
                    )}
                  </div>
                </div>

                {showStepper && (
                  <DocumentStepper status={doc.status} progress={live} />
                )}

                {doc.status === "failed" && live?.error && (
                  <div className="clay-alert clay-alert-card clay-alert--error" role="alert">
                    <span className="clay-alert-icon">!</span>
                    <span>{live.error}</span>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
