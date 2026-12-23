import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  BookOpen,
  BookMarked,
  LogOut,
  Menu,
  Plus,
  Send,
  Trash2,
  X,
  AlertCircle,
} from "lucide-react";
import { ApiClientError, api } from "../api/client";
import type { Citation, DocumentResponse, DocumentStatus, ResearchTurn } from "../api/types";
import { useAuth } from "../context/AuthContext";
import { useResearchSessions } from "../hooks/useResearchSessions";
import { AnswerStream } from "./AnswerStream";
import { CitationInspector } from "./CitationInspector";
import { DocumentLibrary } from "./DocumentLibrary";

export function Workbench() {
  const { token, user, logout } = useAuth();
  const {
    sessions,
    activeSession,
    activeSessionId,
    setActiveSessionId,
    createSession,
    deleteSession,
    appendTurn,
  } = useResearchSessions(user?.id);

  // Documents state
  const [documents, setDocuments] = useState<DocumentResponse[]>([]);
  const [docTotal, setDocTotal] = useState(0);
  const [docsLoading, setDocsLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<DocumentStatus | "all">("all");
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);

  // Q&A & Citation Inspector state
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);
  const [activeTurnId, setActiveTurnId] = useState<string | null>(null);
  const [activeCitations, setActiveCitations] = useState<Citation[]>([]);
  const [activeSourceNumber, setActiveSourceNumber] = useState<number | null>(null);

  // Responsive mobile drawers
  const [leftDrawerOpen, setLeftDrawerOpen] = useState(false);
  const [rightDrawerOpen, setRightDrawerOpen] = useState(false);

  const loadDocuments = useCallback(async () => {
    if (!token) return;
    setDocsLoading(true);
    try {
      const res = await api.listDocuments(token, {
        skip: 0,
        limit: 50,
        ...(statusFilter !== "all" ? { status: statusFilter } : {}),
      });
      setDocuments(res.items);
      setDocTotal(res.total);
    } catch (err) {
      if (err instanceof ApiClientError && err.status !== 401) {
        setUploadError(err.message);
      }
    } finally {
      setDocsLoading(false);
    }
  }, [token, statusFilter]);

  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  // Keep inspector synced with latest turn of active session if none manually selected
  useEffect(() => {
    const turns = activeSession?.turns ?? [];
    if (turns.length === 0) {
      setActiveTurnId(null);
      setActiveCitations([]);
      setActiveSourceNumber(null);
      return;
    }
    const latest = turns[turns.length - 1];
    setActiveTurnId(latest.id);
    setActiveCitations(latest.citations);
    setActiveSourceNumber(latest.citations[0]?.source_number ?? null);
  }, [activeSessionId, activeSession?.turns.length]);

  const handleUploadFile = async (file: File) => {
    if (!token) return;
    setUploadError(null);
    const lower = file.name.toLowerCase();
    if (!lower.endsWith(".pdf") && !lower.endsWith(".txt") && !lower.endsWith(".md")) {
      setUploadError("Unsupported file type. Allowed formats: .pdf, .txt, .md.");
      return;
    }
    if (file.size === 0) {
      setUploadError("Uploaded file is empty.");
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setUploadError("File exceeds maximum allowed size of 10 MB.");
      return;
    }

    setUploading(true);
    try {
      await api.uploadDocument(token, file);
      await loadDocuments();
    } catch (err) {
      if (err instanceof ApiClientError) {
        setUploadError(err.message);
      } else {
        setUploadError("Upload failed due to a network error.");
      }
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteDocument = async (docId: string) => {
    if (!token) return;
    await api.deleteDocument(token, docId);
    setSelectedDocIds((prev) => prev.filter((id) => id !== docId));
    await loadDocuments();
  };

  const handleToggleSelect = (docId: string) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId],
    );
  };

  const handleAsk = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    const trimmed = question.trim();
    if (!trimmed) return;

    setAskError(null);
    setAsking(true);
    try {
      const res = await api.askQuestion(token, {
        question: trimmed,
        top_k: 5,
        ...(selectedDocIds.length > 0 ? { document_ids: selectedDocIds } : {}),
      });
      const turn: ResearchTurn = {
        id: crypto.randomUUID(),
        question: res.question,
        answer: res.answer,
        citations: res.citations,
        model_used: res.model_used,
        scopedDocumentIds: [...selectedDocIds],
        createdAt: new Date().toISOString(),
      };
      appendTurn(turn);
      setQuestion("");
      setActiveTurnId(turn.id);
      setActiveCitations(turn.citations);
      setActiveSourceNumber(turn.citations[0]?.source_number ?? null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setAskError(
          err.code === "RATE_LIMIT_EXCEEDED"
            ? "Query rate limit reached. Please wait a moment before asking again."
            : err.message,
        );
      } else {
        setAskError("Could not reach the ResearchPilot API.");
      }
    } finally {
      setAsking(false);
    }
  };

  const handleCitationClick = (turn: ResearchTurn, sourceNumber: number) => {
    setActiveTurnId(turn.id);
    setActiveCitations(turn.citations);
    setActiveSourceNumber(sourceNumber);
    setRightDrawerOpen(true);
  };

  const sidebarContent = (
    <div className="flex flex-col h-full">
      <div className="p-4 border-b border-rule">
        <div className="flex items-center justify-between mb-2.5">
          <h2 className="text-xs font-mono uppercase tracking-[0.14em] text-ink-muted">
            Sessions ({sessions.length})
          </h2>
          <button
            type="button"
            onClick={() => createSession()}
            className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs font-semibold text-terracotta hover:bg-terracotta/10 cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" aria-hidden="true" />
            New
          </button>
        </div>

        <ul className="space-y-1 max-h-40 overflow-y-auto">
          {sessions.map((s) => (
            <li key={s.id} className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => {
                  setActiveSessionId(s.id);
                  setLeftDrawerOpen(false);
                }}
                className={`flex-1 text-left truncate rounded px-2.5 py-1.5 text-xs transition-colors cursor-pointer ${
                  s.id === activeSessionId
                    ? "bg-ink text-paper font-medium"
                    : "text-ink hover:bg-sunken"
                }`}
              >
                {s.title}
              </button>
              {sessions.length > 1 && (
                <button
                  type="button"
                  onClick={() => deleteSession(s.id)}
                  aria-label={`Delete session ${s.title}`}
                  className="p-1 rounded text-ink-muted hover:text-crimson cursor-pointer"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              )}
            </li>
          ))}
        </ul>
      </div>

      <div className="flex-1 overflow-y-auto p-4">
        <DocumentLibrary
          documents={documents}
          total={docTotal}
          loading={docsLoading}
          uploading={uploading}
          uploadError={uploadError}
          statusFilter={statusFilter}
          selectedDocIds={selectedDocIds}
          onFilterChange={setStatusFilter}
          onToggleSelect={handleToggleSelect}
          onClearSelection={() => setSelectedDocIds([])}
          onUploadFile={handleUploadFile}
          onDeleteDocument={handleDeleteDocument}
          onRefresh={() => void loadDocuments()}
        />
      </div>
    </div>
  );

  return (
    <div className="h-screen flex flex-col bg-paper text-ink overflow-hidden">
      {/* Top Bar */}
      <header className="h-14 shrink-0 border-b border-rule bg-surface px-4 sm:px-6 flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => setLeftDrawerOpen(true)}
            aria-label="Open library and sessions"
            className="lg:hidden p-2 rounded-md border border-rule hover:bg-sunken cursor-pointer"
          >
            <Menu className="w-4 h-4" />
          </button>
          <div className="flex items-center gap-2">
            <BookOpen className="w-4 h-4 text-terracotta" aria-hidden="true" />
            <span className="font-serif text-lg font-semibold tracking-tight text-ink">
              ResearchPilot
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => setRightDrawerOpen(true)}
            className="xl:hidden inline-flex items-center gap-1.5 rounded-md border border-rule bg-paper px-2.5 py-1.5 text-xs font-medium text-ink hover:bg-sunken cursor-pointer"
          >
            <BookMarked className="w-3.5 h-3.5 text-verdigris" aria-hidden="true" />
            <span>Evidence ({activeCitations.length})</span>
          </button>

          <span className="hidden sm:inline font-mono text-xs text-ink-muted">
            {user?.email}
          </span>
          <button
            type="button"
            onClick={() => logout()}
            className="inline-flex items-center gap-1.5 rounded-md border border-rule px-2.5 py-1.5 text-xs font-medium text-ink hover:bg-sunken cursor-pointer"
          >
            <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">Sign Out</span>
          </button>
        </div>
      </header>

      {/* 3-Zone Workbench */}
      <div className="flex-1 flex min-h-0 relative">
        {/* Desktop Left Rail */}
        <aside className="hidden lg:flex lg:w-80 shrink-0 flex-col border-r border-rule bg-sunken/35">
          {sidebarContent}
        </aside>

        {/* Mobile Left Drawer */}
        {leftDrawerOpen && (
          <div className="fixed inset-0 z-40 lg:hidden flex">
            <div
              className="fixed inset-0 bg-ink/30"
              onClick={() => setLeftDrawerOpen(false)}
              aria-hidden="true"
            />
            <aside className="relative z-50 w-80 max-w-[85vw] bg-paper border-r border-rule flex flex-col h-full">
              <div className="flex items-center justify-between px-4 py-3 border-b border-rule">
                <span className="font-serif font-medium text-ink">Library &amp; Sessions</span>
                <button
                  type="button"
                  onClick={() => setLeftDrawerOpen(false)}
                  aria-label="Close library drawer"
                  className="p-1.5 rounded hover:bg-sunken cursor-pointer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="flex-1 min-h-0">{sidebarContent}</div>
            </aside>
          </div>
        )}

        {/* Center Monograph Q&A Stream + Composer */}
        <main className="flex-1 flex flex-col min-w-0">
          <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8">
            <AnswerStream
              turns={activeSession?.turns ?? []}
              asking={asking}
              activeTurnId={activeTurnId}
              activeSourceNumber={activeSourceNumber}
              onCitationClick={handleCitationClick}
            />
          </div>

          <div className="shrink-0 border-t border-rule bg-surface px-4 py-3.5 sm:px-8">
            <div className="max-w-3xl mx-auto">
              {askError && (
                <div
                  role="alert"
                  className="mb-2.5 flex items-center gap-2 rounded-md border border-crimson/30 bg-crimson/5 px-3 py-2 text-xs text-crimson"
                >
                  <AlertCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>{askError}</span>
                </div>
              )}

              <form onSubmit={handleAsk} className="flex items-end gap-2.5">
                <div className="flex-1">
                  <label htmlFor="rag-question" className="sr-only">
                    Ask a question about your uploaded research documents
                  </label>
                  <textarea
                    id="rag-question"
                    rows={2}
                    maxLength={2000}
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        void handleAsk(e);
                      }
                    }}
                    placeholder={
                      selectedDocIds.length > 0
                        ? `Ask across ${selectedDocIds.length} selected document(s)...`
                        : "Ask a question grounded in your research library..."
                    }
                    className="w-full resize-none rounded-md border border-rule bg-paper/70 px-3.5 py-2.5 text-base sm:text-sm text-ink placeholder:text-ink-muted/70 focus:bg-surface"
                  />
                </div>
                <button
                  type="submit"
                  disabled={asking || !question.trim()}
                  className="inline-flex items-center gap-1.5 rounded-md bg-terracotta hover:bg-terracotta-hover disabled:opacity-45 text-white font-semibold text-sm px-4 py-3 transition-colors cursor-pointer shrink-0"
                >
                  <Send className="w-4 h-4" aria-hidden="true" />
                  <span>{asking ? "Asking..." : "Ask"}</span>
                </button>
              </form>
            </div>
          </div>
        </main>

        {/* Desktop Right Citation Inspector */}
        <aside className="hidden xl:flex xl:w-96 shrink-0 flex-col border-l border-rule bg-sunken/35">
          <CitationInspector
            citations={activeCitations}
            activeSourceNumber={activeSourceNumber}
            onSelectSource={setActiveSourceNumber}
          />
        </aside>

        {/* Mobile/Tablet Right Drawer */}
        {rightDrawerOpen && (
          <div className="fixed inset-0 z-40 xl:hidden flex justify-end">
            <div
              className="fixed inset-0 bg-ink/30"
              onClick={() => setRightDrawerOpen(false)}
              aria-hidden="true"
            />
            <aside className="relative z-50 w-96 max-w-[90vw] bg-paper border-l border-rule h-full flex flex-col">
              <CitationInspector
                citations={activeCitations}
                activeSourceNumber={activeSourceNumber}
                onSelectSource={setActiveSourceNumber}
                onCloseMobile={() => setRightDrawerOpen(false)}
              />
            </aside>
          </div>
        )}
      </div>
    </div>
  );
}
