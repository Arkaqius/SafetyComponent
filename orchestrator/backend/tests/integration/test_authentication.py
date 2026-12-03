"""Mounted auth contracts; real routes and review semantics remain T053 coverage."""

from __future__ import annotations

import base64
import importlib
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.testclient import TestClient

ORIGIN = "https://operator.test"
ACTOR = UUID("00000000-0000-4000-8000-000000000100")
OTHER_ACTOR = "00000000-0000-4000-8000-000000000200"
PROTECTED = (
    "/", "/static/app.js", "/api/v1/runs", "/mcp/",
    "/api/v1/artifacts/item", "/api/v1/artifacts/item/content",
    "/api/v1/reviews/item",
)
MUTATIONS = ("/api/v1/runs", "/api/v1/reviews/item/decisions", "/mcp/decisions")


def _basic(username: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


BASIC = _basic("fixture-operator", "fixture-operator-only")
BAD_AUTH = (
    None, "Basic", "Basic !!!", "Basic bm9jb2xvbg==", "Basic //46/w==",
    "Bearer runtime-task-only",
    _basic("wrong", "fixture-operator-only"), _basic("fixture-operator", "wrong"),
    _basic("runtime-task", "runtime-task-only"),
)


@dataclass
class Harness:
    """Keep observations outside the product and never emulate its auth rules."""

    client: TestClient
    calls: list[tuple[str, str]]
    decisions: list[str]
    identity: Any


@pytest.fixture
def harness_factory(tmp_path: Path) -> Iterator[Callable[..., Harness]]:
    """Import absent product seams at test execution, preserving normal collection."""
    with ExitStack() as stack:

        def create(*, secure: bool = True) -> Harness:
            authentication = importlib.import_module(
                "workflow_platform.api.authentication"
            )
            sessions = importlib.import_module("workflow_platform.api.session")
            identity = importlib.import_module("workflow_platform.application.identity")
            settings_module = importlib.import_module("workflow_platform.settings")
            settings_type = settings_module.Settings
            settings = settings_type.from_env({
                "ORCHESTRATOR_DATABASE_URL": (
                    "postgresql+psycopg://app:synthetic@postgres/app"
                ),
                "ORCHESTRATOR_PREFECT_DATABASE_URL": (
                    "postgresql+asyncpg://prefect:synthetic@postgres/prefect"
                ),
                "ORCHESTRATOR_PREFECT_API_URL": "http://prefect:4200/api",
                "ORCHESTRATOR_S3_ENDPOINT_URL": "http://s3:8333",
                "ORCHESTRATOR_S3_BUCKET": "fixture-artifacts",
                "ORCHESTRATOR_S3_ACCESS_KEY_ID": "synthetic-access",
                "ORCHESTRATOR_S3_SECRET_ACCESS_KEY": "synthetic-secret",
                "ORCHESTRATOR_RUNTIME_ARGV": '["fixture-agent"]',
                "ORCHESTRATOR_WORKSPACE_ROOT": str(tmp_path / "workspaces"),
                "ORCHESTRATOR_BEADS_WORKSPACE_ROOT": str(tmp_path / "beads"),
                "ORCHESTRATOR_SKILL_ROOT": str(tmp_path / "skills"),
                "ORCHESTRATOR_OPERATOR_USERNAME": "fixture-operator",
                "ORCHESTRATOR_OPERATOR_PASSWORD": "fixture-operator-only",
                "ORCHESTRATOR_OPERATOR_ACTOR_ID": str(ACTOR),
            })
            manager = sessions.SessionManager(
                signing_key=b"synthetic-session-signing-key-only-32bytes",
                accepted_origins=(ORIGIN,), secure_cookie=secure,
            )
            calls: list[tuple[str, str]] = []
            decisions: list[str] = []

            async def sentinel(request: Request) -> Response:
                # Only product dependencies establish identity and reject actor fields.
                principal = identity.require_operator(request.scope)
                actor = principal.actor_id
                if request.method == "POST" and request.url.path.endswith("decisions"):
                    try:
                        actor = identity.authorize_decision(
                            principal, await request.json()
                        )
                    except PermissionError:
                        return JSONResponse({"denied": True}, status_code=403)
                    except ValueError:
                        return JSONResponse({"denied": True}, status_code=422)
                    decisions.append(str(actor))
                calls.append((request.method, request.url.path))
                return JSONResponse({
                    "protected": "sentinel-only", "actor_id": str(actor),
                })

            def mounted() -> Starlette:
                return Starlette(routes=[
                    Route("/", sentinel, methods=["GET", "POST", "OPTIONS"]),
                    Route("/{path:path}", sentinel, methods=["GET", "POST", "OPTIONS"]),
                ])

            app = Starlette(routes=[
                Route("/api/v1/session", sessions.create_session_endpoint(manager)),
                Mount("/static", app=mounted()),
                Mount("/api/v1", app=mounted()),
                Mount("/mcp", app=mounted()),
                Mount("/", app=mounted()),
            ])
            client = stack.enter_context(TestClient(
                authentication.wrap_app(app, settings, manager),
                base_url=ORIGIN if secure else "http://operator.test",
                follow_redirects=True,
            ))
            return Harness(client, calls, decisions, identity)

        yield create


def _session(harness: Harness) -> tuple[str, str, str]:
    response = harness.client.get("/api/v1/session", headers={"Authorization": BASIC})
    assert response.status_code == 200
    assert response.json()["actor_id"] == str(ACTOR)
    token = response.json()["csrf_token"]
    assert isinstance(token, str) and token
    assert len(response.cookies) == 1
    name = next(iter(response.cookies))
    cookie = response.cookies[name]
    assert cookie
    return token, name, cookie


def _browser_headers(token: str) -> dict[str, str]:
    return {"Authorization": BASIC, "Origin": ORIGIN, "X-CSRF-Token": token}


@pytest.mark.parametrize("path", (*PROTECTED, "/api/v1/session"))
@pytest.mark.parametrize("authorization", BAD_AUTH)
def test_F005_SW_022_basic_denies_mount(
    harness_factory: Callable[..., Harness], path: str, authorization: str | None,
) -> None:
    """F005-SW-022: invalid ingress never reaches a mounted app or exposes bytes.

    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    headers = {} if authorization is None else {"Authorization": authorization}
    response = harness.client.get(path, headers=headers)
    assert response.status_code == 401
    assert response.headers.get("www-authenticate", "").lower().startswith("basic")
    assert "sentinel-only" not in response.text
    assert str(ACTOR) not in response.text
    assert not response.cookies
    assert harness.calls == []
    assert harness.decisions == []


@pytest.mark.parametrize("path", PROTECTED)
def test_F005_SW_022_basic_reaches_mount(
    harness_factory: Callable[..., Harness], path: str,
) -> None:
    """F005-SW-022: positive controls expose trusted actor through all mounts.

    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    response = harness.client.get(
        path, headers={"Authorization": BASIC, "X-Actor": OTHER_ACTOR},
    )
    assert response.status_code == 200
    assert response.json() == {"protected": "sentinel-only", "actor_id": str(ACTOR)}
    assert len(harness.calls) == 1


@pytest.mark.parametrize("secure", [True, False])
def test_F005_SW_022_session_cookie_flags_and_renewal(
    harness_factory: Callable[..., Harness], secure: bool,
) -> None:
    """F005-SW-022: signed browser session is private and renewal rotates CSRF.

    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory(secure=secure)
    response = harness.client.get("/api/v1/session", headers={"Authorization": BASIC})
    assert response.status_code == 200
    flags = response.headers["set-cookie"].lower()
    assert "httponly" in flags and "samesite=" in flags
    assert "samesite=none" not in flags
    assert ("; secure" in flags) is secure
    first = response.json()["csrf_token"]
    second, _, _ = _session(harness)
    assert first and first != second
    assert harness.calls == []


@pytest.mark.parametrize("path", (*PROTECTED, "/api/v1/session"))
def test_F005_SW_022_cookie_does_not_replace_basic(
    harness_factory: Callable[..., Harness], path: str,
) -> None:
    """F005-SW-022: a valid browser cookie never substitutes for Basic.

    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    _session(harness)
    response = harness.client.get(path)
    assert response.status_code == 401
    assert "sentinel-only" not in response.text
    assert harness.calls == []


@pytest.mark.parametrize("path", MUTATIONS)
@pytest.mark.parametrize("invalid", [
    "missing-token", "wrong-token", "missing-cookie", "tampered-cookie",
    "other-session", "renewed-token", "foreign-origin", "null-origin",
])
def test_F005_SW_022_browser_session_and_origin(
    harness_factory: Callable[..., Harness], path: str, invalid: str,
) -> None:
    """F005-SW-022: CSRF, cookie integrity and Origin fail before mutation.

    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    token, name, cookie = _session(harness)
    headers = _browser_headers(token)
    if invalid == "missing-token":
        del headers["X-CSRF-Token"]
    elif invalid == "wrong-token":
        headers["X-CSRF-Token"] = "forged-token"
    elif invalid == "missing-cookie":
        harness.client.cookies.clear()
    elif invalid == "tampered-cookie":
        harness.client.cookies.clear()
        headers["Cookie"] = f"{name}={cookie}tampered"
    elif invalid == "other-session":
        other = harness_factory()
        other_token, _, _ = _session(other)
        headers["X-CSRF-Token"] = other_token
    elif invalid == "renewed-token":
        _session(harness)
    else:
        headers["Origin"] = (
            "https://hostile.test" if invalid == "foreign-origin" else "null"
        )
    response = harness.client.post(path, headers=headers, json={"reason": "fixture"})
    assert response.status_code == 403
    assert "sentinel-only" not in response.text
    assert "access-control-allow-origin" not in response.headers
    assert harness.calls == []
    assert harness.decisions == []


@pytest.mark.parametrize("path", MUTATIONS[:2])
def test_F005_SW_022_browser_api_requires_origin(
    harness_factory: Callable[..., Harness], path: str,
) -> None:
    """F005-SW-022: a browser API cookie/token cannot replace accepted Origin.

    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    token, _, _ = _session(harness)
    response = harness.client.post(
        path, headers={"Authorization": BASIC, "X-CSRF-Token": token},
        json={"reason": "fixture"},
    )
    assert response.status_code == 403
    assert harness.calls == []
    assert harness.decisions == []


@pytest.mark.parametrize("path", MUTATIONS)
def test_F005_SW_010_F005_SW_015_F005_SW_022_browser_mutation(
    harness_factory: Callable[..., Harness], path: str,
) -> None:
    """F005-SW-010/015/022: accepted browser context supplies configured actor.

    @relation(F005-SW-010, scope=function, role=Test)
    @relation(F005-SW-015, scope=function, role=Test)
    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    token, _, _ = _session(harness)
    response = harness.client.post(
        path, headers=_browser_headers(token), json={"reason": "fixture"},
    )
    assert response.status_code == 200
    assert response.json()["actor_id"] == str(ACTOR)
    assert len(harness.calls) == 1
    assert harness.decisions == ([str(ACTOR)] if path.endswith("decisions") else [])


@pytest.mark.parametrize("path", MUTATIONS)
@pytest.mark.parametrize("content_type", [
    None, "text/plain", "application/x-www-form-urlencoded",
])
def test_F005_SW_022_mutations_require_explicit_json(
    harness_factory: Callable[..., Harness], path: str, content_type: str | None,
) -> None:
    """F005-SW-022: otherwise authorized mutations reject non-JSON media types.

    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    token, _, _ = _session(harness)
    headers = _browser_headers(token)
    if content_type:
        headers["Content-Type"] = content_type
    response = harness.client.post(
        path, headers=headers, content='{"reason":"fixture"}',
    )
    assert response.status_code == 422
    assert harness.calls == []
    assert harness.decisions == []


@pytest.mark.parametrize("body", ["{", "", "not-json"])
def test_F005_SW_022_malformed_json_refused(
    harness_factory: Callable[..., Harness], body: str,
) -> None:
    """F005-SW-022: JSON declaration alone cannot authorize malformed input.

    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    response = harness.client.post(
        "/mcp/decisions", content=body,
        headers={"Authorization": BASIC, "Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert harness.calls == []
    assert harness.decisions == []


@pytest.mark.parametrize("authorization", BAD_AUTH)
@pytest.mark.parametrize("path", MUTATIONS)
def test_F005_SW_015_F005_SW_022_no_origin_requires_basic(
    harness_factory: Callable[..., Harness], authorization: str | None, path: str,
) -> None:
    """F005-SW-015/022: trusted-tool CSRF exemption never exempts authentication.

    @relation(F005-SW-015, scope=function, role=Test)
    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    headers = {} if authorization is None else {"Authorization": authorization}
    response = harness.client.post(
        path, headers=headers, json={"reason": "fixture"},
    )
    assert response.status_code == 401
    assert harness.calls == []
    assert harness.decisions == []


def test_F005_SW_010_F005_SW_015_F005_SW_022_mcp_without_session(
    harness_factory: Callable[..., Harness],
) -> None:
    """F005-SW-010/015/022: trusted no-Origin MCP shares operator attribution.

    @relation(F005-SW-010, scope=function, role=Test)
    @relation(F005-SW-015, scope=function, role=Test)
    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    response = harness.client.post(
        "/mcp/decisions", headers={"Authorization": BASIC, "X-Actor": OTHER_ACTOR},
        json={"reason": "fixture"},
    )
    assert response.status_code == 200
    assert response.json()["actor_id"] == str(ACTOR)
    assert harness.decisions == [str(ACTOR)]


@pytest.mark.parametrize("path", ["/api/v1/reviews/item/decisions", "/mcp/decisions"])
@pytest.mark.parametrize("field", ["actor", "actor_id"])
@pytest.mark.parametrize("value", [OTHER_ACTOR, str(ACTOR), None])
def test_F005_SW_010_F005_SW_015_F005_SW_022_actor_fields_refused(
    harness_factory: Callable[..., Harness], path: str, field: str, value: str | None,
) -> None:
    """F005-SW-010/015/022: product validator rejects identity supplied in bodies.

    @relation(F005-SW-010, scope=function, role=Test)
    @relation(F005-SW-015, scope=function, role=Test)
    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    token, _, _ = _session(harness)
    response = harness.client.post(
        path, headers=_browser_headers(token), json={"reason": "fixture", field: value},
    )
    assert response.status_code == 422
    assert harness.calls == []
    assert harness.decisions == []


def test_F005_SW_010_F005_SW_022_identity_denies_runtime(
    harness_factory: Callable[..., Harness],
) -> None:
    """F005-SW-010/022: runtime identity cannot be upgraded by the decision seam.

    @relation(F005-SW-010, scope=function, role=Test)
    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    identity = harness.identity
    with pytest.raises(PermissionError):
        identity.require_operator({"type": "http"})
    runtime = identity.OperatorPrincipal(actor_id=ACTOR, credential_kind="runtime-task")
    with pytest.raises(PermissionError):
        identity.authorize_decision(runtime, {"reason": "fixture"})
    operator = identity.OperatorPrincipal(actor_id=ACTOR, credential_kind="operator")
    assert identity.authorize_decision(operator, {"reason": "fixture"}) == ACTOR


def test_F005_SW_022_cors_preflight_denied(
    harness_factory: Callable[..., Harness],
) -> None:
    """F005-SW-022: hostile browser preflight exposes no authenticated resource.

    @relation(F005-SW-022, scope=function, role=Test)
    """
    harness = harness_factory()
    response = harness.client.options("/mcp/decisions", headers={
        "Authorization": BASIC, "Origin": "https://hostile.test",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type,x-csrf-token",
    })
    assert response.status_code == 403
    assert "access-control-allow-origin" not in response.headers
    assert "sentinel-only" not in response.text
    assert harness.calls == []
