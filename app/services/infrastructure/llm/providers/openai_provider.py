"""OpenAI LLM provider — supports custom base URLs for OpenAI-compatible endpoints."""

from __future__ import annotations

import json
import logging
import time
from typing import TYPE_CHECKING, Any

import httpx

from app.services.infrastructure.llm._json_helpers import parse_json_payload
from app.services.infrastructure.llm.providers._registry import register
from app.services.infrastructure.llm.providers._retry import remaining_timeout, retry_http

if TYPE_CHECKING:
    from app.core.config import Settings

logger = logging.getLogger(__name__)


class OpenAIProvider:
    """OpenAI provider using the official SDK.

    Supports custom base_url for OpenAI-compatible endpoints
    (e.g., Azure OpenAI, Ollama, LM Studio, Together AI).
    """

    def __init__(self, client: Any, model: str) -> None:
        self._client = client
        self._model = model

    @classmethod
    def from_settings(cls, settings: Settings) -> OpenAIProvider | None:
        if not settings.openai_api_key:
            return None
        from openai import OpenAI

        client = OpenAI(
            api_key=settings.openai_api_key.get_secret_value(),
            base_url=settings.openai_base_url,
            timeout=httpx.Timeout(30.0, connect=10.0),
            max_retries=3,
        )
        return cls(client, settings.openai_model)

    @property
    def name(self) -> str:
        return "openai"

    @property
    def is_configured(self) -> bool:
        return self._client is not None

    def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        timeout: float | None = None,
    ) -> dict[str, Any] | list[Any] | None:
        try:
            # When a timeout is requested, disable the SDK's internal retries so
            # retry_http — with its wall-clock deadline — is the only thing
            # retrying; otherwise the SDK could retry for far longer than the
            # caller's budget after the request timed out. max_retries is a
            # CLIENT option (via with_options), NOT a per-request create() arg.
            # Each retry_http attempt gets only the *remaining* budget (never
            # the full timeout) so the aggregate stays inside the deadline.
            client = self._client.with_options(max_retries=0) if timeout is not None else self._client
            deadline = time.monotonic() + timeout if timeout is not None else None

            def _call() -> Any:
                if deadline is None:
                    return client.chat.completions.create(
                        model=self._model,
                        messages=messages,
                        temperature=temperature,
                        max_tokens=1500,
                    )
                attempt_timeout = remaining_timeout(deadline, default=30)
                if attempt_timeout <= 0:
                    raise httpx.TimeoutException("OpenAI retry budget exhausted")
                return client.chat.completions.create(
                    model=self._model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=1500,
                    timeout=attempt_timeout,
                )

            resp = retry_http(_call, provider_name="OpenAI", timeout=timeout)
            text = resp.choices[0].message.content if resp.choices else None
            return parse_json_payload(text) if text else None
        except (httpx.HTTPError, json.JSONDecodeError, ValueError, KeyError) as exc:
            logger.error("OpenAI chat_json failed: %s: %s", type(exc).__name__, exc)
            return None

    def chat_text(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        timeout: float | None = None,
    ) -> str | None:
        try:
            client = self._client.with_options(max_retries=0) if timeout is not None else self._client
            deadline = time.monotonic() + timeout if timeout is not None else None

            def _call() -> Any:
                if deadline is None:
                    return client.chat.completions.create(
                        model=self._model,
                        messages=messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                attempt_timeout = remaining_timeout(deadline, default=30)
                if attempt_timeout <= 0:
                    raise httpx.TimeoutException("OpenAI retry budget exhausted")
                return client.chat.completions.create(
                    model=self._model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=attempt_timeout,
                )

            resp = retry_http(_call, provider_name="OpenAI", timeout=timeout)
            return resp.choices[0].message.content if resp.choices else None
        except (httpx.HTTPError, json.JSONDecodeError, ValueError, KeyError) as exc:
            logger.error("OpenAI chat_text failed: %s: %s", type(exc).__name__, exc)
            return None


register("openai", OpenAIProvider)
