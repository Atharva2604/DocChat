// API and WebSocket client for DocChat.
// Never logs tokens or API keys, and maps network/HTTP errors to friendly messages.

// Same-origin by default (Vite proxies in dev, FastAPI serves the build in prod).
// Set VITE_API_URL only if the API lives on a different origin.
const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "");
const WS_BASE = API_BASE
  ? API_BASE.replace(/^http/, "ws")
  : `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}`;

export const TOKEN_STORAGE_KEY = "docchat_token";
export const API_KEY_STORAGE_KEY = "docchat_api_key";
export const USER_STORAGE_KEY = "docchat_user";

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
    return "Your session expired — please sign in again";
  }
  if (status === 403) {
    return "You do not have permission to access this resource.";
  }
  if (status === 404) {
    return "The requested item could not be found.";
  }
  if (status === 409) {
    return detail || "Conflict with existing data.";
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

async function request(
  path,
  {
    method = "GET",
    token = "",
    apiKey = "",
    skipAuth = false,
    body = null,
    isFormData = false,
    signal,
  } = {}
) {
  const headers = {};

  if (!skipAuth) {
    const activeToken = token || localStorage.getItem(TOKEN_STORAGE_KEY) || "";
    const activeApiKey = apiKey || localStorage.getItem(API_KEY_STORAGE_KEY) || "";

    if (activeToken) {
      headers["Authorization"] = `Bearer ${activeToken}`;
    }
    if (activeApiKey) {
      headers["X-API-Key"] = activeApiKey;
    }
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
    throw new ApiError(
      "Unable to reach the DocChat server. Check that the backend is running.",
      0
    );
  }

  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const detail =
      payload && typeof payload.detail === "string" ? payload.detail : "";
    throw new ApiError(mapHttpError(response.status, detail), response.status, detail);
  }

  return payload;
}

export async function registerUser({ tenant_name, email, password }, signal) {
  return request("/auth/register", {
    method: "POST",
    skipAuth: true,
    body: { tenant_name, email, password },
    signal,
  });
}

export async function loginUser({ email, password }, signal) {
  try {
    return await request("/auth/login", {
      method: "POST",
      skipAuth: true,
      body: { email, password },
      signal,
    });
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      throw new ApiError("Invalid email or password", 401, err.detail);
    }
    throw err;
  }
}

export async function getAuthMe(token = "", apiKey = "", signal) {
  return request("/auth/me", {
    method: "GET",
    token,
    apiKey,
    signal,
  });
}

export async function listDocuments(apiKey = "", signal) {
  return request("/documents", {
    method: "GET",
    apiKey,
    signal,
  });
}

export async function uploadDocuments(apiKey = "", files, signal) {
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

export async function deleteDocument(apiKey = "", documentId, signal) {
  return request(`/documents/${encodeURIComponent(documentId)}`, {
    method: "DELETE",
    apiKey,
    signal,
  });
}

export async function queryChat(apiKey = "", query, chatId = null, signal) {
  return request("/chat/query", {
    method: "POST",
    apiKey,
    body: { query, chat_id: chatId || null },
    signal,
  });
}

export async function listChats(apiKey = "", signal) {
  return request("/chats", {
    method: "GET",
    apiKey,
    signal,
  });
}

export async function getChatMessages(apiKey = "", chatId, signal) {
  return request(`/chats/${encodeURIComponent(chatId)}/messages`, {
    method: "GET",
    apiKey,
    signal,
  });
}

export async function deleteChat(apiKey = "", chatId, signal) {
  return request(`/chats/${encodeURIComponent(chatId)}`, {
    method: "DELETE",
    apiKey,
    signal,
  });
}

/**
 * Connect to live document processing WebSocket.
 * Prefers ?token=<docchat_token> and falls back to ?api_key= if no token is present.
 * Returns a cleanup function that closes the socket.
 */
export function connectDocumentSocket(documentId, apiKey = "", handlers = {}) {
  const { onProgress, onReady, onFailed, onAuthError, onError } = handlers;
  const activeToken = localStorage.getItem(TOKEN_STORAGE_KEY) || "";
  const activeApiKey = apiKey || localStorage.getItem(API_KEY_STORAGE_KEY) || "";

  const queryParam = activeToken
    ? `token=${encodeURIComponent(activeToken)}`
    : `api_key=${encodeURIComponent(activeApiKey)}`;

  const url = `${WS_BASE}/ws/documents/${encodeURIComponent(documentId)}?${queryParam}`;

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
      if (onAuthError) onAuthError("Your session expired — please sign in again");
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

    if (event.code === 4500) {
      if (onError) onError("Server error while tracking document progress.");
      return;
    }

    if (onError && !event.wasClean) {
      onError("Live progress connection closed unexpectedly.");
    }
  };

  return () => {
    closedByCaller = true;
    if (
      socket &&
      (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)
    ) {
      socket.close(1000, "Component unmounted");
    }
  };
}
