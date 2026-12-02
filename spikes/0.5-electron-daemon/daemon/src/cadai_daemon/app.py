import asyncio
import json
import secrets
from collections.abc import AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__, model
from .pipeline import STATION_NAMES, Run

KEEPALIVE_SECONDS = 15


class RunRequest(BaseModel):
    fail_at: int | None = Field(None, ge=1, le=len(STATION_NAMES), description="1-based station that fails on purpose")
    delay: float = Field(0.15, ge=0, le=5, description="seconds each station takes")


def create_app(token: str, port: int, allowed_origins: list[str]) -> FastAPI:
    app = FastAPI(title="cadai daemon (spike)", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    runs: dict[str, Run] = {}
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def require_auth(request: Request) -> None:
        # DNS rebinding guard: the Host header must name the loopback address we listen on.
        if request.headers.get("host") not in allowed_hosts:
            raise HTTPException(403, "bad host")
        # Browsers always send Origin on cross-origin requests; other clients (curl, main process) omit it.
        origin = request.headers.get("origin")
        if origin is not None and origin not in allowed_origins:
            raise HTTPException(403, "origin not allowed")
        scheme, _, supplied = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not secrets.compare_digest(supplied.encode(), token.encode()):
            raise HTTPException(401, "missing or invalid token", headers={"WWW-Authenticate": "Bearer"})

    auth = [Depends(require_auth)]

    def get_run(run_id: str) -> Run:
        run = runs.get(run_id)
        if run is None:
            raise HTTPException(404, "unknown run")
        return run

    @app.on_event("startup")
    async def warm_model() -> None:
        asyncio.create_task(asyncio.to_thread(model.get_glb))

    @app.get("/health", dependencies=auth)
    async def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.post("/runs", status_code=201, dependencies=auth)
    async def create_run(body: RunRequest) -> dict:
        run = Run.create(body.fail_at, body.delay)
        runs[run.id] = run
        run.start()
        return run.snapshot()

    @app.get("/runs/{run_id}", dependencies=auth)
    async def read_run(run_id: str) -> dict:
        return get_run(run_id).snapshot()

    @app.post("/runs/{run_id}/retry", dependencies=auth)
    async def retry_run(run_id: str) -> dict:
        run = get_run(run_id)
        if not run.can_retry():
            raise HTTPException(409, f"run is '{run.status}', only failed runs can be retried")
        run.retry()
        return run.snapshot()

    @app.get("/runs/{run_id}/events", dependencies=auth)
    async def run_events(run_id: str, request: Request) -> StreamingResponse:
        run = get_run(run_id)
        try:
            next_seq = int(request.headers.get("last-event-id", "-1")) + 1
        except ValueError:
            next_seq = 0

        async def stream() -> AsyncIterator[str]:
            idx = next_seq
            while True:
                while idx < len(run.events):
                    event = run.events[idx]
                    yield f"id: {event['seq']}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"
                    idx += 1
                if run.status == "completed":
                    return
                try:
                    async with run.cond:
                        await asyncio.wait_for(run.cond.wait_for(lambda: idx < len(run.events)), KEEPALIVE_SECONDS)
                except TimeoutError:
                    yield ": keepalive\n\n"

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/runs/{run_id}/model.glb", dependencies=auth)
    async def run_model(run_id: str) -> Response:
        run = get_run(run_id)
        if not run.model_ready():
            raise HTTPException(409, "model is not produced yet (station 'Üretim' has not passed)")
        glb = await asyncio.to_thread(model.get_glb)
        return Response(glb, media_type="model/gltf-binary", headers={"Cache-Control": "no-store"})

    # Outermost, so error responses (401/403) also carry CORS headers and the renderer can read them.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
        max_age=600,
    )
    return app
