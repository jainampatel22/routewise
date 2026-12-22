"""Disk cache of real model answers, keyed by model + request. The eval writes it, demo mode reads it."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .providers.base import ChatRequest, Completion


def request_key(model: str, req: ChatRequest) -> str:
    raw = json.dumps({"model": model, **req.cache_fields()}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


class ReplayStore:
    def __init__(self, folder: str | Path):
        self.folder = Path(folder)

    def _path(self, model: str, req: ChatRequest) -> Path:
        return self.folder / f"{request_key(model, req)[:24]}.json"

    def get(self, model: str, req: ChatRequest) -> Completion | None:
        path = self._path(model, req)
        if not path.exists():
            return None
        data = json.loads(path.read_text())
        c = data["completion"]
        return Completion(text=c["text"], model=model, input_tokens=c["input_tokens"],
                          output_tokens=c["output_tokens"], finish_reason=c.get("finish_reason", "stop"),
                          meta={"replayed": True, "latency_ms": c.get("latency_ms")})

    def put(self, model: str, req: ChatRequest, done: Completion, latency_ms: float) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        record = {
            "model": model,
            "request": req.cache_fields(),
            "completion": {"text": done.text, "input_tokens": done.input_tokens,
                           "output_tokens": done.output_tokens, "finish_reason": done.finish_reason,
                           "latency_ms": round(latency_ms, 1)},
        }
        self._path(model, req).write_text(json.dumps(record, ensure_ascii=False, indent=1))
