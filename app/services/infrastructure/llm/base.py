"""LLM provider protocol definition."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class LLMProvider(Protocol):
    """Transport-level interface for LLM providers.

    Providers handle API communication only. Prompt construction
    and response parsing are the caller's responsibility.
    """

    @property
    def name(self) -> str:
        """Unique provider identifier (e.g., 'openai', 'gemini')."""
        ...

    @property
    def is_configured(self) -> bool:
        """Whether this provider has valid credentials."""
        ...

    def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        timeout: float | None = None,
    ) -> dict[str, Any] | list[Any] | None:
        """Send messages and return parsed JSON response.

        ``timeout`` (seconds) bounds the total wall-clock time of the call,
        including provider retries. Providers that cannot honor it (e.g. no
        transport retry loop) should apply it to their HTTP request timeout.
        """
        ...

    def chat_text(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        timeout: float | None = None,
    ) -> str | None:
        """Send messages and return raw text response.

        ``timeout`` (seconds) bounds the total wall-clock time of the call,
        including provider retries. Providers that cannot honor it (e.g. no
        transport retry loop) should apply it to their HTTP request timeout.
        """
        ...
