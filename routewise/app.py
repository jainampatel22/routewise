"""HTTP layer: an OpenAI-compatible /v1/chat/completions plus read-only stats for the dashboard."""
from __future__ import annotations

import copy
import json
import time

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from . import stats
from .config import ROOT, load_config
from .gateway import Gateway, GatewayError
from .public import PublicGuard, prepare_db

prepare_db()
app = FastAPI(title="routewise", version="1.0")
gateway = Gateway(load_config())
guard = PublicGuard()
_demo: Gateway | None = None


def demo_gateway() -> Gateway:
    """The same config in demo mode (recorded answers), on the same database. Used as the fallback."""
    global _demo
    if _demo is None:
        cfg = copy.deepcopy(gateway.cfg)
        cfg.mode = "demo"
        _demo = Gateway(cfg, db_path=gateway.store.path)
    return _demo


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")


def _mark(result, mode: str, reason: str | None = None):
    rw = result.body.setdefault("routewise", {})
    rw["mode"] = mode
    if reason:
        rw["fallback_reason"] = reason
    result.headers["x-routewise-mode"] = mode
    return result


def _openai_error(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, headers=headers,
                        content={"error": {"type": code, "code": code, "message": message}})


@app.exception_handler(GatewayError)
async def _gateway_error(_: Request, exc: GatewayError):
    return _openai_error(exc.status, exc.code, str(exc), exc.headers)


def _api_key(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise GatewayError(401, "invalid_api_key", "send Authorization: Bearer <routewise key>")
    return authorization.split(" ", 1)[1].strip()


@app.post("/v1/chat/completions")
async def chat_completions(request: Request, authorization: str | None = Header(None),
                           idempotency_key: str | None = Header(None),
                           x_routewise_route: str | None = Header(None),
                           x_routewise_tier: str | None = Header(None)):
    try:
        body = await request.json()
    except json.JSONDecodeError:
        raise GatewayError(400, "invalid_request", "body must be JSON")
    key = _api_key(authorization)
    gw, reason = gateway, None
    live = gateway.cfg.resolved_mode() == "live"
    if guard.enabled and live:
        gateway.auth(key)  # a bad key is a 401, not a demo answer
        reason = guard.admit(_client_ip(request))
        if reason:
            gw = demo_gateway()
        else:
            body = guard.cap(body)
    kwargs = {"route_header": x_routewise_route, "tier_header": x_routewise_tier, "idempotency_key": idempotency_key}
    if body.get("stream"):
        stream = await gw.stream(body, key, **kwargs)
        mode = "demo fallback" if reason else ("live" if gw.cfg.resolved_mode() == "live" else "demo")
        return StreamingResponse(stream.events, media_type="text/event-stream",
                                 headers={**stream.headers, "x-routewise-mode": mode})
    if reason:
        return _respond(_mark(await gw.handle(body, key, **kwargs), "demo fallback", reason))
    try:
        result = await gw.handle(body, key, **kwargs)
    except GatewayError as err:
        if not (guard.enabled and live and err.status >= 500):
            raise
        return _respond(_mark(await demo_gateway().handle(body, key, **kwargs), "demo fallback",
                              f"live call failed: {err.code}"))
    mode = f"live: {result.body.get('model')}" if live else "demo"
    return _respond(_mark(result, mode))


def _respond(result) -> JSONResponse:
    return JSONResponse(result.body, headers=result.headers)


@app.get("/v1/models")
async def list_models():
    now = int(time.time())
    data = [{"id": f"routewise/{name}", "object": "model", "created": now, "owned_by": "routewise"}
            for name in gateway.cfg.routes]
    return {"object": "list", "data": data}


@app.get("/api/health")
async def health():
    return {**gateway.health(), "public_demo": guard.describe()}


@app.get("/metrics")
async def metrics():
    return Response(gateway.metrics.render(gateway.caller.breaker_states()),
                    media_type="text/plain; version=0.0.4")


@app.get("/api/stats")
async def api_stats(since: float = 0.0):
    with gateway.store.lock:
        data = stats.summary(gateway.store.db, since)
    data["breakers"] = gateway.caller.breaker_states()
    data["mode"] = gateway.cfg.resolved_mode()
    data["customer"] = gateway.cfg.customer
    data["public_demo"] = guard.enabled
    return data


@app.get("/api/traces")
async def api_traces(limit: int = 50, route: str | None = None, only: str | None = None):
    with gateway.store.lock:
        return {"traces": stats.list_traces(gateway.store.db, limit, route, only)}


@app.get("/api/traces/{trace_id}")
async def api_trace(trace_id: str):
    with gateway.store.lock:
        row = stats.get_trace(gateway.store.db, trace_id)
    if not row:
        raise HTTPException(404, "no such trace")
    return row


@app.get("/api/evals")
async def api_evals():
    path = ROOT / "evals" / "results" / "summary.json"
    if not path.exists():
        return {"available": False}
    return {"available": True, **json.loads(path.read_text())}
