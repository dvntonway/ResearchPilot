# 09 — Frontend Workbench, Citation Provenance & Responsive Design

> **Milestones:** 9–11 — Frontend Scaffold, Auth, Document Library, RAG Q&A & Citation Inspector  
> **Prerequisites:** [`00-project-overview.md`](./00-project-overview.md), [`03-auth-and-rate-limiting.md`](./03-auth-and-rate-limiting.md), [`07-rag-pipeline-and-citations.md`](./07-rag-pipeline-and-citations.md)

---

## 1. Concept

ResearchPilot's frontend is a **React + TypeScript + Vite + Tailwind CSS v4** single-page workbench designed around an **Archival Monograph & Reading Room** aesthetic:
- **Left Rail:** User-scoped Research Sessions + Document Library (upload, status, scoping, delete).
- **Center Column:** Monograph Q&A stream with clickable `[Source N]` pills and a bounded question composer.
- **Right Rail (Slide-over on mobile/tablet):** **Evidence & Citations** inspector displaying each server-verified chunk (`filename`, `page_number`, `chunk_index`, `score`, `excerpt`, `chunk_id`).

## 2. Why It Exists

A generic centered chat UI hides document scope and forces users to guess where claims came from. Putting the **Document Library**, **Q&A Stream**, and **Evidence Inspector** side by side keeps provenance visible at all times without inventing duplicate backend endpoints.

## 3. How It Integrates with the Backend

- **Authentication (`src/context/AuthContext.tsx`):** Stores the FastAPI JWT in `localStorage` (`researchpilot_access_token`), hydrates `GET /api/v1/auth/me` on boot, and registers a global `401` handler in `src/api/client.ts` so expired/invalid tokens automatically sign out with a clear notice.
- **User-Scoped Research Sessions (`src/hooks/useResearchSessions.ts`):** Since `/api/v1/rag/ask` is stateless in v1, sessions are persisted per user under `researchpilot_sessions:<user_id>` in `localStorage`, preventing cross-user leakage if someone switches accounts in the same browser.
- **Client + Server Validation (`src/components/DocumentLibrary.tsx`):** Pre-validates `.pdf`/`.txt`/`.md`, non-empty, and `<= 10 MB` before sending `FormData`, while cleanly surfacing backend `409 DUPLICATE_DOCUMENT`, `413`, `415`, `422`, and `429` error envelopes.

## 4. Key Takeaways

- Keep secrets (`SUPABASE_SERVICE_ROLE_KEY`, `OPENAI_API_KEY`, `JWT_SECRET_KEY`) strictly on the backend—never in `VITE_*` variables.
- Match frontend state to actual backend contracts rather than inventing unimplemented endpoints.
- Test both mocked component flows (`vitest`) and real full-stack browser journeys across desktop and mobile viewports.
