import { useRef, useState, type DragEvent } from "react";
import {
  FileText,
  Upload,
  Trash2,
  CheckCircle2,
  AlertTriangle,
  Clock,
  RefreshCw,
} from "lucide-react";
import type { DocumentResponse, DocumentStatus } from "../api/types";

interface DocumentLibraryProps {
  documents: DocumentResponse[];
  total: number;
  loading: boolean;
  uploading: boolean;
  uploadError: string | null;
  statusFilter: DocumentStatus | "all";
  selectedDocIds: string[];
  onFilterChange: (next: DocumentStatus | "all") => void;
  onToggleSelect: (docId: string) => void;
  onClearSelection: () => void;
  onUploadFile: (file: File) => Promise<void>;
  onDeleteDocument: (docId: string) => Promise<void>;
  onRefresh: () => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function StatusBadge({ status }: { status: DocumentStatus }) {
  if (status === "ready") {
    return (
      <span className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[11px] font-medium bg-verdigris/10 text-verdigris">
        <CheckCircle2 className="w-3 h-3" aria-hidden="true" />
        ready
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[11px] font-medium bg-crimson/10 text-crimson">
        <AlertTriangle className="w-3 h-3" aria-hidden="true" />
        failed
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[11px] font-medium bg-ochre/12 text-ochre">
      <Clock className="w-3 h-3" aria-hidden="true" />
      {status}
    </span>
  );
}

export function DocumentLibrary({
  documents,
  total,
  loading,
  uploading,
  uploadError,
  statusFilter,
  selectedDocIds,
  onFilterChange,
  onToggleSelect,
  onClearSelection,
  onUploadFile,
  onDeleteDocument,
  onRefresh,
}: DocumentLibraryProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    await onUploadFile(files[0]);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const handleDrop = async (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    await handleFiles(e.dataTransfer.files);
  };

  const handleDelete = async (docId: string) => {
    setDeletingId(docId);
    try {
      await onDeleteDocument(docId);
    } finally {
      setDeletingId(null);
      setConfirmDeleteId(null);
    }
  };

  return (
    <section aria-label="Document Library" className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xs font-mono uppercase tracking-[0.14em] text-ink-muted">
            Library ({total})
          </h2>
        </div>
        <div className="flex items-center gap-1.5">
          {selectedDocIds.length > 0 && (
            <button
              type="button"
              onClick={onClearSelection}
              className="text-xs font-mono text-terracotta hover:underline cursor-pointer px-1.5 py-1"
            >
              Clear ({selectedDocIds.length})
            </button>
          )}
          <button
            type="button"
            onClick={onRefresh}
            aria-label="Refresh documents"
            className="p-1.5 rounded hover:bg-sunken text-ink-muted hover:text-ink cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* Upload Dropzone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`rounded-md border border-dashed p-3.5 text-center transition-colors ${
          dragging
            ? "border-terracotta bg-terracotta/5"
            : "border-rule bg-surface hover:border-ink-muted/50"
        }`}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,.txt,.md"
          aria-label="Upload research document"
          className="hidden"
          onChange={(e) => void handleFiles(e.target.files)}
        />
        <Upload className="w-4 h-4 mx-auto text-terracotta mb-1.5" aria-hidden="true" />
        <p className="text-xs text-ink font-medium">
          {uploading ? "Ingesting & indexing..." : "Drop PDF, MD, or TXT"}
        </p>
        <p className="text-[11px] text-ink-muted mt-0.5 mb-2">Max 10 MB · 50 PDF pages</p>
        <button
          type="button"
          disabled={uploading}
          onClick={() => fileInputRef.current?.click()}
          className="inline-flex items-center justify-center rounded border border-rule bg-paper hover:bg-sunken disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-ink cursor-pointer"
        >
          {uploading ? "Processing..." : "Choose File"}
        </button>
      </div>

      {uploadError && (
        <div
          role="alert"
          className="rounded-md border border-crimson/30 bg-crimson/5 px-3 py-2 text-xs text-crimson"
        >
          {uploadError}
        </div>
      )}

      {/* Status Filter */}
      <div className="flex gap-1 text-[11px] font-mono">
        {(["all", "ready", "failed"] as const).map((tab) => (
          <button
            key={tab}
            type="button"
            onClick={() => onFilterChange(tab)}
            className={`px-2 py-1 rounded cursor-pointer transition-colors ${
              statusFilter === tab
                ? "bg-ink text-paper font-medium"
                : "text-ink-muted hover:bg-sunken"
            }`}
          >
            {tab}
          </button>
        ))}
      </div>

      {/* Document List */}
      {loading && documents.length === 0 ? (
        <div className="space-y-2 py-2">
          <div className="h-14 rounded-md bg-sunken animate-pulse" />
          <div className="h-14 rounded-md bg-sunken animate-pulse" />
        </div>
      ) : documents.length === 0 ? (
        <p className="text-xs text-ink-muted py-4 text-center border border-rule rounded-md bg-surface/60">
          No documents yet. Upload a PDF, Markdown, or text note above to begin.
        </p>
      ) : (
        <ul className="space-y-2">
          {documents.map((doc) => {
            const isSelected = selectedDocIds.includes(doc.id);
            const isReady = doc.status === "ready";
            return (
              <li
                key={doc.id}
                className={`rounded-md border p-2.5 transition-colors bg-surface ${
                  isSelected ? "border-terracotta bg-terracotta/[0.03]" : "border-rule"
                }`}
              >
                <div className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    checked={isSelected}
                    disabled={!isReady}
                    onChange={() => onToggleSelect(doc.id)}
                    aria-label={`Scope queries to ${doc.filename}`}
                    title={
                      isReady
                        ? "Include in scoped Q&A"
                        : "Only ready documents can be queried"
                    }
                    className="mt-1 accent-terracotta cursor-pointer disabled:opacity-30"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <FileText className="w-3.5 h-3.5 text-ink-muted shrink-0" aria-hidden="true" />
                      <span className="text-xs font-semibold text-ink truncate" title={doc.filename}>
                        {doc.filename}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 mt-1.5">
                      <StatusBadge status={doc.status} />
                      <span className="font-mono text-[11px] text-ink-muted">
                        {formatBytes(doc.file_size_bytes)}
                      </span>
                      {isReady && (
                        <span className="font-mono text-[11px] text-ink-muted">
                          {doc.chunk_count} chunks
                        </span>
                      )}
                    </div>
                    {doc.status === "failed" && doc.error_message && (
                      <p className="text-[11px] text-crimson mt-1.5 leading-snug">
                        {doc.error_message}
                      </p>
                    )}
                  </div>

                  {confirmDeleteId === doc.id ? (
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        disabled={deletingId === doc.id}
                        onClick={() => void handleDelete(doc.id)}
                        className="px-2 py-1 rounded bg-crimson text-white text-[11px] font-semibold cursor-pointer"
                      >
                        {deletingId === doc.id ? "..." : "Delete"}
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(null)}
                        className="px-1.5 py-1 rounded text-[11px] text-ink-muted hover:bg-sunken cursor-pointer"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteId(doc.id)}
                      aria-label={`Delete ${doc.filename}`}
                      className="p-1 rounded text-ink-muted hover:text-crimson hover:bg-crimson/5 cursor-pointer shrink-0"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
