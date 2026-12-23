import type {
  ApiErrorEnvelope,
  AskResponse,
  DocumentResponse,
  DocumentStatus,
  PaginatedDocumentsResponse,
  SearchResponse,
  TokenResponse,
  UserResponse,
} from "./types";

export function resolveApiBaseUrl(rawBase: string | undefined, isProd = false): string {
  const normalized = (rawBase ?? "").trim().replace(/\/+$/, "");
  if (isProd && !normalized) {
    console.warn(
      "[ResearchPilot] VITE_API_BASE_URL is not set in production; falling back to same-origin requests.",
    );
  }
  return normalized;
}

const API_BASE = resolveApiBaseUrl(import.meta.env.VITE_API_BASE_URL, import.meta.env.PROD);

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId?: string;
  readonly details?: unknown;

  constructor(
    message: string,
    options: { status: number; code: string; requestId?: string; details?: unknown },
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = options.status;
    this.code = options.code;
    this.requestId = options.requestId;
    this.details = options.details;
  }
}

type UnauthorizedHandler = () => void;
let onUnauthorized: UnauthorizedHandler | null = null;

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  onUnauthorized = handler;
}

async function request<T>(
  path: string,
  options: RequestInit & { token?: string | null; skipAuthRedirect?: boolean } = {},
): Promise<T> {
  const { token, skipAuthRedirect, headers: customHeaders, ...rest } = options;
  const headers = new Headers(customHeaders);

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (rest.body && !(rest.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers,
  });

  if (response.status === 204) {
    return undefined as T;
  }

  let parsed: unknown = null;
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    parsed = await response.json().catch(() => null);
  }

  if (!response.ok) {
    const envelope = parsed as Partial<ApiErrorEnvelope> | null;
    const err = envelope?.error;
    const code = err?.code ?? `HTTP_${response.status}`;
    const message = err?.message ?? `Request failed with status ${response.status}.`;

    if (response.status === 401 && !skipAuthRedirect && onUnauthorized) {
      onUnauthorized();
    }

    throw new ApiClientError(message, {
      status: response.status,
      code,
      requestId: err?.request_id,
      details: err?.details,
    });
  }

  return parsed as T;
}

export const api = {
  register(payload: { email: string; password: string; full_name?: string }): Promise<UserResponse> {
    return request<UserResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
      skipAuthRedirect: true,
    });
  },

  login(payload: { email: string; password: string }): Promise<TokenResponse> {
    return request<TokenResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
      skipAuthRedirect: true,
    });
  },

  me(token: string): Promise<UserResponse> {
    return request<UserResponse>("/api/v1/auth/me", {
      method: "GET",
      token,
    });
  },

  listDocuments(
    token: string,
    params: { skip?: number; limit?: number; status?: DocumentStatus } = {},
  ): Promise<PaginatedDocumentsResponse> {
    const query = new URLSearchParams();
    if (params.skip !== undefined) query.set("skip", String(params.skip));
    if (params.limit !== undefined) query.set("limit", String(params.limit));
    if (params.status) query.set("status", params.status);
    const qs = query.toString();
    return request<PaginatedDocumentsResponse>(`/api/v1/documents${qs ? `?${qs}` : ""}`, {
      method: "GET",
      token,
    });
  },

  uploadDocument(token: string, file: File): Promise<DocumentResponse> {
    const form = new FormData();
    form.append("file", file);
    return request<DocumentResponse>("/api/v1/documents", {
      method: "POST",
      token,
      body: form,
    });
  },

  deleteDocument(token: string, documentId: string): Promise<void> {
    return request<void>(`/api/v1/documents/${documentId}`, {
      method: "DELETE",
      token,
    });
  },

  searchChunks(
    token: string,
    payload: { query: string; top_k?: number; document_ids?: string[]; min_score?: number },
  ): Promise<SearchResponse> {
    return request<SearchResponse>("/api/v1/rag/search", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    });
  },

  askQuestion(
    token: string,
    payload: { question: string; top_k?: number; document_ids?: string[]; min_score?: number },
  ): Promise<AskResponse> {
    return request<AskResponse>("/api/v1/rag/ask", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    });
  },
};
