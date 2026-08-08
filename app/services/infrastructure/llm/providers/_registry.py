"""LLM provider registry and factory functions.

Supported providers:
- gemini (primary / default)
- openai (optional, supports custom base_url)
- perplexity (optional)
- claude (optional)
- qwen / deepseek / glm / llama (optional OpenAI-compatible endpoints)
- ollama (auto-detected when OLLAMA_BASE_URL is configured)
- template (dev/test only — included only when LLM_ALLOW_TEMPLATE_FALLBACK=true)
"""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING

from app.core.config import get_settings
from app.services.infrastructure.llm.model_aliases import normalize_model_name, parse_provider_list

if TYPE_CHECKING:
    from app.services.infrastructure.llm.base import LLMProvider

logger = logging.getLogger(__name__)

_REGISTRY: dict[str, type] = {}


def register(name: str, cls: type) -> None:
    """Register a provider class by name. Re-registering the same name overwrites it."""
    if name in _REGISTRY and _REGISTRY[name] is not cls:
        logger.warning("LLM provider %r re-registered: %s -> %s", name, _REGISTRY[name].__name__, cls.__name__)
    _REGISTRY[name] = cls


def template_fallback_enabled() -> bool:
    """True only when LLM_ALLOW_TEMPLATE_FALLBACK is explicitly enabled.

    TemplateProvider is a dev/test placeholder that synthesizes JSON. It must
    never be treated as a configured real provider (or routed to on failure)
    unless this flag is explicitly set to true.
    """
    return str(os.environ.get("LLM_ALLOW_TEMPLATE_FALLBACK", "")).lower() in ("1", "true", "yes")


def _build_provider(name: str, settings) -> LLMProvider | None:
    cls = _REGISTRY.get(name)
    if not cls:
        raise ValueError(f"Unknown LLM provider: {name!r}. Available: {list(_REGISTRY.keys())}")

    instance = cls.from_settings(settings)
    if instance is None or not instance.is_configured:
        return None

    return instance


def get_provider(name: str | None = None) -> LLMProvider:
    """Get a provider by name, or the default from LLM_PROVIDER env var."""
    settings = get_settings()
    provider_name = normalize_model_name(name or settings.llm_provider) or settings.llm_provider

    # TemplateProvider is a dev/test placeholder that synthesizes JSON. It must
    # never be used — even via an explicit ``provider_name="template"`` request
    # — unless LLM_ALLOW_TEMPLATE_FALLBACK is explicitly set. Otherwise a caller
    # would get a "configured" provider (is_configured=True) and treat synthetic
    # output as real AI. Raising here lets LLMService.__init__ convert it into
    # the standard LLMConfigError.
    if provider_name == "template" and not template_fallback_enabled():
        raise ValueError(
            "TemplateProvider is disabled. Set LLM_ALLOW_TEMPLATE_FALLBACK=true "
            "to use it for dev/test only."
        )

    instance = _build_provider(provider_name, settings)
    if instance is not None:
        return instance

    if name is None:
        fallback_names = parse_provider_list(settings.llm_fallback_providers)
        if fallback_names:
            fallback_names.extend(n for n in _REGISTRY if n not in fallback_names)
        else:
            fallback_names = list(_REGISTRY)
        # TemplateProvider is never a legitimate automatic fallback — it is a
        # dev/test placeholder that must only be used via explicit, flag-gated
        # paths (see LLMService.__init__ and LLMRouter). If it were returned
        # here, LLMService would treat it as a real provider (is_configured=True)
        # and persist synthetic data without any warning.
        fallback_names = [n for n in fallback_names if n != "template"]

        for fallback_name in fallback_names:
            if fallback_name == provider_name:
                continue
            fallback = _build_provider(fallback_name, settings)
            if fallback is not None:
                logger.warning(
                    "Default LLM provider %r is unavailable; falling back to configured provider %r.",
                    provider_name,
                    fallback_name,
                )
                return fallback

    raise ValueError(f"Provider {provider_name!r} is not configured (missing API key?)")


def get_configured_providers() -> dict[str, LLMProvider]:
    """Return all providers that have valid credentials configured.

    Used by VisibilityRunner to call multiple models.

    TemplateProvider is excluded unless LLM_ALLOW_TEMPLATE_FALLBACK is
    explicitly enabled — it needs no API key, so it would otherwise always
    appear "configured" and get routed to on any real-provider hiccup.
    """
    settings = get_settings()
    result: dict[str, LLMProvider] = {}

    for name, _cls in _REGISTRY.items():
        if name == "template" and not template_fallback_enabled():
            continue
        try:
            instance = _build_provider(name, settings)
            if instance is not None:
                result[name] = instance
        except Exception:
            logger.debug("Provider %r failed to initialize, skipping", name)

    return result
