// API and WebSocket client for DocChat.
// Never logs API keys or leaks raw network errors to the UI.

const API_BASE = "http://localhost:8000";
const WS_BASE = "ws://localhost:8000";

export class ApiError extends Error {
  constructor(message, status = 0, detail = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.isAuthError = status === 401;
    this.isRateLimit = status === 429;
  }
}

function mapHttpError(status, detail) {
  if (status === 401) {
    return "Your API key is invalid or expired. Please sign in again.";
  }
  if (status === 403) {
    return "You do not have permission to access this resource.";
  }
  if (status === 404) {
    return "The requested item could not be found.";
  }
  if (status === 413) {
    return "File exceeds the 10 MB maximum size limit.";
  }
  if (status === 415) {
    return "Unsupported file type. Please upload a .pdf, .docx, or .txt file.";
  }
  if (status === 429) {
    return detail || "Daily query limit reached (100/day).";
  }
  if (status >= 500) {
    return "The server encountered an error. Please try again in a moment.";
  }
  return detail || "Something went wrong. Please try again.";
}

async function request(path, { method = "GET", apiKey = "", body = null, isFormData = false, signal } = {}) {
  const headers = {};
  if (apiKey) {
    headers["X-API-Key"] = apiKey;
  }
  if (body && !isFormData) {
    headers["Content-Type"] = "application/json";
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body ? (isFormData ? body : JSON.stringify(body)) : undefined,
      signal,
    });
  } catch (err) {
    if (err && err.name === "AbortError") {
      throw err;
    }
    throw new ApiError("Unable to reach the DocChat server. Check that the backend is running.", 0);
  }

  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const detail = payload && typeof payload.detail === "string" ? payload.detail : "";
    throw new ApiError(mapHttpError(response.status, detail), response.status, detail);
  }

  return payload;
}

export async function signupTenant(name, signal) {
  return request("/auth/signup", {
    method: "POST",
    body: { name },
    signal,
  });
}

export async function getWhoami(apiKey, signal) {
  return request("/whoami", {
    method: "GET",
    apiKey,
    signal,
  });
}

export async function listDocuments(apiKey, signal) {
  return request("/documents", {
    method: "GET",
    apiKey,
    signal,
  });
}

export async function uploadDocuments(apiKey, files, signal) {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }
  return request("/documents", {
    method: "POST",
    apiKey,
    body: formData,
    isFormData: true,
    signal,
  });
}

export async function deleteDocument(apiKey, documentId, signal) {
  return request(`/documents/${encodeURIComponent(documentId)}`, {
    method: "DELETE",
    apiKey,
    signal,
  });
}

export async function queryChat(apiKey, query, chatId = null, signal) {
  return request("/chat/query", {
    method: "POST",
    apiKey,
    body: { query, chat_id: chatId || null },
    signal,
  });
}

export async function listChats(apiKey, signal) {
  return request("/chats", {
    method: "GET",
    apiKey,
    signal,
  });
}

export async function getChatMessages(apiKey, chatId, signal) {
  return request(`/chats/${encodeURIComponent(chatId)}/messages`, {
    method: "GET",
    apiKey,
    signal,
  });
}

export async function deleteChat(apiKey, chatId, signal) {
  return request(`/chats/${encodeURIComponent(chatId)}`, {
    method: "DELETE",
    apiKey,
    signal,
  });
}

/**
 * Connect to live document processing WebSocket.
 * Returns a cleanup function that closes the socket.
 */
export function connectDocumentSocket(documentId, apiKey, handlers = {}) {
  const { onProgress, onReady, onFailed, onAuthError, onError } = handlers;
  const url = `${WS_BASE}/ws/documents/${encodeURIComponent(documentId)}?api_key=${encodeURIComponent(apiKey)}`;

  let socket;
  let terminalReceived = false;
  let closedByCaller = false;

  try {
    socket = new WebSocket(url);
  } catch {
    if (onError) {
      onError("Could not open live progress connection.");
    }
    return () => {};
  }

  socket.onmessage = (event) => {
    const msg = typeof event.data === "string" ? event.data.trim() : "";
    if (!msg) return;

    if (msg === "processing") {
      if (onProgress) onProgress({ step: 1, stage: "processing", embeddingProgress: null });
      return;
    }

    if (msg === "parsing") {
      if (onProgress) onProgress({ step: 2, stage: "parsing", embeddingProgress: null });
      return;
    }

    if (msg === "chunking") {
      if (onProgress) onProgress({ step: 3, stage: "chunking", embeddingProgress: null });
      return;
    }

    if (msg.startsWith("embedding:")) {
      const count = msg.slice("embedding:".length).trim();
      if (onProgress) onProgress({ step: 4, stage: "embedding", embeddingProgress: count });
      return;
    }

    if (msg === "ready") {
      terminalReceived = true;
      if (onReady) onReady();
      return;
    }

    if (msg.startsWith("failed:")) {
      terminalReceived = true;
      const reason = msg.slice("failed:".length).trim() || "Document processing failed.";
      if (onFailed) onFailed(reason);
      return;
    }
  };

  socket.onclose = (event) => {
    if (closedByCaller || terminalReceived) {
      return;
    }

    if (event.code === 4401) {
      if (onAuthError) onAuthError("Your API key is invalid or expired.");
      return;
    }

    if (event.code === 4403) {
      if (onError) onError("Access denied for this document.");
      return;
    }

    if (event.code === 4404) {
      if (onError) onError("Document was not found for live tracking.");
      return;
    }

    // If the socket closed cleanly without a terminal frame, the worker may have
    // finished before the client connected — let the caller reconcile via list refresh.
    if (onError && !event.wasClean) {
      onError("Live progress connection closed unexpectedly.");
    }
  };

  return () => {
    closedByCaller = true;
    if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
      socket.close(1000, "Component unmounted");
    }
  };
}
