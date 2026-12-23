"""Official OpenAI Python SDK adapter for batched text embeddings."""

import time

from fastapi import status
from openai import APIConnectionError, APIError, APITimeoutError, OpenAI

from app.ai.base import EmbeddingProvider, LLMProvider
from app.core.exceptions import AppError

_RETRY_BASE_BACKOFF_SECONDS = 0.25


def _raise_upload_timeout() -> None:
    raise AppError(
        code="UPLOAD_TIMEOUT",
        message="Upload processing deadline exceeded before embedding completed.",
        status_code=status.HTTP_504_GATEWAY_TIMEOUT,
    )


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """Generates embeddings via the official ``openai`` SDK with batching & deadline control.

    Uses a single monotonic deadline across **all** batches and explicit retries
    (disabling hidden SDK retries on the default client) so a multi-batch upload
    cannot silently run past ``UPLOAD_REQUEST_TIMEOUT_SECONDS``.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "text-embedding-3-small",
        dimensions: int = 1536,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        batch_size: int = 64,
        client: OpenAI | None = None,
    ) -> None:
        if not api_key or api_key.startswith("<"):
            raise AppError(
                code="AI_PROVIDER_ERROR",
                message="OPENAI_API_KEY is not configured.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        self._model = model
        self._dimensions = dimensions
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._batch_size = batch_size
        # Disable SDK-internal retries so every attempt is governed by our overall deadline.
        self._client = client or OpenAI(
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=0,
        )

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _compute_call_timeout(self, deadline: float | None) -> float:
        if deadline is None:
            return self._timeout_seconds
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _raise_upload_timeout()
        return min(self._timeout_seconds, remaining)

    def _sleep_before_retry(self, attempt: int, deadline: float | None) -> None:
        backoff = _RETRY_BASE_BACKOFF_SECONDS * (2**attempt)
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _raise_upload_timeout()
            backoff = min(backoff, remaining)
        if backoff > 0:
            time.sleep(backoff)

    def embed_texts(
        self,
        texts: list[str],
        *,
        timeout_seconds: float | None = None,
    ) -> list[list[float]]:
        if not texts:
            return []

        deadline = (time.monotonic() + timeout_seconds) if timeout_seconds is not None else None
        if deadline is not None and timeout_seconds is not None and timeout_seconds <= 0:
            _raise_upload_timeout()

        all_vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            response = None

            for attempt in range(self._max_retries + 1):
                call_timeout = self._compute_call_timeout(deadline)
                try:
                    response = self._client.embeddings.create(
                        model=self._model,
                        input=batch,
                        dimensions=self._dimensions,
                        timeout=call_timeout,
                    )
                    break
                except APITimeoutError as exc:
                    if deadline is not None and (deadline - time.monotonic()) <= 0:
                        raise AppError(
                            code="UPLOAD_TIMEOUT",
                            message=(
                                "Upload processing deadline exceeded before embedding completed."
                            ),
                            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                        ) from exc
                    if attempt < self._max_retries:
                        self._sleep_before_retry(attempt, deadline)
                        continue
                    raise AppError(
                        code="AI_PROVIDER_TIMEOUT",
                        message="Embedding request timed out.",
                        status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    ) from exc
                except (APIConnectionError, APIError) as exc:
                    if deadline is not None and (deadline - time.monotonic()) <= 0:
                        raise AppError(
                            code="UPLOAD_TIMEOUT",
                            message=(
                                "Upload processing deadline exceeded before embedding completed."
                            ),
                            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                        ) from exc
                    if attempt < self._max_retries:
                        self._sleep_before_retry(attempt, deadline)
                        continue
                    raise AppError(
                        code="AI_PROVIDER_ERROR",
                        message="Upstream embedding provider returned an error.",
                        status_code=status.HTTP_502_BAD_GATEWAY,
                    ) from exc

            if response is None:
                raise AppError(
                    code="AI_PROVIDER_ERROR",
                    message="Embedding provider returned no response.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                )

            ordered = sorted(response.data, key=lambda item: item.index)
            all_vectors.extend(list(item.embedding) for item in ordered)

        return all_vectors


class OpenAILLMProvider(LLMProvider):
    """Generates grounded answers via the official ``openai`` chat completions SDK."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gpt-4o-mini",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        client: OpenAI | None = None,
    ) -> None:
        if not api_key or api_key.startswith("<"):
            raise AppError(
                code="AI_PROVIDER_ERROR",
                message="OPENAI_API_KEY is not configured.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._client = client or OpenAI(
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=0,
        )

    @property
    def model_name(self) -> str:
        return self._model

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float | None = None,
    ) -> str:
        deadline = (time.monotonic() + timeout_seconds) if timeout_seconds is not None else None
        if deadline is not None and timeout_seconds is not None and timeout_seconds <= 0:
            raise AppError(
                code="AI_PROVIDER_TIMEOUT",
                message="LLM request timed out.",
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            )

        for attempt in range(self._max_retries + 1):
            call_timeout = self._timeout_seconds
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AppError(
                        code="AI_PROVIDER_TIMEOUT",
                        message="LLM request timed out.",
                        status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    )
                call_timeout = min(self._timeout_seconds, remaining)

            try:
                response = self._client.chat.completions.create(
                    model=self._model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=0.1,
                    timeout=call_timeout,
                )
                content = response.choices[0].message.content if response.choices else None
                if not content or not content.strip():
                    raise AppError(
                        code="AI_PROVIDER_ERROR",
                        message="LLM provider returned an empty response.",
                        status_code=status.HTTP_502_BAD_GATEWAY,
                    )
                return content.strip()
            except AppError:
                raise
            except APITimeoutError as exc:
                if attempt < self._max_retries and (
                    deadline is None or (deadline - time.monotonic()) > 0
                ):
                    backoff = _RETRY_BASE_BACKOFF_SECONDS * (2**attempt)
                    if deadline is not None:
                        backoff = min(backoff, max(0.0, deadline - time.monotonic()))
                    if backoff > 0:
                        time.sleep(backoff)
                    continue
                raise AppError(
                    code="AI_PROVIDER_TIMEOUT",
                    message="LLM request timed out.",
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                ) from exc
            except (APIConnectionError, APIError) as exc:
                if attempt < self._max_retries and (
                    deadline is None or (deadline - time.monotonic()) > 0
                ):
                    backoff = _RETRY_BASE_BACKOFF_SECONDS * (2**attempt)
                    if deadline is not None:
                        backoff = min(backoff, max(0.0, deadline - time.monotonic()))
                    if backoff > 0:
                        time.sleep(backoff)
                    continue
                raise AppError(
                    code="AI_PROVIDER_ERROR",
                    message="Upstream LLM provider returned an error.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                ) from exc

        raise AppError(
            code="AI_PROVIDER_ERROR",
            message="LLM provider returned no response.",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )
