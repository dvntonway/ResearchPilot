import { useEffect, useRef } from "react";
import { BookMarked, FileText, X } from "lucide-react";
import type { Citation } from "../api/types";

interface CitationInspectorProps {
  citations: Citation[];
  activeSourceNumber: number | null;
  onSelectSource: (sourceNumber: number) => void;
  onCloseMobile?: () => void;
}

export function CitationInspector({
  citations,
  activeSourceNumber,
  onSelectSource,
  onCloseMobile,
}: CitationInspectorProps) {
  const cardRefs = useRef<Record<number, HTMLLIElement | null>>({});

  useEffect(() => {
    if (activeSourceNumber !== null) {
      const el = cardRefs.current[activeSourceNumber];
      if (typeof el?.scrollIntoView === "function") {
        el.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
    }
  }, [activeSourceNumber]);

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between px-5 py-4 border-b border-rule">
        <div className="flex items-center gap-2">
          <BookMarked className="w-4 h-4 text-verdigris" aria-hidden="true" />
          <h2 className="font-serif text-base font-medium text-ink">
            Evidence &amp; Citations
          </h2>
        </div>
        <div className="flex items-center gap-2">
          <span className="font-mono text-xs text-ink-muted">
            {citations.length} {citations.length === 1 ? "source" : "sources"}
          </span>
          {onCloseMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close evidence panel"
              className="xl:hidden p-1.5 rounded hover:bg-sunken text-ink-muted cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4">
        {citations.length === 0 ? (
          <div className="rounded-md border border-dashed border-rule bg-paper/70 p-6 text-center mt-4">
            <p className="font-serif text-base text-ink mb-1">No active citations</p>
            <p className="text-xs text-ink-muted leading-relaxed">
              Ask a question about your ready documents, or click any inline{" "}
              <span className="font-mono text-terracotta">[Source N]</span> marker to inspect the
              exact chunk, page number, and cosine similarity score.
            </p>
          </div>
        ) : (
          <ul className="space-y-3">
            {citations.map((cit) => {
              const isActive = activeSourceNumber === cit.source_number;
              return (
                <li
                  key={cit.chunk_id}
                  ref={(el) => {
                    cardRefs.current[cit.source_number] = el;
                  }}
                  onClick={() => onSelectSource(cit.source_number)}
                  className={`rounded-md border p-3.5 transition-all cursor-pointer ${
                    isActive
                      ? "border-terracotta bg-surface shadow-[0_4px_16px_rgba(184,74,39,0.10)] ring-1 ring-terracotta/25"
                      : "border-rule bg-surface hover:border-ink-muted/50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 mb-2">
                    <span
                      className={`inline-flex items-center rounded px-2 py-0.5 font-mono text-xs font-semibold ${
                        isActive
                          ? "bg-terracotta text-white"
                          : "bg-terracotta/10 text-terracotta"
                      }`}
                    >
                      Source {cit.source_number}
                    </span>
                    <span
                      className="font-mono text-[11px] font-medium text-verdigris bg-verdigris/10 px-2 py-0.5 rounded"
                      title="Cosine similarity score: 1.0 - distance"
                    >
                      score {cit.score.toFixed(2)}
                    </span>
                  </div>

                  <div className="flex items-center gap-1.5 text-xs font-semibold text-ink mb-1.5">
                    <FileText className="w-3.5 h-3.5 text-ink-muted shrink-0" aria-hidden="true" />
                    <span className="truncate" title={cit.filename}>
                      {cit.filename}
                    </span>
                  </div>

                  <div className="flex items-center gap-3 font-mono text-[11px] text-ink-muted mb-2.5">
                    <span>Page: {cit.page_number ?? "N/A"}</span>
                    <span>Chunk #{cit.chunk_index}</span>
                  </div>

                  <blockquote className="rounded bg-sunken/70 border-l-2 border-verdigris/50 px-3 py-2 text-xs text-ink leading-relaxed">
                    {cit.excerpt}
                  </blockquote>

                  <p className="mt-2 font-mono text-[10px] text-ink-muted/80 truncate">
                    chunk_id: {cit.chunk_id}
                  </p>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
