"""Request gate: Host, Origin, bearer token, CORS (API.md, "Security").

Pure ASGI (not ``BaseHTTPMiddleware``) so streaming responses are never buffered. It is the
outermost layer, so it also turns unexpected exceptions into the API's ``internal`` error.
"""

from __future__ import annotations

import hmac
import logging
from collections.abc import Callable, Collection

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from cadai_core.daemon.activity import CLIENT_HEADER, CLIENT_NAME_HEADER, CLIENT_VERSION_HEADER
from cadai_core.daemon.errors import error_response

log = logging.getLogger("cadai_core.daemon")

HEALTH_PATH = "/v1/health"
CORS_METHODS = "GET, POST, PUT, OPTIONS"
CORS_HEADERS = "Authorization, Content-Type, Last-Event-ID"


class SecurityMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        port: int,
        token: str,
        allowed_origins: Collection[str],
        on_request: Callable[[str | None, bool], None] | None = None,
        on_client_info: Callable[[str | None, bool, str | None, str | None], None] | None = None,
    ) -> None:
        self.app = app
        #: ``(X-Cadai-Client value, token ok)`` for every request that passed the Host/Origin gate.
        self._on_request = on_request
        #: ``(kind, token ok, X-Cadai-Client-Name, X-Cadai-Client-Version)``: the client's own words.
        self._on_client_info = on_client_info
        self._hosts = frozenset({f"127.0.0.1:{port}", f"localhost:{port}"})
        self._token = token.encode("utf-8")
        self._origins = frozenset(allowed_origins)

    def _token_ok(self, headers: Headers) -> bool:
        scheme, _, supplied = headers.get("authorization", "").partition(" ")
        # Always run the comparison, even for a missing header, so timing is uniform.
        match = hmac.compare_digest(supplied.encode("latin-1"), self._token)
        return scheme.lower() == "bearer" and match

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        cors = origin is not None and origin in self._origins

        async def send_cors(message: Message) -> None:
            if cors and message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                out["Access-Control-Allow-Origin"] = origin or ""
                out.append("Vary", "Origin")
            await send(message)

        async def reply(status: int, code: str, text: str) -> None:
            extra = {"WWW-Authenticate": "Bearer"} if status == 401 else None
            await error_response(status, code, text, headers=extra)(scope, receive, send_cors)

        if len(headers.getlist("host")) != 1 or headers.get("host") not in self._hosts:
            return await reply(403, "forbidden", "Host header not allowed")
        if origin is not None and not cors:
            return await reply(403, "forbidden", "Origin not allowed")
        path = scope["path"]
        if scope["method"] == "OPTIONS" and cors and "access-control-request-method" in headers:
            preflight = {
                "Access-Control-Allow-Origin": origin or "",
                "Access-Control-Allow-Methods": CORS_METHODS,
                "Access-Control-Allow-Headers": CORS_HEADERS,
                "Access-Control-Max-Age": "600",
                "Vary": "Origin",
            }
            await send(
                {
                    "type": "http.response.start",
                    "status": 204,
                    "headers": [(k.lower().encode(), v.encode()) for k, v in preflight.items()],
                }
            )
            await send({"type": "http.response.body", "body": b""})
            return
        authenticated = self._token_ok(headers)
        if path != HEALTH_PATH and not authenticated:
            return await reply(401, "unauthorized", "missing or invalid token")
        if self._on_request is not None:
            self._on_request(headers.get(CLIENT_HEADER), authenticated)
        if self._on_client_info is not None:
            self._on_client_info(
                headers.get(CLIENT_HEADER),
                authenticated,
                headers.get(CLIENT_NAME_HEADER),
                headers.get(CLIENT_VERSION_HEADER),
            )

        started = False

        async def tracked(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send_cors(message)

        try:
            await self.app(scope, receive, tracked)
        except Exception:
            log.exception("unhandled error in %s %s", scope["method"], path)
            if not started:
                await error_response(500, "internal", "internal error")(scope, receive, send_cors)
