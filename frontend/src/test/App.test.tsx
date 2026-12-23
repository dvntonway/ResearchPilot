import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { resolveApiBaseUrl } from "../api/client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("ResearchPilot Frontend", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders AuthView and completes register -> login -> workbench -> upload -> ask -> citation", async () => {
    const user = {
      id: "11111111-1111-1111-1111-111111111111",
      email: "ada@example.com",
      full_name: "Ada Lovelace",
      is_active: true,
      created_at: "2026-12-23T00:00:00Z",
    };
    const doc = {
      id: "22222222-2222-2222-2222-222222222222",
      filename: "attention.md",
      content_type: "text/markdown",
      file_size_bytes: 128,
      file_hash: "a".repeat(64),
      status: "ready",
      error_message: null,
      chunk_count: 1,
      embedding_model: "mock-embedding-v1",
      created_at: "2026-12-23T00:00:00Z",
      updated_at: "2026-12-23T00:00:00Z",
    };
    const askResp = {
      question: "What does attention use?",
      answer: "It relies on self-attention mechanisms [Source 1].",
      model_used: "mock-llm-v1",
      citations: [
        {
          source_number: 1,
          chunk_id: "33333333-3333-3333-3333-333333333333",
          document_id: doc.id,
          filename: "attention.md",
          chunk_index: 0,
          page_number: 2,
          score: 0.92,
          excerpt: "Self-attention connects all positions.",
        },
      ],
    };

    let docsList = [] as (typeof doc)[];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.endsWith("/api/v1/auth/register") && method === "POST") {
        return jsonResponse(user, 201);
      }
      if (url.endsWith("/api/v1/auth/login") && method === "POST") {
        return jsonResponse({ access_token: "jwt-token-123", token_type: "bearer" }, 200);
      }
      if (url.endsWith("/api/v1/auth/me") && method === "GET") {
        return jsonResponse(user, 200);
      }
      if (url.includes("/api/v1/documents") && method === "GET") {
        return jsonResponse({ items: docsList, total: docsList.length, skip: 0, limit: 50 }, 200);
      }
      if (url.endsWith("/api/v1/documents") && method === "POST") {
        docsList = [doc];
        return jsonResponse(doc, 201);
      }
      if (url.endsWith("/api/v1/rag/ask") && method === "POST") {
        return jsonResponse(askResp, 200);
      }
      return jsonResponse({ error: { code: "NOT_FOUND", message: "Not found" } }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    // Switch to Create Account
    fireEvent.click(screen.getByRole("tab", { name: /create account/i }));
    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: "ada@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/password/i), {
      target: { value: "StrongPass123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create account & enter/i }));

    // Workbench loads
    await waitFor(() => {
      expect(screen.getByText("ada@example.com")).toBeInTheDocument();
    });

    // Upload a valid markdown file
    const fileInput = screen.getByLabelText(/upload research document/i);
    const file = new File(["# Attention\nSelf-attention."], "attention.md", {
      type: "text/markdown",
    });
    fireEvent.change(fileInput, { target: { files: [file] } });

    await waitFor(() => {
      expect(screen.getByText("attention.md")).toBeInTheDocument();
      expect(screen.getByText("1 chunks")).toBeInTheDocument();
    });

    // Ask a question
    const textarea = screen.getByLabelText(/ask a question/i);
    fireEvent.change(textarea, { target: { value: "What does attention use?" } });
    fireEvent.click(screen.getByRole("button", { name: /^ask$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Self-attention connects all positions\./i)).toBeInTheDocument();
      expect(screen.getByText("score 0.92")).toBeInTheDocument();
      expect(screen.getByText("Page: 2")).toBeInTheDocument();
    });

    // Verify research session persisted scoped to user.id
    const stored = localStorage.getItem(`researchpilot_sessions:${user.id}`);
    expect(stored).toContain("What does attention use?");
  });

  it("rejects invalid file extension client-side without calling upload API", async () => {
    const user = {
      id: "11111111-1111-1111-1111-111111111111",
      email: "ada@example.com",
      full_name: null,
      is_active: true,
      created_at: "2026-12-23T00:00:00Z",
    };
    localStorage.setItem("researchpilot_access_token", "valid-token");

    const fetchMock = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) return jsonResponse(user, 200);
      if (url.includes("/api/v1/documents")) {
        return jsonResponse({ items: [], total: 0, skip: 0, limit: 50 }, 200);
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    await waitFor(() => expect(screen.getByText("ada@example.com")).toBeInTheDocument());

    const fileInput = screen.getByLabelText(/upload research document/i);
    const badFile = new File(["binary"], "malware.exe", { type: "application/octet-stream" });
    fireEvent.change(fileInput, { target: { files: [badFile] } });

    expect(
      screen.getByText(/Unsupported file type\. Allowed formats: \.pdf, \.txt, \.md\./i),
    ).toBeInTheDocument();
    // Ensure POST /documents was never called
    expect(fetchMock.mock.calls.some((c) => String(c[0]).endsWith("/documents") && c[1]?.method === "POST")).toBe(
      false,
    );
  });

  it("handles 401 unauthorized by clearing session and showing sign-in notice", async () => {
    localStorage.setItem("researchpilot_access_token", "expired-token");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          { error: { code: "TOKEN_EXPIRED", message: "Expired", request_id: "req_1", details: null } },
          401,
        ),
      ),
    );

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText(/Your session expired\. Please sign in again\./i)).toBeInTheDocument();
    });
    expect(localStorage.getItem("researchpilot_access_token")).toBeNull();
  });

  it("normalizes VITE_API_BASE_URL and warns in production when omitted", () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    expect(resolveApiBaseUrl(" https://api.researchpilot.example.com/// ", true)).toBe(
      "https://api.researchpilot.example.com",
    );
    expect(warnSpy).not.toHaveBeenCalled();

    expect(resolveApiBaseUrl("", true)).toBe("");
    expect(warnSpy).toHaveBeenCalledTimes(1);
  });
});
