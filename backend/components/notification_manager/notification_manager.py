"""Fault notification lifecycle, scheduling, persistence, and diagnostics."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from typing import Any, Optional
from uuid import uuid4

import appdaemon.plugins.hass.hassapi as hass

from components.core.localization import Localizer
from components.core.lifecycle import CancellationKind, LifecycleScope
from components.core.snapshot_writer import SnapshotWriter, process_snapshot_writer
from components.core.types_common import FaultState
from components.notification_manager.history import (
    HISTORY_LIMIT,
    restore_history,
    submission_entry,
)
from components.notification_manager.local_annunciator import LocalAnnunciator
from components.notification_manager.mobile_push_provider import MobilePushProvider
from components.notification_manager.models import (
    DeliveryDisposition, PendingDelivery, TargetDeliveryResult, heating_incident_id,
)
from components.notification_manager.presentation import NotificationPresentation
from components.notification_manager.schema import NotificationConfig
from components.notification_manager.state_store import (
    InMemoryNotificationStateStore,
    NotificationStateStore,
)


_STATE_VERSION = 1
_ACK_PREFIX = "SAFETY_ACK_"
_UI_ACK_EVENT = "safety_notification_acknowledge"
TEST_NOTIFICATION_EVENT = "safety_notification_test"
RESET_NOTIFICATIONS_EVENT = "safety_notification_reset"


class NotificationManager:
    """Manage one persistent, retryable mobile notification per fault."""

    def __init__(
        self,
        hass_app: hass.Hass,
        notification_config: dict[str, Any],
        *,
        localizer: Localizer | None = None,
        mobile_provider: MobilePushProvider | None = None,
        local_annunciator: LocalAnnunciator | None = None,
        state_store: NotificationStateStore | None = None,
        mqtt_entities: Any | None = None,
        clock: Callable[[], float] | None = None,
        diagnostics_observer: Callable[..., None] | None = None,
        snapshot_writer: SnapshotWriter | None = None,
    ) -> None:
        """Create the manager without registering AppDaemon callbacks."""

        self.hass_app = hass_app
        required_sections = {
            "mobile",
            "retry",
            "level_one_repeat",
            "persistence",
            "local",
        }
        if required_sections.issubset(notification_config):
            # AppCfgValidator already produced the canonical runtime mapping.
            self.notification_config = notification_config
        else:
            model = NotificationConfig.model_validate(
                notification_config, context={"strict_validation": False}
            )
            self.notification_config = model.model_dump()
        self.localizer = localizer or Localizer()
        self.presentation = NotificationPresentation(hass_app, self.localizer)
        self.mobile_provider = mobile_provider or MobilePushProvider(
            hass_app, self.notification_config["mobile"]
        )
        self.local_annunciator = local_annunciator or LocalAnnunciator(
            hass_app, self.notification_config["local"],
            diagnostics_observer=diagnostics_observer,
        )
        self.state_store = state_store or InMemoryNotificationStateStore()
        self.mqtt_entities = mqtt_entities
        self.diagnostics_observer = diagnostics_observer
        self._clock = clock or time.time
        self.scope = LifecycleScope("notification_manager", enabled=True)
        self._async_delivery = getattr(self.mobile_provider, "dispatcher", None) is not None
        self._writer = snapshot_writer or (
            process_snapshot_writer("notification_state") if self._async_delivery else None
        )
        self._batching_persistence = False
        self._persistence_requested = False
        self._write_owner = uuid4().hex
        self._write_revision = 0
        self._durable_revision = 0
        self._durability_error: str | None = None
        self._durability_error_revision = 0
        if self._writer is not None:
            self._writer.claim(self._write_owner)
        self._async_pending: dict[tuple[str, str], tuple[str, str]] = {}
        self._async_deadlines: dict[str, tuple[PendingDelivery, float]] = {}
        self._response_deadlines: dict[str, float] = {}
        self.active_notification: dict[str, dict[str, Any]] = {}
        self.pending_deliveries: dict[str, PendingDelivery] = {}
        self.notification_history: list[dict[str, Any]] = []
        self.wan_online: bool | None = (
            None if self.notification_config.get("wan_entity") else True
        )
        self._started = False
        self._operator_action_at: dict[str, float] = {}
        self._counters: dict[str, int] = {
            "accepted_attempts": 0,
            "failed_attempts": 0,
            "deadline_misses": 0,
            "exhausted_deliveries": 0,
        }
        self._last_attempt_at: float | None = None
        self._last_success_at: float | None = None
        self._last_result = "not_attempted"
        self._last_error: str | None = None
        self._channel_status: dict[str, dict[str, Any]] = {
            service: {
                "status": "not_attempted",
                "last_attempt_at": None,
                "last_error": "",
            }
            for service in self.mobile_provider.services
        }
        self._restore_state()

    def start(self) -> None:
        """Register diagnostics, WAN monitoring, actions, and scheduler."""

        if self._started:
            return
        self.mobile_provider.validate_services()
        self.scope.enabled = True
        self.scope.start()
        self.mobile_provider.start()
        self.local_annunciator.start()
        self._started = True
        if self.mqtt_entities is not None:
            self.mqtt_entities.register_sensor(
                self.notification_config["diagnostics_sensor_id"],
                "Notification Delivery Health",
                icon="mdi:message-alert-outline",
                entity_category="diagnostic",
            )

        wan_entity = self.notification_config.get("wan_entity")
        if wan_entity:
            current = self.hass_app.get_state(wan_entity)
            self.wan_online = self._is_wan_online(current)
            self.scope.declare(
                "wan", CancellationKind.STATE,
                lambda callback: self.hass_app.listen_state(callback, wan_entity),
                self.handle_wan_state, self.hass_app.cancel_listen_state,
            )

        listen_event = getattr(self.hass_app, "listen_event", None)
        if callable(listen_event):
            events: tuple[tuple[str, Callable[..., None]], ...] = (
                ("mobile_app_notification_action", self.handle_mobile_action),
                (_UI_ACK_EVENT, self.handle_ui_acknowledgement),
                (TEST_NOTIFICATION_EVENT, self.handle_test_notification),
                (RESET_NOTIFICATIONS_EVENT, self.handle_reset_notifications),
            )
            for event, callback in events:
                def register_event(handler: Callable[..., Any], event_name: str = event) -> Any:
                    return listen_event(handler, event_name)

                self.scope.declare(
                    event, CancellationKind.EVENT,
                    register_event,
                    callback, self.hass_app.cancel_listen_event,
                )
        self.scope.declare(
            "tick", CancellationKind.TIMER,
            lambda callback: self.hass_app.run_every(callback, "now", 1),
            self.tick, self.hass_app.cancel_timer,
        )
        self._publish_diagnostics()

    def stop(self) -> None:
        """Fence callbacks and admit a final snapshot without claiming its durability."""

        self.scope.stop()
        try:
            self.mobile_provider.stop()
        finally:
            try:
                self.local_annunciator.stop()
            finally:
                self._async_pending.clear()
                self._async_deadlines.clear()
                self._started = False
                self._persist_state()

    def retire_fault(self, tag: str, *, restore_outputs: bool = True) -> None:
        """Retire lifecycle state without asserting recovery or erasing history."""
        self._response_deadlines.pop(tag, None)
        local_changed = not restore_outputs and self.local_annunciator.forget_fault(tag)
        if not local_changed and tag not in self.active_notification and not any(
            pending.tag == tag for pending in self.pending_deliveries.values()
        ):
            return
        self.active_notification.pop(tag, None)
        self._drop_pending_for_tag(tag)
        if restore_outputs:
            self._clear_local(tag)
        self._persist_state()
        self._publish_diagnostics()

    def release_local_inhibition(self, reason: str) -> None:
        """Persist a proven restriction withdrawal without restoring outputs."""
        if self.local_annunciator.release_inhibition(reason):
            self._persist_state()

    def _accept_operator_action(self, action: str, data: Mapping[str, Any]) -> bool:
        """Require explicit confirmation and bound repeated operator requests."""
        if not isinstance(data, Mapping) or data.get("confirmed") is not True:
            return False
        now = self._clock()
        previous = self._operator_action_at.get(action)
        if previous is not None and now - previous < 60:
            return False
        self._operator_action_at[action] = now
        return True

    def handle_test_notification(self, event: str, data: Mapping[str, Any], *args: Any, **kwargs: Any) -> None:
        """Send a mobile-only test through normal delivery without attesting receipt."""
        if not self._accept_operator_action("test", data):
            return
        self._queue_delivery(
            tag="safety-notification-operator-test", level=3,
            title=self.localizer.text("notification.test.title"),
            message=self.localizer.text("notification.test.message"), kind="test",
        )

    def handle_reset_notifications(self, event: str, data: Mapping[str, Any], *args: Any, **kwargs: Any) -> None:
        """Reset old notification data, then reissue still-active safety warnings."""
        if not self._accept_operator_action("reset", data):
            return
        active = {tag: dict(record) for tag, record in self.active_notification.items()}
        self.active_notification.clear()
        self.pending_deliveries.clear()
        self.notification_history.clear()
        for key in self._counters:
            self._counters[key] = 0
        self._last_attempt_at = None
        self._last_success_at = None
        self._last_result = "reset"
        self._last_error = None
        self._channel_status = {
            service: {"status": "not_attempted", "last_attempt_at": None, "last_error": ""}
            for service in self.mobile_provider.services
        }
        # Reset is not a safety acknowledgement or an actuator command. Preserve
        # annunciator restrictions and rebuild live warnings with fresh repeats.
        for tag, record in active.items():
            record.update(acknowledged=False, acknowledged_at=None, repeat_count=0)
            level = int(record["level"])
            repeat = self.notification_config["level_one_repeat"]
            record["next_repeat_at"] = self._clock() + repeat["interval_seconds"] if level == 1 and repeat["enabled"] else None
            self.active_notification[tag] = record
            if level in (1, 2, 3):
                self._queue_delivery(tag=tag, level=level, title=str(record["title"]), message=str(record["message"]), kind="new")
        self._persist_state()
        self._publish_diagnostics()

    def notify(
        self,
        fault: str,
        level: int,
        fault_status: FaultState,
        additional_info: Optional[dict],
        fault_tag: str,
        friendly_name: Optional[str] = None,
    ) -> None:
        """Create, refresh, resolve, or remove one fault notification."""

        context = additional_info or {}
        display_name = self.presentation.problem(friendly_name, context)
        if fault == "ExternalWeatherExposure" and fault_status == FaultState.SET:
            display_name = self.presentation.weather_problem(context) or display_name
        deadline = (additional_info or {}).get("response_deadline_monotonic")
        if (fault_status == FaultState.SET and isinstance(deadline, (int, float))
                and not isinstance(deadline, bool) and math.isfinite(deadline)):
            self._response_deadlines[fault_tag] = float(deadline)
        elif fault_status in {FaultState.CLEARED, FaultState.SHADOWED}:
            self._response_deadlines.pop(fault_tag, None)
        safe_info = self._filter_details(additional_info)
        default_message = self.presentation.default_recommendation(additional_info or {})
        heating_id = heating_incident_id((additional_info or {}).get("incident_id")) if fault.startswith("Heating") else ""

        if fault_status == FaultState.SET:
            self._set_active_fault(display_name, level, safe_info, fault_tag, default_message, heating_id=heating_id)
            return
        if fault_status == FaultState.CLEARED:
            subject = self.presentation.input_subject(additional_info or {}) or friendly_name or display_name
            self._resolve_fault(subject, level, safe_info, fault_tag, heating_id=heating_id)
            return
        if fault_status == FaultState.SHADOWED:
            self._remove_fault(level, fault_tag, heating_id=heating_id)
            return
        self.hass_app.log(f"Invalid fault status '{fault_status}'", level="WARNING")

    def handle_fault_event(
        self,
        *,
        fault_name: str,
        fault_friendly_name: Optional[str] = None,
        level: int,
        fault_state: FaultState,
        additional_info: Optional[dict],
        fault_tag: str,
        should_notify: bool = True,
        **_: object,
    ) -> None:
        """Consume a FaultManager EventBus event."""

        if (
            fault_name == "InternalFlammableGasDetected"
            and fault_state == FaultState.SET
        ):
            inhibit_switching = getattr(
                self.local_annunciator, "inhibit_switching", None
            )
            if callable(inhibit_switching):
                self.inhibit_local_switching(
                    "active_or_unresolved_flammable_gas"
                )

        restored_fault_needs_reconciliation = (
            fault_tag in self.active_notification
            and fault_state in {FaultState.CLEARED, FaultState.SHADOWED}
        )
        if should_notify or restored_fault_needs_reconciliation:
            self.notify(
                fault_name,
                level,
                fault_state,
                additional_info,
                fault_tag,
                friendly_name=fault_friendly_name,
            )

    def inhibit_local_switching(self, reason: str) -> None:
        """Persist a component-supplied local switching restriction."""

        inhibit_switching = getattr(
            self.local_annunciator, "inhibit_switching", None
        )
        if callable(inhibit_switching):
            inhibit_switching(reason)
            self._persist_state()

    def handle_mobile_action(
        self,
        event_name: str,
        data: Mapping[str, Any],
        callback_kwargs: Mapping[str, Any] | None = None,
        **_: Any,
    ) -> None:
        """Acknowledge the matching fault and visibly refresh its notification."""

        del event_name, callback_kwargs
        action = str(data.get("action", ""))
        if not action.startswith(_ACK_PREFIX):
            return
        self._acknowledge_tag(action[len(_ACK_PREFIX) :])

    def handle_ui_acknowledgement(
        self,
        event_name: str,
        data: Mapping[str, Any],
        callback_kwargs: Mapping[str, Any] | None = None,
        **_: Any,
    ) -> None:
        """Acknowledge a notification requested by authenticated SafetyHome."""

        del event_name, callback_kwargs
        self._acknowledge_tag(str(data.get("tag", "")))

    def _acknowledge_tag(self, tag: str) -> None:
        """Persist one active acknowledgement and replace superseded deliveries."""

        if not tag:
            return
        record = self.active_notification.get(tag)
        if record is None or record.get("acknowledged") is True:
            return
        record["acknowledged"] = True
        record["acknowledged_at"] = self._clock()
        record["next_repeat_at"] = None
        self._drop_pending_for_tag(tag)
        level = int(record["level"])
        if level in (1, 2, 3):
            record["data"] = self.mobile_provider.build_payload(
                level=level,
                tag=tag,
                acknowledgement_title=self.localizer.text(
                    "notification.action.ack"
                ),
                quiet=True,
                resolved=False,
                acknowledged=True,
            )
            self._persist_state()
            self._queue_delivery(
                tag=tag,
                level=level,
                title=str(record["title"]),
                message=str(record["message"]),
                kind="acknowledged",
            )
        else:
            self._persist_state()
            self._publish_diagnostics()
        self.hass_app.log(
            f"Notification acknowledged for tag '{tag}'; repeats suppressed",
            level="INFO",
        )

    def handle_wan_state(
        self, entity: str, attribute: str, old: Any, new: Any, **_: Any
    ) -> None:
        """Queue while WAN is unconfirmed and flush after confirmed recovery."""

        del entity, attribute, old
        was_online = self.wan_online
        self.wan_online = self._is_wan_online(new)
        if self.wan_online and not was_online:
            now = self._clock()
            for delivery in self.pending_deliveries.values():
                delivery.next_attempt_at = now
            self.tick()
        else:
            self._persist_state()
            self._publish_diagnostics()

    def tick(self, **_: Any) -> None:
        """Process due retries and bounded L1 repeats."""

        self._drain_persistence()
        now = self._clock()
        state_changed = False
        for delivery in self.pending_deliveries.values():
            if (not self._async_delivery or not self.wan_online) and not delivery.deadline_missed and now > delivery.deadline_at:
                delivery.deadline_missed = True
                self._counters["deadline_misses"] += 1
                state_changed = True
        if self.wan_online:
            for delivery in list(self.pending_deliveries.values()):
                if delivery.next_attempt_at <= now:
                    self._attempt_delivery(delivery)

        repeat_policy = self.notification_config["level_one_repeat"]
        if repeat_policy["enabled"] and repeat_policy["max_repeats"] > 0:
            for tag, record in list(self.active_notification.items()):
                next_repeat = record.get("next_repeat_at")
                if (
                    record.get("level") == 1
                    and not record.get("acknowledged", False)
                    and next_repeat is not None
                    and float(next_repeat) <= now
                    and int(record.get("repeat_count", 0))
                    < repeat_policy["max_repeats"]
                ):
                    record["repeat_count"] = int(record.get("repeat_count", 0)) + 1
                    record["next_repeat_at"] = (
                        None
                        if record["repeat_count"] >= repeat_policy["max_repeats"]
                        else now + repeat_policy["interval_seconds"]
                    )
                    state_changed = True
                    self._queue_delivery(
                        tag=tag,
                        level=1,
                        title=str(record["title"]),
                        message=str(record["message"]),
                        kind="repeat",
                    )
        if state_changed:
            self._persist_state()
        self._publish_diagnostics()

    def _filter_details(self, additional_info: Optional[dict]) -> dict[str, Any]:
        """Drop non-approved fault context before it reaches push or persistence."""

        if not additional_info:
            return {}
        allowed = set(self.notification_config["allowed_detail_fields"])
        return {
            str(key).strip().lower(): value
            for key, value in additional_info.items()
            if str(key).strip().lower() in allowed
        }

    @staticmethod
    def _get_detail(additional_info: Optional[dict], detail_name: str) -> Any:
        if not additional_info:
            return None
        return additional_info.get(detail_name.strip().lower())

    def _format_active_message(
        self, friendly_name: str, additional_info: Optional[dict]
    ) -> str:
        recommendation = self._get_detail(additional_info, "recommendation")
        return str(recommendation) if recommendation else ""

    def _format_cleared_message(
        self, friendly_name: str, additional_info: Optional[dict]
    ) -> str:
        lines = [self.localizer.text("notification.cleared", fault=friendly_name)]
        location = self._get_detail(additional_info, "location")
        if location:
            lines.append(str(location))
        recovery_evidence = self._get_detail(additional_info, "heating_recovery_evidence")
        if isinstance(recovery_evidence, str) and recovery_evidence:
            lines.append(recovery_evidence[:256])
        return "\n".join(lines)

    def _set_active_fault(
        self,
        display_name: str,
        level: int,
        additional_info: dict[str, Any],
        tag: str,
        default_message: str,
        *,
        heating_id: str = "",
    ) -> None:
        existing = self.active_notification.get(tag)
        is_new = existing is None
        previous_level = int((existing or {}).get("level", level))
        is_escalation = existing is not None and level < previous_level
        should_alert = is_new or is_escalation
        restored_guidance = (existing or {}).get("_recovery_messages", {})
        if isinstance(restored_guidance, list):
            recovery_messages = {
                f"legacy-{index}": str(message)
                for index, message in enumerate(restored_guidance)
            }
        elif isinstance(restored_guidance, dict):
            recovery_messages = {
                str(key): str(message)
                for key, message in restored_guidance.items()
            }
        else:
            recovery_messages = {}
        base_message = self._format_active_message(display_name, additional_info)
        title = self.presentation.title(display_name, level, additional_info)
        record: dict[str, Any] = {
            "title": title,
            "message": base_message,
            "level": level,
            "_base_message": base_message,
            "_default_message": default_message,
            "_details": additional_info,
            "_recovery_messages": recovery_messages,
            "acknowledged": (
                False
                if is_escalation
                else bool((existing or {}).get("acknowledged", False))
            ),
            "acknowledged_at": (
                None if is_escalation else (existing or {}).get("acknowledged_at")
            ),
            "repeat_count": (
                0 if is_escalation else int((existing or {}).get("repeat_count", 0))
            ),
            "next_repeat_at": (existing or {}).get("next_repeat_at"),
            "_accepted_content_by_service": dict(
                (existing or {}).get("_accepted_content_by_service", {})
            ),
        }
        if heating_id:
            record["_heating_incident_id"] = heating_id
        self._refresh_notification_message(record)
        if (
            should_alert
            and level == 1
            and self.notification_config["level_one_repeat"]["enabled"]
        ):
            record["next_repeat_at"] = (
                self._clock()
                + self.notification_config["level_one_repeat"]["interval_seconds"]
            )
        elif level != 1:
            record["next_repeat_at"] = None
        if level in (1, 2, 3):
            record["data"] = self.mobile_provider.build_payload(
                level=level,
                tag=tag,
                acknowledgement_title=self.localizer.text("notification.action.ack"),
                quiet=not should_alert,
                resolved=False,
                acknowledged=bool(record["acknowledged"]),
            )
        if is_new or is_escalation:
            self._drop_pending_for_tag(tag)
        self.active_notification[tag] = record
        self._persist_state()

        if should_alert:
            try:
                self.local_annunciator.activate(level, tag)
                self._persist_state()
            except Exception as exc:
                self.hass_app.log(
                    f"Local annunciator failed for tag '{tag}': {exc}", level="ERROR"
                )
        elif existing is not None and previous_level != level:
            try:
                update_level = getattr(self.local_annunciator, "update_level", None)
                if callable(update_level):
                    update_level(level, tag)
                    self._persist_state()
            except Exception as exc:
                self.hass_app.log(
                    f"Unable to update local annunciator for tag '{tag}': {exc}",
                    level="ERROR",
                )
        if level in (1, 2, 3):
            self._queue_delivery(
                tag=tag,
                level=level,
                title=title,
                message=str(record["message"]),
                kind="new" if should_alert else "update",
            )

    def _resolve_fault(
        self,
        display_name: str,
        level: int,
        additional_info: dict[str, Any],
        tag: str,
        *,
        heating_id: str = "",
    ) -> None:
        prior = self.active_notification.get(tag, {})
        heating_id = heating_id or heating_incident_id(prior.get("_heating_incident_id"))
        self.active_notification.pop(tag, None)
        self._drop_pending_for_tag(tag)
        self._clear_local(tag)
        if level in (1, 2, 3):
            self._queue_delivery(
                tag=tag,
                level=level,
                title=self.localizer.text("notification.title.cleared"),
                message=self._format_cleared_message(display_name, additional_info),
                kind="resolved",
                heating_id=heating_id,
            )

    def _remove_fault(self, level: int, tag: str, *, heating_id: str = "") -> None:
        prior = self.active_notification.get(tag, {})
        heating_id = heating_id or heating_incident_id(prior.get("_heating_incident_id"))
        self.active_notification.pop(tag, None)
        self._drop_pending_for_tag(tag)
        self._clear_local(tag)
        if level in (1, 2, 3):
            self._queue_delivery(
                tag=tag,
                level=level,
                title="",
                message="clear_notification",
                kind="clear",
                heating_id=heating_id,
            )

    def _clear_local(self, tag: str) -> None:
        try:
            self.local_annunciator.clear(tag)
            self._persist_state()
        except Exception as exc:
            self.hass_app.log(
                f"Unable to restore local annunciator for tag '{tag}': {exc}",
                level="ERROR",
            )

    def _title(self, level: int) -> str:
        return self.localizer.text(f"notification.title.{level}")

    def _content_signature(
        self, *, tag: str, level: int, title: str, message: str
    ) -> str:
        """Identify visible content and actions independently of alert sound."""
        acknowledged = bool(self.active_notification.get(tag, {}).get("acknowledged", False))
        payload = self.mobile_provider.build_payload(
            level=level, tag=tag,
            acknowledgement_title=self.localizer.text("notification.action.ack"),
            quiet=True, resolved=False, acknowledged=acknowledged,
        )
        content = json.dumps([level, title, message, payload], sort_keys=True)
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def _queue_delivery(
        self, *, tag: str, level: int, title: str, message: str, kind: str, heating_id: str = ""
    ) -> None:
        if level == 4:
            return
        now = self._clock()
        heating_id = heating_id or heating_incident_id(self.active_notification.get(tag, {}).get("_heating_incident_id"))
        delivery_key = f"{tag}:{'active' if kind in {'new', 'update'} else kind}"
        target_services = tuple(self.mobile_provider.services)
        if kind == "update":
            pending_new = self.pending_deliveries.get(f"{tag}:active")
            if pending_new is not None and pending_new.kind == "new":
                pending_new.level = level
                pending_new.title = title
                pending_new.message = message
                pending_new.heating_incident_id = heating_id
                pending_new_targets = set(pending_new.target_services)
                target_services = tuple(
                    service
                    for service in self.mobile_provider.services
                    if service not in pending_new_targets
                )
                self._persist_state()
                if self._async_delivery:
                    self._attempt_delivery(pending_new)
                delivery_key = f"{tag}:update"
            signature = self._content_signature(
                tag=tag, level=level, title=title, message=message
            )
            accepted = self.active_notification.get(tag, {}).get("_accepted_content_by_service", {})
            target_services = tuple(
                service for service in target_services
                if accepted.get(service) != signature
            )
            pending_update = self.pending_deliveries.get(delivery_key)
            if not target_services:
                if pending_update is not None and pending_update.kind == "update":
                    del self.pending_deliveries[delivery_key]
                self._persist_state()
                self._publish_diagnostics()
                return
            if pending_update is not None and pending_update.kind == "update":
                pending_update.level = level
                pending_update.title = title
                pending_update.message = message
                pending_update.heating_incident_id = heating_id
                # Changed content must also reach previously successful targets.
                # Accepted signatures omit only targets already holding this content.
                pending_update.target_services = target_services
                # Keep original deadlines and retry timing.
                self._persist_state()
                if self._async_delivery:
                    self._attempt_delivery(pending_update)
                return
            for pending_id, pending in list(self.pending_deliveries.items()):
                if pending.tag == tag and pending_id != f"{tag}:active":
                    del self.pending_deliveries[pending_id]
        deadline = now + self.notification_config["retry"]["deadlines_seconds"][level]
        absolute = self._response_deadlines.get(tag) if kind in {"new", "update"} else None
        if absolute is not None:
            dispatcher = self.mobile_provider.dispatcher
            deadline = min(deadline, absolute if dispatcher is None else now + absolute - dispatcher.clock())
        delivery = PendingDelivery(
            delivery_id=delivery_key,
            tag=tag,
            level=level,
            title=title,
            message=message,
            kind=kind,
            created_at=now,
            deadline_at=deadline,
            next_attempt_at=now + (1 if kind == "update" else 0),
            target_services=target_services,
            incident_id=uuid4().hex,
            heating_incident_id=heating_id,
        )
        self.pending_deliveries[delivery_key] = delivery
        self._persist_state()
        if self.wan_online and kind != "update":
            self._attempt_delivery(delivery)
        elif not self.wan_online:
            for service in delivery.target_services:
                self._channel_status[service] = {
                    "status": "queued",
                    "last_attempt_at": None,
                    "last_error": "WAN is not positively online",
                }
            self._last_result = "queued_wan_unconfirmed"
            self._persist_state()
            self._publish_diagnostics()

    def _attempt_delivery(self, delivery: PendingDelivery) -> None:
        if self._async_delivery:
            self._admit_async_delivery(delivery)
            return
        now = self._clock()
        if not delivery.deadline_missed and now > delivery.deadline_at:
            delivery.deadline_missed = True
            self._counters["deadline_misses"] += 1
        delivery.attempts += 1
        self._last_attempt_at = now

        if delivery.kind == "clear":
            result = self.mobile_provider.clear(
                delivery.tag, services=delivery.target_services
            )
        else:
            active_record = self.active_notification.get(delivery.tag, {})
            acknowledged = delivery.kind in {"acknowledged", "test"} or bool(
                active_record.get("acknowledged", False)
            )
            signature = self._content_signature(
                tag=delivery.tag, level=delivery.level,
                title=delivery.title, message=delivery.message,
            )
            result = self.mobile_provider.send(
                level=delivery.level,
                title=delivery.title,
                message=delivery.message,
                tag=delivery.tag,
                acknowledgement_title=self.localizer.text("notification.action.ack"),
                quiet=delivery.kind in {"update", "acknowledged", "resolved"},
                resolved=delivery.kind == "resolved",
                acknowledged=acknowledged,
                services=delivery.target_services,
            )

        completed_at = self._clock()
        self._last_attempt_at = completed_at
        if not delivery.deadline_missed and completed_at > delivery.deadline_at:
            delivery.deadline_missed = True
            self._counters["deadline_misses"] += 1

        accepted_count = sum(
            1
            for target in result.targets
            if target.disposition.value == "accepted_by_home_assistant"
        )
        self._counters["accepted_attempts"] += accepted_count
        self._counters["failed_attempts"] += len(result.failed_services)
        for target in result.targets:
            if (
                target.disposition.value == "accepted_by_home_assistant"
                and delivery.kind in {"new", "update", "acknowledged", "repeat"}
                and delivery.tag in self.active_notification
            ):
                self.active_notification[delivery.tag].setdefault(
                    "_accepted_content_by_service", {}
                )[target.service] = signature
            self.notification_history.append(
                submission_entry(delivery, target, completed_at)
            )
            self._channel_status[target.service] = {
                "status": target.disposition.value,
                "last_attempt_at": completed_at,
                "last_error": target.error or "",
            }
        self.notification_history = self.notification_history[-HISTORY_LIMIT:]
        if result.completed:
            self.pending_deliveries.pop(delivery.delivery_id, None)
            if result.accepted:
                self._last_success_at = completed_at
            self._last_result = "accepted_by_home_assistant"
            self._last_error = None
        elif delivery.attempts >= self.notification_config["retry"]["max_attempts"]:
            self.pending_deliveries.pop(delivery.delivery_id, None)
            self._counters["exhausted_deliveries"] += 1
            self._last_result = "failed_exhausted"
            self._last_error = result.error
            self.hass_app.log(
                f"Notification delivery exhausted for tag '{delivery.tag}': {result.error}",
                level="ERROR",
            )
        else:
            delivery.target_services = result.failed_services
            exponent = max(0, delivery.attempts - 1)
            delay = min(
                self.notification_config["retry"]["base_delay_seconds"] * (2**exponent),
                self.notification_config["retry"]["max_delay_seconds"],
            )
            delivery.next_attempt_at = completed_at + delay
            self._last_result = "failed_retry_scheduled"
            self._last_error = result.error
        self._persist_state()
        self._publish_diagnostics()

    def _admit_async_delivery(self, delivery: PendingDelivery) -> None:
        """Enqueue current target intent without waiting for transport completion."""
        dispatcher = self.mobile_provider.dispatcher
        if dispatcher is None or not self.scope.eligible:
            return
        signature = self._content_signature(
            tag=delivery.tag, level=delivery.level, title=delivery.title, message=delivery.message,
        )
        targets = tuple(service for service in delivery.target_services if (
            (delivery.delivery_id, service) not in self._async_pending
            or self._async_pending[(delivery.delivery_id, service)][1] != signature
        ))
        if not targets:
            return
        delivery.attempts += 1
        self._last_attempt_at = self._clock()
        sent = replace(delivery)
        deadline_record = self._async_deadlines.get(delivery.delivery_id)
        if deadline_record is None or deadline_record[0] is not delivery:
            initial = dispatcher.clock() + max(0, delivery.deadline_at - self._clock())
            if delivery.kind == "new":
                initial = min(initial, self._response_deadlines.get(delivery.tag, initial))
            deadline_record = (delivery, initial)
            self._async_deadlines[delivery.delivery_id] = deadline_record
        deadline = deadline_record[1]
        deadlines = {service: min(deadline, self._response_deadlines.get(delivery.tag, deadline))
                     if delivery.kind in {"new", "update"} else deadline for service in targets}
        completed = self.scope.guard(
            lambda target: self._complete_async_delivery(delivery, sent, signature, target)
        )

        def eligible() -> bool:
            return self.pending_deliveries.get(delivery.delivery_id) is delivery

        if delivery.kind == "clear":
            result = self.mobile_provider.clear(
                delivery.tag, services=targets, on_complete=completed, deadline_at=deadline,
                incident_id=delivery.incident_id,
                before_dispatch=eligible,
                deadlines=deadlines,
            )
        else:
            result = self.mobile_provider.send(
                level=delivery.level, title=delivery.title, message=delivery.message,
                tag=delivery.tag, acknowledgement_title=self.localizer.text("notification.action.ack"),
                quiet=delivery.kind in {"update", "acknowledged", "resolved"},
                resolved=delivery.kind == "resolved",
                acknowledged=delivery.kind in {"acknowledged", "test"} or bool(
                    self.active_notification.get(delivery.tag, {}).get("acknowledged", False)
                ), services=targets, on_complete=completed, deadline_at=deadline,
                incident_id=delivery.incident_id,
                before_dispatch=eligible,
                deadlines=deadlines,
            )
        self._last_result = "queued"
        for target in result.targets:
            key = (delivery.delivery_id, target.service)
            self._async_pending[key] = (target.operation_id, signature)
            self._channel_status[target.service] = {
                "status": target.disposition.value, "last_attempt_at": None,
                "last_error": target.error or "",
            }
            if target.disposition != DeliveryDisposition.QUEUED:
                completed(target)
        self._persist_state()

    def _complete_async_delivery(
        self, delivery: PendingDelivery, sent: PendingDelivery, signature: str,
        target: TargetDeliveryResult,
    ) -> None:
        """Apply an exact current target receipt on the owner, preserving deadline misses."""
        key = (delivery.delivery_id, target.service)
        receipt = self._async_pending.get(key)
        if (self.pending_deliveries.get(delivery.delivery_id) is not delivery
                or receipt != (target.operation_id, signature)):
            return
        now = self._clock()
        missed = target.deadline_missed or (target.completed_at_monotonic is None and now > delivery.deadline_at)
        if missed and not delivery.deadline_missed:
            delivery.deadline_missed = True
            self._counters["deadline_misses"] += 1
        accepted = target.disposition == DeliveryDisposition.ACCEPTED
        if accepted:
            self._counters["accepted_attempts"] += 1
            self._last_success_at = now
            active = self.active_notification.get(delivery.tag)
            if active is not None and delivery.kind in {"new", "update", "acknowledged", "repeat"}:
                active.setdefault("_accepted_content_by_service", {})[target.service] = signature
        else:
            self._counters["failed_attempts"] += 1
        if target.handed_off:
            self.notification_history.append(submission_entry(replace(sent, deadline_missed=missed), target, now))
        self.notification_history = self.notification_history[-HISTORY_LIMIT:]
        self._channel_status[target.service] = {
            "status": target.disposition.value, "last_attempt_at": now,
            "last_error": target.error or ("deadline_missed" if missed else ""),
            "deadline_missed": missed,
        }
        self._async_pending.pop(key, None)
        current_signature = self._content_signature(
            tag=delivery.tag, level=delivery.level, title=delivery.title, message=delivery.message,
        )
        terminal = accepted or missed or delivery.attempts >= self.notification_config["retry"]["max_attempts"]
        if terminal and signature == current_signature:
            delivery.target_services = tuple(s for s in delivery.target_services if s != target.service)
        if not delivery.target_services:
            self.pending_deliveries.pop(delivery.delivery_id, None)
            self._async_deadlines.pop(delivery.delivery_id, None)
        if not accepted and terminal:
            self._counters["exhausted_deliveries"] += 1
        delay = min(
            self.notification_config["retry"]["base_delay_seconds"] * 2 ** max(0, delivery.attempts - 1),
            self.notification_config["retry"]["max_delay_seconds"],
        )
        delivery.next_attempt_at = now + (delay if signature == current_signature else 0)
        self._last_result = "accepted_by_home_assistant" if accepted else "failed_retry_scheduled" if not terminal else "failed_exhausted"
        self._last_error = target.error or ("deadline_missed" if missed else None)
        self._persist_state()
        self._publish_diagnostics()

    def _drop_pending_for_tag(self, tag: str) -> None:
        for delivery_id, delivery in list(self.pending_deliveries.items()):
            if delivery.tag == tag:
                del self.pending_deliveries[delivery_id]
                self._async_deadlines.pop(delivery_id, None)
                for key in tuple(self._async_pending):
                    if key[0] == delivery_id:
                        self._async_pending.pop(key)

    def _add_recovery_action(self, notification_msg: str, fault_tag: str) -> None:
        """Compatibility wrapper for older recovery producers."""

        self.upsert_recovery_guidance(notification_msg, notification_msg, fault_tag)

    def upsert_recovery_guidance(
        self, proposal_id: str, notification_msg: str, fault_tag: str
    ) -> None:
        """Insert or replace guidance owned by one recovery proposal."""

        notification = self.active_notification.get(fault_tag)
        if notification is None:
            return
        recovery_messages = notification.setdefault("_recovery_messages", {})
        if isinstance(recovery_messages, list):
            recovery_messages = {
                f"legacy-{index}": str(message)
                for index, message in enumerate(recovery_messages)
            }
            notification["_recovery_messages"] = recovery_messages
        recovery_messages[proposal_id] = notification_msg
        self._refresh_notification_message(notification)
        self._persist_state()
        level = int(notification["level"])
        if level in (1, 2, 3):
            self._queue_delivery(
                tag=fault_tag,
                level=level,
                title=str(notification["title"]),
                message=str(notification["message"]),
                kind="update",
            )

    def remove_recovery_guidance(self, proposal_id: str, fault_tag: str) -> None:
        """Remove guidance when its proposal is completed or withdrawn."""

        notification = self.active_notification.get(fault_tag)
        if notification is None:
            return
        recovery_messages = notification.get("_recovery_messages", {})
        if not isinstance(recovery_messages, dict):
            return
        if recovery_messages.pop(proposal_id, None) is None:
            return
        self._refresh_notification_message(notification)
        self._persist_state()
        level = int(notification["level"])
        if level in (1, 2, 3):
            self._queue_delivery(
                tag=fault_tag, level=level, title=str(notification["title"]),
                message=str(notification["message"]), kind="update",
            )

    def _refresh_notification_message(self, notification: dict[str, Any]) -> None:
        message = notification.get("_base_message", notification["message"])
        recovery_messages = notification.get("_recovery_messages", {})
        items = recovery_messages.values() if isinstance(recovery_messages, dict) else recovery_messages
        recommendations = [str(message), *(str(item) for item in items)]
        if not any(text.strip() for text in recommendations):
            recommendations = [str(notification.get("_default_message", self.localizer.text("notification.open_details")))]
        notification["message"] = self.presentation.body(recommendations, int(notification["level"]))

    def _is_wan_online(self, state: Any) -> bool:
        return str(state).strip().lower() in set(
            self.notification_config["wan_online_states"]
        )

    @contextmanager
    def batch_persistence(self) -> Iterator[None]:
        """Serialize the latest notification state once per diagnostic release turn."""
        if self._writer is None or self._batching_persistence:
            yield
            return
        self._batching_persistence = True
        try:
            yield
        finally:
            self._batching_persistence = False
            if self._persistence_requested:
                self._persistence_requested = False
                self._persist_state()

    def _persist_state(self) -> None:
        if self._batching_persistence:
            self._persistence_requested = True
            return
        snapshot = {
            "version": _STATE_VERSION,
            "active_notifications": self.active_notification,
            "notification_history": self.notification_history,
            "pending_deliveries": [
                delivery.to_dict() for delivery in self.pending_deliveries.values()
            ],
            "counters": self._counters,
            "last_attempt_at": self._last_attempt_at,
            "last_success_at": self._last_success_at,
            "last_result": self._last_result,
            "last_error": self._last_error,
            "operator_action_at": self._operator_action_at,
            "channel_status": self._channel_status,
            "local_annunciator": (
                self.local_annunciator.snapshot()
                if callable(getattr(self.local_annunciator, "snapshot", None))
                else {}
            ),
        }
        try:
            if self._writer is not None:
                self._write_revision += 1
                if not self._writer.enqueue(self._write_owner, self._write_revision, snapshot, self.state_store.save):
                    self._durability_error = "snapshot_admission_rejected"
                    self._durability_error_revision = self._write_revision
                    self._report_persistence(True)
                return
            self.state_store.save(snapshot)
        except Exception as exc:
            self._durability_error = type(exc).__name__
            self._durability_error_revision = self._write_revision
            self._last_result = "state_persistence_failed"
            self._last_error = type(exc).__name__
            self.hass_app.log(
                f"Unable to persist notification state: {type(exc).__name__}", level="ERROR"
            )
            if self.diagnostics_observer is not None:
                self.diagnostics_observer("persistence", True, detail="notification_state", operation="save")
            return
        if self.diagnostics_observer is not None:
            self.diagnostics_observer("persistence", False, detail="notification_state", operation="save")

    def _drain_persistence(self) -> None:
        if self._writer is None:
            return
        result = self._writer.drain(self._write_owner)
        if result is None:
            return
        if result.revision >= self._durability_error_revision:
            self._durability_error = result.error
            self._durability_error_revision = result.revision
        if result.error is None:
            self._durable_revision = result.revision
        self._report_persistence(self._durability_error is not None)

    def _report_persistence(self, failed: bool) -> None:
        if self.diagnostics_observer is not None:
            try:
                self.diagnostics_observer("persistence", failed, detail="notification_state", operation="save")
            except Exception:
                self._durability_error = self._durability_error or "diagnostics_observer_failed"

    def _restore_state(self) -> None:
        try:
            snapshot = self.state_store.load()
            if not snapshot:
                if self.diagnostics_observer is not None:
                    self.diagnostics_observer("persistence", False, detail="notification_state", operation="load")
                return
            if int(snapshot.get("version", -1)) != _STATE_VERSION:
                raise ValueError("Unsupported notification state version")
            self.notification_history = restore_history(
                snapshot.get("notification_history", [])
            )
            active = snapshot.get("active_notifications", {})
            if not isinstance(active, dict):
                raise ValueError("active_notifications must be an object")
            self.active_notification = {
                str(tag): dict(record)
                for tag, record in active.items()
                if isinstance(record, Mapping)
            }
            self.pending_deliveries = {}
            current_services = set(self.mobile_provider.services)
            for record in self.active_notification.values():
                accepted = record.get("_accepted_content_by_service", {})
                record["_accepted_content_by_service"] = {
                    service: signature for service, signature in accepted.items()
                    if service in current_services
                    and isinstance(signature, str)
                    and re.fullmatch(r"[0-9a-f]{64}", signature)
                } if isinstance(accepted, Mapping) else {}
            for raw in snapshot.get("pending_deliveries", []):
                delivery = PendingDelivery.from_dict(dict(raw))
                retained_services = tuple(
                    service
                    for service in delivery.target_services
                    if service in current_services
                )
                delivery.target_services = (
                    retained_services
                    if retained_services
                    else tuple(self.mobile_provider.services)
                )
                self.pending_deliveries[delivery.delivery_id] = delivery
            restored_counters = snapshot.get("counters", {})
            for key in self._counters:
                self._counters[key] = int(restored_counters.get(key, 0))
            self._last_attempt_at = snapshot.get("last_attempt_at")
            self._last_success_at = snapshot.get("last_success_at")
            self._last_result = str(snapshot.get("last_result", "restored"))
            self._last_error = snapshot.get("last_error")
            actions = snapshot.get("operator_action_at", {})
            if isinstance(actions, Mapping):
                self._operator_action_at = {
                    key: float(value) for key, value in actions.items()
                    if key in {"test", "reset"}
                    and isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(value)
                }
            restored_channels = snapshot.get("channel_status", {})
            if isinstance(restored_channels, Mapping):
                for service in self.mobile_provider.services:
                    restored_channel = restored_channels.get(service)
                    if isinstance(restored_channel, Mapping):
                        self._channel_status[service] = {
                            "status": str(
                                restored_channel.get("status", "not_attempted")
                            ),
                            "last_attempt_at": restored_channel.get("last_attempt_at"),
                            "last_error": str(restored_channel.get("last_error", "")),
                            "deadline_missed": restored_channel.get("deadline_missed") is True,
                        }
            restore_local = getattr(self.local_annunciator, "restore", None)
            if callable(restore_local):
                restore_local(dict(snapshot.get("local_annunciator", {})))
        except Exception as exc:
            self.active_notification = {}
            self.pending_deliveries = {}
            self._last_result = "state_restore_failed"
            self._last_error = str(exc)
            self.hass_app.log(
                f"Unable to restore notification state: {exc}", level="ERROR"
            )
            if self.diagnostics_observer is not None:
                self.diagnostics_observer("persistence", True, detail="notification_state", operation="load")
            return
        if self.diagnostics_observer is not None:
            self.diagnostics_observer("persistence", False, detail="notification_state", operation="load")

    def _publish_diagnostics(self) -> None:
        if self.mqtt_entities is None:
            return
        pending_count = len(self.pending_deliveries)
        if pending_count and not self.wan_online:
            state = "queued"
        elif self._last_error or self._durability_error or any(
            channel["status"] == "failed" or channel.get("deadline_missed") is True
            for channel in self._channel_status.values()
        ):
            state = "degraded"
        elif self._last_result == "reset":
            state = "unknown"
        else:
            state = "healthy"
        attributes = {
            "active_count": len(self.active_notification),
            "acknowledged_count": sum(
                1
                for record in self.active_notification.values()
                if record.get("acknowledged")
            ),
            "acknowledged_tags": sorted(
                tag
                for tag, record in self.active_notification.items()
                if record.get("acknowledged")
            ),
            "queued_count": pending_count,
            "accepted_attempts": self._counters["accepted_attempts"],
            "failed_attempts": self._counters["failed_attempts"],
            "deadline_misses": self._counters["deadline_misses"],
            "exhausted_deliveries": self._counters["exhausted_deliveries"],
            "wan_online": self.wan_online,
            "last_attempt_at": self._last_attempt_at,
            "last_success_at": self._last_success_at,
            "last_result": self._last_result,
            "last_error": self._last_error or "",
            "last_reset_at": self._operator_action_at.get("reset"),
            "last_test_request_at": self._operator_action_at.get("test"),
            "channels": self._channel_status,
            "delivery_confirmation": "Home Assistant acceptance only; device delivery is not confirmed",
            "persistence_desired_revision": self._write_revision,
            "persistence_durable_revision": self._durable_revision,
            "persistence_error": self._durability_error or "",
        }
        self.mqtt_entities.publish_sensor_state(
            self.notification_config["diagnostics_sensor_id"],
            state,
            attributes=attributes,
        )
        if self.diagnostics_observer is not None:
            self.diagnostics_observer(
                "delivery", pending_count > 0 and self.wan_online is False,
                detail="wan_queue",
            )
            for service, status in self._channel_status.items():
                if status["status"] in {
                    "failed", "accepted_by_home_assistant"
                }:
                    self.diagnostics_observer(
                        "delivery", status["status"] == "failed" or status.get("deadline_missed") is True,
                        detail=f"target:{service}",
                    )

    # Compatibility helper retained for existing callers/tests.
    def _clear_symptom_msg(self, notification: dict, notification_msg: str) -> None:
        notification["message"] = f" {notification_msg}"
        tag = str(notification.get("data", {}).get("tag", "legacy"))
        level = int(notification.get("level", 3))
        if level in (1, 2, 3):
            self._queue_delivery(
                tag=tag,
                level=level,
                title=str(notification.get("title", self._title(level))),
                message=str(notification["message"]),
                kind="update",
            )
