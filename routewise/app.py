"""HTTP layer: an OpenAI-compatible /v1/chat/completions plus read-only stats for the dashboard."""
from __future__ import annotations

import json
import time
import uuid

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .config import load_config
from .gateway import Gateway, GatewayError

app = FastAPI(title="routewise", version="1.0")
gateway = Gateway(load_config())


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
    if body.get("stream"):
        stream = await gateway.stream(body, key, route_header=x_routewise_route, tier_header=x_routewise_tier,
                                      idempotency_key=idempotency_key)
        return StreamingResponse(stream.events, media_type="text/event-stream", headers=stream.headers)
    result = await gateway.handle(body, key, route_header=x_routewise_route, tier_header=x_routewise_tier,
                                  idempotency_key=idempotency_key)
    return JSONResponse(result.body, headers=result.headers)


@app.get("/v1/models")
async def list_models():
    now = int(time.time())
    data = [{"id": f"routewise/{name}", "object": "model", "created": now, "owned_by": "routewise"}
            for name in gateway.cfg.routes]
    return {"object": "list", "data": data}


@app.get("/api/health")
async def health():
    return gateway.health()


def new_id() -> str:
    return "chatcmpl-" + uuid.uuid4().hex[:24]
