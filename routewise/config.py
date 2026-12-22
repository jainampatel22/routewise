"""Customer config: providers, models, tiers, routes, keys and budgets. Validated once at startup."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "customers" / "tijori-pay.yaml"


class ProviderConfig(BaseModel):
    kind: Literal["gemini", "openai", "anthropic", "mock"]
    base_url: str | None = None
    api_key_env: str | None = None
    timeout_s: float = 30.0
    latency_ms: int = 5


class ModelConfig(BaseModel):
    provider: str
    model: str
    input_per_m: float  # USD per 1M input tokens
    output_per_m: float  # USD per 1M output tokens, thinking included
    replays: str | None = None  # mock only: real model whose recorded answers it replays
    max_tokens_floor: int | None = None  # thinking models need room or the answer comes back empty
    reasoning_effort: str | None = None  # "none", "low", "medium", "high"; sent to providers that support it
    model_env: str | None = None  # env var that overrides `model` when set (e.g. OPENROUTER_MODEL)

    @model_validator(mode="after")
    def _model_from_env(self):
        if self.model_env and os.environ.get(self.model_env):
            self.model = os.environ[self.model_env]
        return self

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        return input_tokens * self.input_per_m / 1e6 + output_tokens * self.output_per_m / 1e6


class TierConfig(BaseModel):
    live: list[str]
    demo: list[str]


class Signal(BaseModel):
    type: Literal["keywords", "long_input", "question_count", "devanagari", "shouting", "number_count",
                  "turn_count"]
    weight: float
    words: list[str] = Field(default_factory=list)
    over: int = 0


class RouterConfig(BaseModel):
    threshold: float = 2.0  # score at or above this goes straight to the strong tier
    margin: float = 0.5  # scores within this distance below the threshold count as low confidence
    signals: list[Signal] = Field(default_factory=list)


Guardrail = Literal["not_empty", "no_secret_request", "no_pii_echo", "no_internal_terms", "match_hindi",
                    "max_words", "keeps_references", "totals_add_up"]
Escalation = Literal["low_confidence", "predicted_hard", "schema_failure", "guardrail"]


class RouteConfig(BaseModel):
    description: str = ""
    escalate_on: list[Escalation] = Field(default_factory=lambda: ["low_confidence", "predicted_hard",
                                                                   "schema_failure", "guardrail"])
    json_schema: dict | None = None
    guardrails: list[Guardrail] = Field(default_factory=lambda: ["not_empty"])
    max_words: int | None = None
    router: RouterConfig = Field(default_factory=RouterConfig)
    cache: bool = True


class BreakerConfig(BaseModel):
    failure_threshold: int = 3
    cooldown_s: float = 30.0


class ReliabilityConfig(BaseModel):
    retries: int = 2
    backoff_base_s: float = 0.5
    backoff_max_s: float = 8.0
    breaker: BreakerConfig = Field(default_factory=BreakerConfig)


class BaselineConfig(BaseModel):
    """How the dashboard estimates "what if every request went to the strong tier".
    A request served by the strong tier counts its real cost. A request served only by the cheap
    tier is priced at the strong model with its output tokens times a per-route multiplier, measured
    by `make eval` on the dev set (strong output tokens / cheap output tokens)."""
    model: str
    output_multiplier: dict[str, float] = Field(default_factory=dict)


class KeyConfig(BaseModel):
    id: str
    sha256: str
    daily_budget_usd: float
    soft_limit: float = 0.8  # share of the budget after which escalations stop


class Config(BaseModel):
    customer: str
    timezone: str = "Asia/Kolkata"
    mode: Literal["auto", "live", "demo"] = "auto"
    providers: dict[str, ProviderConfig]
    models: dict[str, ModelConfig]
    tiers: dict[Literal["cheap", "strong"], TierConfig]
    routes: dict[str, RouteConfig]
    reliability: ReliabilityConfig = Field(default_factory=ReliabilityConfig)
    cache_ttl_s: int = 86400
    idempotency_ttl_s: int = 86400
    keys: list[KeyConfig]
    baseline: BaselineConfig
    internal_terms: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_refs(self) -> "Config":
        for mid, m in self.models.items():
            if m.provider not in self.providers:
                raise ValueError(f"model {mid}: unknown provider {m.provider}")
        for tier, t in self.tiers.items():
            for mid in t.live + t.demo:
                if mid not in self.models:
                    raise ValueError(f"tier {tier}: unknown model {mid}")
            if not t.demo:
                raise ValueError(f"tier {tier}: needs at least one demo model so the gateway runs without keys")
        if set(self.tiers) != {"cheap", "strong"}:
            raise ValueError("tiers must be exactly: cheap, strong")
        if self.baseline.model not in self.models:
            raise ValueError(f"baseline: unknown model {self.baseline.model}")
        if "default" not in self.routes:
            raise ValueError("routes must include 'default' for requests that name no route")
        return self

    def has_key(self, model_id: str) -> bool:
        prov = self.providers[self.models[model_id].provider]
        return prov.kind == "mock" or bool(prov.api_key_env and os.environ.get(prov.api_key_env))

    def resolved_mode(self) -> str:
        if self.mode != "auto":
            return self.mode
        forced = os.environ.get("ROUTEWISE_MODE")
        if forced in ("live", "demo"):
            return forced
        live_ok = all(any(self.has_key(m) for m in t.live) for t in self.tiers.values())
        return "live" if live_ok else "demo"

    def chain(self, tier: str) -> list[str]:
        t = self.tiers[tier]
        return t.live if self.resolved_mode() == "live" else t.demo


def load_config(path: str | Path | None = None) -> Config:
    path = Path(path or os.environ.get("ROUTEWISE_CONFIG") or DEFAULT_CONFIG)
    if not path.exists():
        raise SystemExit(f"config not found: {path}")
    with open(path) as fh:
        raw = yaml.safe_load(fh)
    return Config.model_validate(raw)
