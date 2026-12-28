from itertools import cycle
import json
from typing import Any, Generator, List
from unittest.mock import MagicMock, patch

import pytest

from SafetyFunctions import SafetyFunctions
from components.core.mqtt_entity_manager import MqttEntityManager
from components.core.service_dispatcher import ProcessLeaseRegistry
from components.core.snapshot_writer import SnapshotWriter
from safety_lifecycle_support import ControlledExecutor, InlineStorageExecutor
from components.safetycomponents.internal_environmental_hazard.state_store import commissioned_checkpoint, InMemoryInternalEnvironmentStateStore, current_launch_id
from datetime import datetime, timezone


@pytest.fixture
def mocked_hass() -> Generator[Any, Any, None]:
    """Fixture for providing a mocked Hass instance."""
    with patch("appdaemon.plugins.hass.hassapi.Hass") as MockHass:
        mock_hass = MockHass()
        mock_hass.logger = MagicMock()
        mock_hass.get_state = MagicMock(return_value="on")
        mock_hass.set_state = MagicMock()
        mock_hass.call_service = MagicMock()
        mock_hass.call_service.return_value = {"success": True, "result": None}

        def complete_service(_service, **payload):
            response = mock_hass.call_service.return_value
            callback = payload.get("callback")
            if callback is not None:
                callback(response)
            return response

        mock_hass.call_service.side_effect = complete_service
        mock_hass.run_in = MagicMock()
        mock_hass.run_every = MagicMock()
        mock_hass.listen_state = MagicMock()
        mock_hass.render_template = MagicMock(
            side_effect=lambda template, **_kwargs: (
                "Office" if '"office"' in template else "Kitchen"
                if '"kitchen"' in template
                else None
            )
        )
        yield mock_hass


@pytest.fixture
def mocked_hass_app_basic(mocked_hass, app_config_valid):
    """Fixture that initializes SafetyFunctions with mocked Hass and provides state management."""
    with patch.object(
        SafetyFunctions, "log", new_callable=MagicMock
    ) as mock_log_method:
        app_instance = SafetyFunctions(
            mocked_hass,
            "dummy_namespace",
            mocked_hass.logger,
            app_config_valid,
            "mock_config",
            "dummy_app_config",
            "dummy_global_vars",
        )

        mock_behaviors = default_mock_behaviors()
        app_instance.get_state = MagicMock(
            side_effect=lambda entity_id, **kwargs: mock_get_state(
                entity_id, mock_behaviors
            )
        )
        app_instance.set_state = mocked_hass.set_state
        app_instance.call_service = mocked_hass.call_service
        app_instance.run_in = mocked_hass.run_in
        app_instance.run_every = mocked_hass.run_every
        app_instance.listen_state = mocked_hass.listen_state
        install_response_fakes(app_instance, mocked_hass)
        yield app_instance, mocked_hass, mock_log_method


@pytest.fixture
def mocked_hass_app_with_temp_component(mocked_hass, app_config_valid):
    """Fixture that initializes SafetyFunctions with mocked Hass and TemperatureComponent."""
    with patch(
        "components.safetycomponents.temperature.temperature_component.TemperatureComponent"
    ) as MockTemperatureComponent, patch.object(
        SafetyFunctions, "log", new_callable=MagicMock
    ) as mock_log_method:

        app_instance = SafetyFunctions(
            mocked_hass,
            "dummy_namespace",
            mocked_hass.logger,
            app_config_valid,
            "mock_config",
            "dummy_app_config",
            "dummy_global_vars",
        )

        mock_behaviors = default_mock_behaviors()
        app_instance.get_state = MagicMock(
            side_effect=lambda entity_id, **kwargs: mock_get_state(
                entity_id, mock_behaviors
            )
        )

        app_instance.set_state = mocked_hass.set_state
        app_instance.call_service = mocked_hass.call_service
        app_instance.run_in = mocked_hass.run_in
        app_instance.run_every = mocked_hass.run_every
        app_instance.listen_state = mocked_hass.listen_state
        install_response_fakes(app_instance, mocked_hass)

        yield app_instance, mocked_hass, mock_log_method, MockTemperatureComponent, mock_behaviors


def finish_startup_release(app: Any, monkeypatch: Any) -> None:
    """Deliver the driver's bounded continuations in startup integration tests."""
    callbacks = []
    schedule = app._owned_root_timeout

    def capture(channel, callback, delay):
        if channel == "startup_grace_release":
            callbacks.append(callback)
            return None
        return schedule(channel, callback, delay)

    with monkeypatch.context() as patcher:
        patcher.setattr(app, "_owned_root_timeout", capture)
        app._finish_startup_grace()
        while callbacks:
            callbacks.pop(0)()


def install_response_fakes(app_instance: Any, mocked_hass: Any, *, capture_only: bool = False) -> None:
    """Isolate process transport/storage while retaining production queue semantics."""
    if capture_only:
        capture = app_instance.call_service

        def successful_fixture_service(service: str, *, callback=None, **payload: Any) -> dict[str, Any]:
            capture(service, **payload)
            response = {"success": True, "result": None}
            if callback is not None:
                callback(response)
            return response

        app_instance.call_service = successful_fixture_service
    app_instance._service_registry = ProcessLeaseRegistry()
    app_instance._snapshot_executors = {
        namespace: ControlledExecutor() for namespace in ("notification_state", "recovery_state")
    }
    app_instance._snapshot_writers = {
        namespace: SnapshotWriter(executor) for namespace, executor in app_instance._snapshot_executors.items()
    }
    app_instance._snapshot_writers["internal_environment_state"] = SnapshotWriter(InlineStorageExecutor())
    mocked_hass._response_app = app_instance
    app_instance._response_transport = app_instance.call_service
    if "_indoor_initial_checkpoint" not in app_instance.__dict__:
        app_instance._indoor_initial_checkpoint = commissioned_checkpoint("reviewed-fictional-installation", datetime(2026, 11, 16, tzinfo=timezone.utc))
    if "InternalEnvironmentalHazardMonitorComponent" not in app_instance.args.get("user_config", {}).get("safety_components", {}):
        app_instance._indoor_state_store = InMemoryInternalEnvironmentStateStore(app_instance._indoor_initial_checkpoint)
        app_instance._indoor_launch_receipt = current_launch_id() if app_instance._indoor_initial_checkpoint else None


