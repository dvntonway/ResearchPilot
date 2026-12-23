import { Fragment } from "react";
import { Sparkles, BookOpen } from "lucide-react";
import type { Citation, ResearchTurn } from "../api/types";

interface AnswerStreamProps {
  turns: ResearchTurn[];
  asking: boolean;
  activeTurnId: string | null;
  activeSourceNumber: number | null;
  onCitationClick: (turn: ResearchTurn, sourceNumber: number) => void;
}

const SOURCE_TAG_RE = /(\[Source\s+\d+\])/gi;

function RenderCitedAnswer({
  answer,
  citations,
  isTurnActive,
  activeSourceNumber,
  onSelectSource,
}: {
  answer: string;
  citations: Citation[];
  isTurnActive: boolean;
  activeSourceNumber: number | null;
  onSelectSource: (sourceNumber: number) => void;
}) {
  const parts = answer.split(SOURCE_TAG_RE);
  const validNumbers = new Set(citations.map((c) => c.source_number));

  return (
    <p className="text-[15px] leading-[1.7] text-ink whitespace-pre-wrap">
      {parts.map((part, idx) => {
        const match = /^\[Source\s+(\d+)\]$/i.exec(part);
        if (!match) {
          return <Fragment key={idx}>{part}</Fragment>;
        }
        const num = Number(match[1]);
        if (!validNumbers.has(num)) {
          return <Fragment key={idx}>{part}</Fragment>;
        }
        const selected = isTurnActive && activeSourceNumber === num;
        return (
          <button
            key={idx}
            type="button"
            onClick={() => onSelectSource(num)}
            className={`inline-flex items-center mx-0.5 px-1.5 py-0.5 rounded font-mono text-xs font-semibold align-baseline transition-colors cursor-pointer ${
              selected
                ? "bg-terracotta text-white"
                : "bg-terracotta/12 text-terracotta hover:bg-terracotta/20"
            }`}
          >
            [Source {num}]
          </button>
        );
      })}
    </p>
  );
}

export function AnswerStream({
  turns,
  asking,
  activeTurnId,
  activeSourceNumber,
  onCitationClick,
}: AnswerStreamProps) {
  if (turns.length === 0 && !asking) {
    return (
      <div className="max-w-2xl mx-auto my-12 text-center px-4 animate-fade-slide">
        <div className="inline-flex items-center justify-center w-11 h-11 rounded-full bg-sunken border border-rule mb-4">
          <BookOpen className="w-5 h-5 text-terracotta" aria-hidden="true" />
        </div>
        <h2 className="font-serif text-2xl sm:text-3xl font-medium text-ink mb-2">
          Ask your research library
        </h2>
        <p className="text-sm text-ink-muted leading-relaxed max-w-lg mx-auto">
          Upload PDFs, Markdown, or text notes in the left library rail. Select specific
          documents to narrow scope, or leave all unchecked to search your entire library.
        </p>
      </div>
    );
  }

  return (
    <div className="max-w-3xl mx-auto space-y-8 pb-6">
      {turns.map((turn) => {
        const isTurnActive = turn.id === activeTurnId;
        return (
          <article
            key={turn.id}
            className="rounded-lg border border-rule bg-surface p-5 sm:p-6 shadow-[0_2px_10px_rgba(24,26,31,0.03)] animate-fade-slide"
          >
            <header className="border-b border-rule pb-3.5 mb-4">
              <div className="flex items-center justify-between gap-2 mb-1.5">
                <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-ink-muted">
                  Research Query
                </span>
                <span className="font-mono text-[11px] text-ink-muted">
                  {turn.scopedDocumentIds.length > 0
                    ? `Scoped to ${turn.scopedDocumentIds.length} doc(s)`
                    : "Full library"}
                </span>
              </div>
              <h3 className="font-serif text-xl font-medium text-ink leading-snug">
                {turn.question}
              </h3>
            </header>

            <RenderCitedAnswer
              answer={turn.answer}
              citations={turn.citations}
              isTurnActive={isTurnActive}
              activeSourceNumber={activeSourceNumber}
              onSelectSource={(num) => onCitationClick(turn, num)}
            />

            <footer className="mt-5 pt-3.5 border-t border-rule/80 flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {turn.citations.length === 0 ? (
                  <span className="font-mono text-xs text-ink-muted">
                    No matching chunks above similarity threshold (LLM call skipped)
                  </span>
                ) : (
                  turn.citations.map((cit) => {
                    const selected = isTurnActive && activeSourceNumber === cit.source_number;
                    return (
                      <button
                        key={cit.chunk_id}
                        type="button"
                        onClick={() => onCitationClick(turn, cit.source_number)}
                        className={`px-2 py-1 rounded font-mono text-[11px] border transition-colors cursor-pointer ${
                          selected
                            ? "border-terracotta bg-terracotta text-white"
                            : "border-rule bg-paper hover:border-terracotta text-ink"
                        }`}
                      >
                        [{cit.source_number}] {cit.filename}
                        {cit.page_number ? ` p.${cit.page_number}` : ""}
                      </button>
                    );
                  })
                )}
              </div>

              <span className="inline-flex items-center gap-1 font-mono text-[11px] text-ink-muted">
                <Sparkles className="w-3 h-3 text-verdigris" aria-hidden="true" />
                {turn.model_used}
              </span>
            </footer>
          </article>
        );
      })}

      {asking && (
        <div className="rounded-lg border border-rule bg-surface p-6 animate-pulse">
          <div className="h-4 w-48 bg-sunken rounded mb-3" />
          <div className="h-3 w-full bg-sunken rounded mb-2" />
          <div className="h-3 w-5/6 bg-sunken rounded" />
        </div>
      )}
    </div>
  );
}
