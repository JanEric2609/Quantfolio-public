"""Base LLM backend protocol and data models."""

from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel


class LlmUnavailableError(RuntimeError):
    """The LLM backend could not be reached (connection refused, DNS, timeout).

    A ``RuntimeError`` so existing ``except RuntimeError`` fallbacks still
    catch it; the API answers it with 503 instead of 500.
    """


class Completion(BaseModel):
    """Response from an LLM backend."""
    content: str
    model: str
    tokens_in: int
    tokens_out: int
    backend: Literal["local_llama", "anthropic", "openai"]


@runtime_checkable
class LLMBackend(Protocol):
    """Protocol for LLM backends (local llama.cpp, Anthropic, OpenAI)."""

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        structured_output: type[BaseModel] | None = None,
        timeout_s: float = 60.0,
        max_tokens: int | None = None,
        sampling: dict[str, Any] | None = None,
    ) -> Completion:
        """Complete a chat request.

        Args:
            messages: List of {"role": "user"/"assistant", "content": "..."} dicts
            structured_output: Optional Pydantic model for JSON schema validation
            timeout_s: Request timeout in seconds
            max_tokens: Completion budget for this call (local backend; the cloud backends keep their own)
            sampling: Per-call sampling override (local backend only; the cloud backends ignore it)

        Returns:
            Completion with content, model, token counts, and backend name
        """
        ...

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts into vectors.

        Args:
            texts: List of text strings

        Returns:
            List of embedding vectors (one per input text)
        """
        ...
