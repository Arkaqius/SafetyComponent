"""Enforce Basic authentication before any mounted HTTP application access."""

from __future__ import annotations

import base64
import binascii
import hmac
import json
from uuid import uuid4

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from workflow_platform.api.session import SessionManager
from workflow_platform.application.identity import OPERATOR_SCOPE_KEY, OperatorPrincipal
from workflow_platform.settings import Settings


def _error(status: int, code: str) -> JSONResponse:
    return JSONResponse(
        {
            "code": code, "message_key": f"errors.{code.lower()}",
            "details": {}, "request_id": str(uuid4()),
        },
        status_code=status,
        headers={
            "Cache-Control": "no-store",
            **({"WWW-Authenticate": 'Basic realm="workflow-platform", charset="UTF-8"'}
               if status == 401 else {}),
        },
    )


def _valid_basic(request: Request, settings: Settings) -> bool:
    values = request.headers.getlist("authorization")
    if len(values) != 1:
        return False
    try:
        scheme, encoded = values[0].split(" ", 1)
        if scheme.lower() != "basic":
            return False
        decoded = base64.b64decode(encoded, validate=True).decode("utf-8")
        username, password = decoded.split(":", 1)
    except (ValueError, UnicodeError, binascii.Error):
        return False
    # Evaluate both comparisons and use bytes so non-ASCII credentials fail safely.
    user_ok = hmac.compare_digest(
        username.encode("utf-8"), settings.operator_username.encode("utf-8"),
    )
    password_ok = hmac.compare_digest(
        password.encode("utf-8"),
        settings.operator_password.get_secret_value().encode("utf-8"),
    )
    return user_ok & password_ok


def _invalid_constant(value: str) -> None:
    raise ValueError("Invalid JSON constant")


class _AuthenticationBoundary:
    def __init__(
        self, app: ASGIApp, settings: Settings, session_manager: SessionManager,
    ) -> None:
        self._app = app
        self._settings = settings
        self._sessions = session_manager

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Authenticate before reads and validate browser context before effects.

        @relation(F005-SW-022, scope=function, role=Implementation)
        """
        if scope["type"] == "websocket":
            # HTTP is the only published protocol; never bypass auth via upgrade.
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request = Request(scope, receive)
        if not _valid_basic(request, self._settings):
            await _error(401, "AUTHENTICATION_REQUIRED")(scope, receive, send)
            return
        origins = request.headers.getlist("origin")
        origin = origins[0] if len(origins) == 1 else None
        if origins and (
            len(origins) != 1 or origin not in self._sessions.accepted_origins
        ):
            await _error(403, "ORIGIN_DENIED")(scope, receive, send)
            return
        principal = OperatorPrincipal(self._settings.operator_actor_id, "operator")
        next_receive = receive
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            # Browser API requests always need Origin. A bare explicit Basic MCP
            # tool client is exempt only from browser context, never from Basic.
            is_mcp = request.url.path == "/mcp" or request.url.path.startswith("/mcp/")
            browser_context = (
                bool(origins) or not is_mcp or "cookie" in request.headers
                or "x-csrf-token" in request.headers
                or "sec-fetch-site" in request.headers
            )
            if browser_context and (
                origin is None or not self._sessions.validate(
                    request.cookies.get(self._sessions.cookie_name),
                    request.headers.get("x-csrf-token"), principal.actor_id,
                )
            ):
                await _error(403, "CSRF_DENIED")(scope, receive, send)
                return
            content_types = request.headers.getlist("content-type")
            if (
                len(content_types) != 1
                or content_types[0].split(";", 1)[0].strip().lower()
                != "application/json"
            ):
                await _error(422, "INVALID_INPUT")(scope, receive, send)
                return
            try:
                body = await request.body()
                json.loads(body, parse_constant=_invalid_constant)
            except (ValueError, UnicodeError, RecursionError):
                await _error(422, "INVALID_INPUT")(scope, receive, send)
                return
            delivered = False

            async def replay_body() -> Message:
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await receive()

            next_receive = replay_body
        trusted_scope = dict(scope)
        trusted_scope[OPERATOR_SCOPE_KEY] = principal
        await self._app(trusted_scope, next_receive, send)


def wrap_app(
    app: ASGIApp, settings: Settings, session_manager: SessionManager,
) -> ASGIApp:
    """Wrap every mount with one shared credential and browser mutation boundary."""
    return _AuthenticationBoundary(app, settings, session_manager)
