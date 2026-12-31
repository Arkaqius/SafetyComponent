"""Minimal stub of appdaemon Hass API for tests."""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, Optional


class DummyLogger:
    def debug(self, msg: str, *args: Any, **kwargs: Any) -> None:
        return None

    def info(self, msg: str, *args: Any, **kwargs: Any) -> None:
        return None

    def warning(self, msg: str, *args: Any, **kwargs: Any) -> None:
        return None

    def error(self, msg: str, *args: Any, **kwargs: Any) -> None:
        return None

    def __call__(self, msg: str, *args: Any, **kwargs: Any) -> None:
        return None


class Hass:
    def __init__(
        self,
        ad: Optional[Any] = None,
        name: Optional[str] = None,
        logger: Optional[Any] = None,
        args: Optional[Dict[str, Any]] = None,
        config: Optional[Any] = None,
        app: Optional[Any] = None,
        global_vars: Optional[Any] = None,
    ) -> None:
        self.AD = ad
        self.name = name
        self.logger = logger or getattr(ad, "logger", DummyLogger())
        self.args = args or {}
        self.config = config
        self.app_config = app
        self.global_vars = global_vars
        self._state: dict[str, Any] = {}

        # If a mocked AppDaemon instance provides helpers, reuse them
        self.set_state = getattr(ad, "set_state", self.set_state)  # type: ignore
        self.get_state = getattr(ad, "get_state", self.get_state)  # type: ignore
        self.call_service = getattr(ad, "call_service", self.call_service)  # type: ignore
        self.run_in = getattr(ad, "run_in", self.run_in)  # type: ignore
        self.run_every = getattr(ad, "run_every", self.run_every)  # type: ignore
        self.listen_state = getattr(ad, "listen_state", self.listen_state)  # type: ignore
        self.listen_event = getattr(ad, "listen_event", self.listen_event)  # type: ignore
        self.fire_event = getattr(ad, "fire_event", self.fire_event)  # type: ignore
        self.cancel_listen_event = getattr(  # type: ignore
            ad, "cancel_listen_event", self.cancel_listen_event
        )
        self.render_template = getattr(ad, "render_template", self.render_template)  # type: ignore

    def log(self, msg: str, *args: Any, **kwargs: Any) -> None:
        if hasattr(self.logger, "info"):
            try:
                self.logger.info(msg, *args, **kwargs)
            except Exception:
                pass
        return None

    def set_state(
        self,
        entity_id: str,
        state: Any = None,
        attributes: Optional[dict] = None,
        **kwargs: Any,
    ) -> None:
        self._state[entity_id] = {"state": state, "attributes": attributes or {}}

    def get_state(self, entity_id: str, **kwargs: Any) -> Any:
        return self._state.get(entity_id, {}).get("state")

    def call_service(self, service: str, **kwargs: Any) -> None:
        return None

    def render_template(self, template: str, **kwargs: Any) -> Any:
        """Resolve the small area-name template subset used by tests."""
        match = re.search(r'area_name\("([^\"]+)"\)', template)
        if match is None:
            return None
        return {
            "office": "Office",
            "kitchen": "Kitchen",
        }.get(match.group(1))

    def stop_app(self, name: Optional[str]) -> None:
        self._stopped = name

    def run_in(self, callback: Callable, delay: float, **kwargs: Any) -> Any:
        # The timed broker drain is driven explicitly by tests, never recursively.
        if delay > 0 and kwargs.get("__silent"):
            return (callback, delay, kwargs)
        # Other legacy fixture timers execute immediately.
        return callback(**kwargs)

    def run_every(
        self,
        callback: Callable,
        start: Any,
        interval: int,
        **kwargs: Any,
    ) -> Any:
        # Return a dummy timer handle; periodic execution is driven explicitly in tests.
        return (callback, start, interval, kwargs)

    def listen_state(self, callback: Callable, entity: str, **kwargs: Any) -> Any:
        # Return a dummy handle for cancellation in potential future extensions
        return (callback, entity, kwargs)

    def listen_event(self, callback: Callable, event: str, **kwargs: Any) -> Any:
        """Return a dummy Home Assistant event-listener handle."""

        return (callback, event, kwargs)

    def fire_event(self, event: str, **kwargs: Any) -> None:
        """Publish a Home Assistant event in tests without external side effects."""

        return None

    def cancel_listen_event(self, handle: Any) -> None:
        return None

    def cancel_timer(self, handle: Any) -> None:
        return None

    def cancel_listen_state(self, handle: Any) -> None:
        return None
