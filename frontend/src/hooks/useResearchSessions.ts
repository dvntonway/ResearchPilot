import { useCallback, useEffect, useState } from "react";
import type { ResearchSession, ResearchTurn } from "../api/types";

function storageKey(userId: string): string {
  return `researchpilot_sessions:${userId}`;
}

function createEmptySession(title = "New Research Session"): ResearchSession {
  const now = new Date().toISOString();
  return {
    id: crypto.randomUUID(),
    title,
    createdAt: now,
    updatedAt: now,
    turns: [],
  };
}

export function useResearchSessions(userId: string | undefined) {
  const [sessions, setSessions] = useState<ResearchSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string>("");

  useEffect(() => {
    if (!userId) {
      setSessions([]);
      setActiveSessionId("");
      return;
    }
    try {
      const raw = localStorage.getItem(storageKey(userId));
      const parsed = raw ? (JSON.parse(raw) as ResearchSession[]) : [];
      if (Array.isArray(parsed) && parsed.length > 0) {
        setSessions(parsed);
        setActiveSessionId(parsed[0].id);
        return;
      }
    } catch {
      // Corrupted localStorage falls back cleanly to a fresh session.
    }
    const initial = createEmptySession();
    setSessions([initial]);
    setActiveSessionId(initial.id);
  }, [userId]);

  const persist = useCallback(
    (next: ResearchSession[]) => {
      setSessions(next);
      if (userId) {
        localStorage.setItem(storageKey(userId), JSON.stringify(next));
      }
    },
    [userId],
  );

  const activeSession =
    sessions.find((s) => s.id === activeSessionId) ?? sessions[0] ?? null;

  const createSession = useCallback(() => {
    const fresh = createEmptySession();
    persist([fresh, ...sessions]);
    setActiveSessionId(fresh.id);
    return fresh;
  }, [persist, sessions]);

  const deleteSession = useCallback(
    (sessionId: string) => {
      const remaining = sessions.filter((s) => s.id !== sessionId);
      if (remaining.length === 0) {
        const fresh = createEmptySession();
        persist([fresh]);
        setActiveSessionId(fresh.id);
        return;
      }
      persist(remaining);
      if (activeSessionId === sessionId) {
        setActiveSessionId(remaining[0].id);
      }
    },
    [activeSessionId, persist, sessions],
  );

  const appendTurn = useCallback(
    (turn: ResearchTurn) => {
      if (!activeSession) return;
      const updated = sessions.map((s) => {
        if (s.id !== activeSession.id) return s;
        const isFirst = s.turns.length === 0;
        const autoTitle = isFirst
          ? turn.question.slice(0, 48) + (turn.question.length > 48 ? "..." : "")
          : s.title;
        return {
          ...s,
          title: autoTitle,
          updatedAt: turn.createdAt,
          turns: [...s.turns, turn],
        };
      });
      persist(updated);
    },
    [activeSession, persist, sessions],
  );

  return {
    sessions,
    activeSession,
    activeSessionId: activeSession?.id ?? "",
    setActiveSessionId,
    createSession,
    deleteSession,
    appendTurn,
  };
}
