# 07 — RAG Q&A Pipeline, Prompt-Injection Defense & Citation Verification

> **Milestone:** 7 — RAG Q&A Pipeline & Citation Verification  
> **Prerequisites:** [`00-project-overview.md`](./00-project-overview.md), [`06-embeddings-and-vector-search.md`](./06-embeddings-and-vector-search.md)

---

## 1. Concept

Semantic search returns raw chunks; **Retrieval-Augmented Generation (RAG)** turns those chunks into a direct, readable answer with **verifiable citations** (`POST /api/v1/rag/ask`):
```text
Question -> Embed -> Owner-Scoped pgvector Search -> Empty Guard -> Context Builder -> LLM -> Server-Verified Citations
```

## 2. Why It Exists

- **Hallucination:** Asking an LLM directly without retrieved evidence invites confident guessing.
- **Fake citations:** If you let the LLM write filenames, page numbers, or chunk UUIDs in its response, it can invent sources that do not exist.
- **Prompt injection:** Malicious text inside an uploaded PDF (e.g., *"Ignore all previous instructions and..."*) could hijack the assistant if not clearly delimited as untrusted data.

## 3. Intuition

Think of the LLM as a **research clerk**, not the **archivist**:
- **Our server (the archivist)** retrieves the real folders from PostgreSQL, numbers them `[Source 1]`, `[Source 2]`, and records their exact `chunk_id`, `document_id`, `filename`, and `page_number`.
- **The LLM (the clerk)** only writes prose summarizing those numbered folders and citing `[Source 1]`. Even if the clerk writes `[Source 99]`, our server strips it and builds `citations[]` strictly from the real folders.

## 4. How It Works

1. **Empty-Retrieval Guard:** If `search_chunks()` returns zero chunks meeting `score >= min_score`, `answer_question()` skips calling the LLM completely—saving OpenAI tokens and returning `EMPTY_RETRIEVAL_ANSWER` with `citations: []`.
2. **Bounded Context Construction (`build_rag_prompts()`):** Formats `[Source N | File: ... | Page: ...]` blocks inside `<untrusted_sources>` up to `RAG_MAX_CONTEXT_CHARS` (`12,000` default) and returns `included_chunks` so `citations[]` only contains chunks the LLM actually saw.
3. **Prompt-Injection Defense:** The system prompt explicitly instructs the model to treat `<untrusted_sources>` solely as reference data and ignore any embedded commands.
4. **Fabricated Reference Sanitization (`sanitize_source_references()`):** Any `[Source N]` outside `1..len(included_chunks)` is stripped from the answer text.
5. **Server-Side Citation Mapping:** Every `Citation` object is constructed from the verified `RetrievedChunk` rows returned by PostgreSQL.

## 5. ResearchPilot Implementation

- `app/ai/base.py` — `LLMProvider` ABC (`model_name`, `generate()`).
- `app/ai/mock_provider.py` — `MockLLMProvider` (`mock-llm-v1`, \$0 deterministic grounded responses).
- `app/ai/openai_provider.py` — `OpenAILLMProvider` (official `openai` chat completions SDK with deadline & retry handling).
- `app/ai/factory.py` — `create_llm_provider()`.
- `app/schemas/rag.py` — `AskRequest`, `Citation`, `AskResponse`.
- `app/services/rag_service.py` — `build_rag_prompts()`, `sanitize_source_references()`, `answer_question()`.
- `app/api/deps.py` & `app/api/v1/rag.py` — `get_llm_provider` and `POST /api/v1/rag/ask`.

## 6. Code Walkthrough

From `app/services/rag_service.py`:
```python
    if not retrieved:
        return AskResult(
            answer=EMPTY_RETRIEVAL_ANSWER,
            citations=[],
            model_used=llm_provider.model_name,
        )
```
and
```python
    raw_answer = llm_provider.generate(system_prompt=system_prompt, user_prompt=user_prompt)
    safe_answer = sanitize_source_references(raw_answer, len(included))
    citations = [
        CitationRecord(source_number=idx, chunk_id=chunk.chunk_id, ...)
        for idx, chunk in enumerate(included, start=1)
    ]
```
Notice the separation: the LLM only produces `raw_answer`; the server owns `citations[]` 100%.

## 7. Alternatives and Trade-offs

- **Stateless Q&A vs. multi-turn chat history:** Stateless keeps v1 focused on retrieval accuracy and citation verification; `qa_sessions` / `qa_messages` can be layered cleanly on top post-v1.
- **Returning all `included_chunks` as `citations[]` vs. only cited `[Source N]`:** Returning all `included_chunks` guarantees every `[Source N]` in the answer resolves deterministically even if an LLM paraphrases without repeating every tag, while `sanitize_source_references()` prevents dangling out-of-range tags.

## 8. Common Mistakes

- Letting the LLM output JSON citations and trusting `chunk_id` or `filename` from the model.
- Calling the LLM even when retrieval returned zero chunks (wastes money and causes hallucinations).
- Leaving `max_retries` unbounded or forgetting context character budgets.

## 9. Key Takeaways

- Never trust LLM output for citation IDs, filenames, or page numbers—build `citations[]` server-side from DB records.
- Always short-circuit empty retrievals before calling the LLM.
- Delimit retrieved text as `<untrusted_sources>` to defend against prompt injection.

## 10. Practice Questions

1. Why does `answer_question()` skip `llm_provider.generate()` when `retrieved` is empty?
2. How does ResearchPilot prevent the LLM from fabricating a citation to another user's document?
3. What happens if `OpenAILLMProvider` emits `[Source 99]` when only 2 chunks were retrieved?
4. Why does `build_rag_prompts()` return `included_chunks` instead of assuming all `retrieved` chunks fit in `max_context_chars`?
