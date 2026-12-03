"""Issue short-lived signed browser sessions subordinate to Basic authentication."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
import threading
import time
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit
from uuid import UUID

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from workflow_platform.application.identity import require_operator


class SessionManager:
    """Own browser token integrity, expiry and renewal revocation.

    Sessions are transient ingress context. Restarting this manager requires a
    fresh authenticated session; it does not affect persisted workflow authority.
    One shared instance must be used by the endpoint and outer boundary.

    @relation(F005-SW-022, scope=class, role=Implementation)
    """

    cookie_name = "workflow_session"
    lifetime_seconds = 3600
    max_sessions = 4096

    def __init__(
        self, *, signing_key: bytes, accepted_origins: tuple[str, ...],
        secure_cookie: bool,
    ) -> None:
        """Configure a private key and exact browser origins without wildcards."""
        if not isinstance(signing_key, bytes) or len(signing_key) < 32:
            raise ValueError("Session signing key requires at least 32 bytes")
        if not accepted_origins:
            raise ValueError("At least one browser origin is required")
        for origin in accepted_origins:
            try:
                parsed = urlsplit(origin)
                valid = (
                    parsed.scheme in {"http", "https"} and bool(parsed.hostname)
                    and parsed.username is None and parsed.password is None
                    and not parsed.path and not parsed.query and not parsed.fragment
                    and (parsed.port is None or parsed.port > 0)
                    and not any(char.isspace() for char in origin) and "*" not in origin
                )
            except ValueError:
                valid = False
            if not valid:
                raise ValueError("Invalid browser origin configuration")
        self._signing_key = signing_key
        self.accepted_origins = frozenset(accepted_origins)
        self.secure_cookie = secure_cookie
        self._sessions: dict[str, int] = {}
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        """Keep signing material and active tokens out of diagnostics."""
        return "SessionManager([REDACTED])"

    def _mac(self, purpose: bytes, value: str) -> str:
        digest = hmac.new(
            self._signing_key, purpose + b"\0" + value.encode("ascii"), hashlib.sha256,
        ).digest()
        return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")

    def _read(self, cookie: str | None, actor_id: UUID) -> str | None:
        if not cookie or len(cookie) > 512:
            return None
        try:
            nonce, actor, expiry, signature = cookie.split(".")
            value = f"{nonce}.{actor}.{expiry}"
            if (
                not hmac.compare_digest(self._mac(b"session", value), signature)
                or actor != str(actor_id) or int(expiry) <= time.time()
                or self._sessions.get(nonce) != int(expiry)
            ):
                return None
        except (ValueError, TypeError, UnicodeError, binascii.Error):
            return None
        return nonce

    def renew(self, actor_id: UUID, previous_cookie: str | None) -> tuple[str, str]:
        """Rotate browser authority and revoke the previous signed cookie."""
        with self._lock:
            previous = self._read(previous_cookie, actor_id)
            if previous is not None:
                del self._sessions[previous]
            now = time.time()
            self._sessions = {
                nonce: expiry
                for nonce, expiry in self._sessions.items() if expiry > now
            }
            if len(self._sessions) >= self.max_sessions:
                del self._sessions[next(iter(self._sessions))]
            nonce = secrets.token_hex(32)
            expiry = int(now) + self.lifetime_seconds
            self._sessions[nonce] = expiry
            value = f"{nonce}.{actor_id}.{expiry}"
            cookie = f"{value}.{self._mac(b'session', value)}"
            return cookie, self._mac(b"csrf", value)

    def validate(
        self, cookie: str | None, csrf_token: str | None, actor_id: UUID,
    ) -> bool:
        """Fail closed for expired, revoked, tampered or mismatched context."""
        with self._lock:
            if self._read(cookie, actor_id) is None or not csrf_token or cookie is None:
                return False
            value = cookie.rsplit(".", 1)[0]
            try:
                return hmac.compare_digest(self._mac(b"csrf", value), csrf_token)
            except (ValueError, TypeError, UnicodeError):
                return False


def create_session_endpoint(
    manager: SessionManager,
) -> Callable[[Request], Awaitable[Response]]:
    """Create the authenticated browser-context endpoint for the shared ingress.

    @relation(F005-SW-022, scope=function, role=Implementation)
    """
    async def session_endpoint(request: Request) -> Response:
        principal = require_operator(request.scope)
        cookie, csrf_token = manager.renew(
            principal.actor_id, request.cookies.get(manager.cookie_name),
        )
        response = JSONResponse({
            "actor_id": str(principal.actor_id), "csrf_token": csrf_token,
        }, headers={"Cache-Control": "no-store", "Pragma": "no-cache"})
        response.set_cookie(
            manager.cookie_name, cookie, max_age=manager.lifetime_seconds,
            httponly=True, secure=manager.secure_cookie, samesite="strict", path="/",
        )
        return response

    return session_endpoint