def drain_responses(hass_app: Any, limit: int = 2000) -> None:
    """Drive only response owners and fictional completions to an idle boundary.

    Tests call this before inspecting eventual transport evidence. This never
    advances evaluation timers, retries, wall time or physical postconditions.
    """
    app = hass_app.__dict__.get("_response_app", hass_app)
    broker = app.__dict__.get("service_dispatcher")
    if broker is None:
        return
    for _ in range(limit):
        progressed = False
        for executor in app.__dict__.get("_snapshot_executors", {}).values():
            for index, (future, _function, _arguments) in enumerate(tuple(executor.jobs)):
                if not future.done():
                    executor.finish(index)
                    progressed = True
        notification = app.__dict__.get("notify_man")
        if notification is not None and notification.scope.eligible:
            notification._drain_persistence()
        recovery = app.__dict__.get("reco_man")
        if recovery is not None and recovery.scope.eligible:
            recovery._drain_writes()
        if "indoor_state_owner" in app.__dict__:
            app._drain_indoor_owner()
        mqtt = app.__dict__.get("mqtt_entities")
        projection = mqtt.projections if mqtt is not None else None
        if projection is not None:
            projection.tick()
        transport = app.__dict__.get("_response_transport", app.call_service)
        before = len(getattr(transport, "call_args_list", ()))
        broker.tick()
        progressed = progressed or len(getattr(transport, "call_args_list", ())) != before
        if (not progressed and broker.registry.completion_count == 0 and broker.pending_count == 0
                and (projection is None or not projection.pending and projection.active is None)):
            return


def default_mock_behaviors():
    """Default mock behaviors for sensors."""
    return [
        MockBehavior("sensor.office_temperature", iter(["5", "6", "7", "8", "9"])),
        MockBehavior("sensor.office_temperature_rate", iter(["0", "0", "0", "0", "0"])),
        MockBehavior("sensor.office_humidity", iter(["45", "50"])),
        MockBehavior("sensor.fault_RiskyTemperature", iter([None, None, None])),
        MockBehavior(
            "binary_sensor.example_office_window", iter(["off", "off", "off"])
        ),
        MockBehavior("sensor.kitchen_temperature", iter(["5", "6", "7", "8", "9"])),
        MockBehavior("sensor.kitchen_temperature_rate", iter(["0", "0", "0", "0", "0"])),
        MockBehavior(
            "binary_sensor.example_kitchen_window", iter(["off", "off", "off"])
        ),
        MockBehavior("sensor.example_outdoor_temperature", iter(["1", "1", "1"])),
        MockBehavior("light.warning_light", iter(["on", "on", "on"])),
    ]


class MockBehavior:
    """Class to simulate sensor behavior for testing."""

    def __init__(self, entity_id, generator):
        self.entity_id = entity_id
        self.generator = cycle(generator)

    def get_value(self, called_entity_id):
        if called_entity_id == self.entity_id:
            return next(self.generator, None)
        return None


def mock_get_state(entity_id, mock_behaviors):
    """Simulate get_state based on mock behaviors."""
    for behavior in mock_behaviors:
        value = behavior.get_value(entity_id)
        if value is not None:
            return value
    return None


def update_mocked_get_state(default: List[MockBehavior], test_specyfic: List[MockBehavior]) -> List[MockBehavior]:
    # Create a set of entity_ids already in the default list for quick lookup
    default_entity_ids = {mock.entity_id for mock in default}

    # Iterate over the default list to replace existing mocks with those from test_specyfic
    for idx, default_mock in enumerate(default):
        matching_mock = next((test_mock for test_mock in test_specyfic if test_mock.entity_id == default_mock.entity_id), None)
        if matching_mock:
            default[idx] = matching_mock

    # Add mocks from test_specyfic that are not present in the default list
    for test_mock in test_specyfic:
        if test_mock.entity_id not in default_entity_ids:
            default.append(test_mock)

    return default


def mqtt_topic_for(entity_id: str, topic_kind: str = "state") -> str:
    """Return the default SafetyFunctions MQTT topic for an entity."""
    object_id = MqttEntityManager._slug(entity_id.split(".", 1)[-1])
    return f"safety_component/{topic_kind}/{object_id}"


def mqtt_publish_calls(hass_app: Any, topic: str | None = None) -> list[Any]:
    """Return mqtt.publish service calls, optionally filtered by topic."""
    drain_responses(hass_app)
    calls = [
        call
        for call in hass_app.call_service.call_args_list
        if call.args and call.args[0] == "mqtt/publish"
    ]
    if topic is None:
        return calls
    return [call for call in calls if call.kwargs.get("topic") == topic]


def mqtt_payloads(hass_app: Any, topic: str) -> list[str]:
    """Return MQTT payloads published to a topic."""
    return [call.kwargs["payload"] for call in mqtt_publish_calls(hass_app, topic)]


def mqtt_json_payloads(hass_app: Any, topic: str) -> list[dict[str, Any]]:
    """Return JSON MQTT payloads published to a topic."""
    return [
        json.loads(payload)
        for payload in mqtt_payloads(hass_app, topic)
        if payload
    ]
