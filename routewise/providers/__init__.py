"""Builds provider adapters from the customer config."""
from __future__ import annotations

from ..config import ROOT, Config
from ..replay import ReplayStore
from .anthropic import AnthropicProvider
from .base import ChatRequest, Completion, Provider, ProviderError, StreamChunk
from .mock import MockProvider
from .openai_compat import GeminiProvider, OpenAIProvider, openrouter_headers

REPLAY_DIR = ROOT / "evals" / "cache"

__all__ = ["ChatRequest", "Completion", "Provider", "ProviderError", "StreamChunk", "build_providers"]


def build_providers(cfg: Config) -> dict[str, Provider]:
    replay = ReplayStore(REPLAY_DIR)
    out: dict[str, Provider] = {}
    for name, p in cfg.providers.items():
        if p.kind == "gemini":
            out[name] = GeminiProvider(name, api_key_env=p.api_key_env or "GEMINI_API_KEY", timeout_s=p.timeout_s,
                                       base_url=p.base_url)
        elif p.kind == "openai":
            base = p.base_url or "https://api.openai.com/v1"
            out[name] = OpenAIProvider(name, base, p.api_key_env or "OPENAI_API_KEY", p.timeout_s,
                                       extra_headers=openrouter_headers() if "openrouter.ai" in base else None)
        elif p.kind == "anthropic":
            out[name] = AnthropicProvider(name, p.base_url or "https://api.anthropic.com",
                                          p.api_key_env or "ANTHROPIC_API_KEY", p.timeout_s)
        else:
            replays = {m.model: m.replays for m in cfg.models.values() if m.provider == name and m.replays}
            out[name] = MockProvider(name, latency_ms=p.latency_ms, replay=replay, replay_models=replays,
                                     timeout_s=p.timeout_s)
    return out
