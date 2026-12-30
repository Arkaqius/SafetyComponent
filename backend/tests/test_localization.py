"""Tests for localized presentation metadata and stable backend contracts."""

from string import Formatter

import pytest
from pydantic import ValidationError

from components.core.localization import Localizer, LocalizationSettings, _TRANSLATIONS


def test_all_languages_implement_the_same_translation_contract() -> None:
    assert set(_TRANSLATIONS) == {"en", "pl", "de"}
    assert set(_TRANSLATIONS["pl"]) == set(_TRANSLATIONS["en"])
    assert set(_TRANSLATIONS["de"]) == set(_TRANSLATIONS["en"])


def test_heating_diagnostic_labels_preserve_translation_placeholders() -> None:
    """Keep heating phase, diagnosis and recovery messages usable in each language."""
    messages = _TRANSLATIONS["en"]
    keys = [key for key in messages if key.startswith("heating.")]
    assert {"heating.phase.unknown", "heating.recovery.measurement"}.issubset(keys)
    formatter = Formatter()
    for key in keys:
        expected = {field for _, field, _, _ in formatter.parse(messages[key]) if field}
        for language in ("en", "pl", "de"):
            message = _TRANSLATIONS[language][key]
            assert message.strip()
            fields = {field for _, field, _, _ in formatter.parse(message) if field}
            assert fields == expected, (language, key)


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", "No active faults"),
        ("pl", "Brak aktywnych usterek"),
        ("de", "Keine aktiven Fehler"),
    ],
)
def test_system_state_labels_are_available_in_every_language(
    language: str, expected: str
) -> None:
    localizer = Localizer({"language": language})

    assert localizer.language == language
    assert (
        localizer.state_label("sensor.safetysystem_state", "no_faults")
        == expected
    )


def test_german_localization_covers_notifications_and_dynamic_entities() -> None:
    localizer = Localizer({"language": "de"})

    assert localizer.text("notification.active", fault="Übertemperatur") == (
        "Übertemperatur erfordert Ihre Aufmerksamkeit."
    )
    assert localizer.text(
        "entity.temperature_low_threshold", location="Büro"
    ) == "Untere Temperaturgrenze – Büro"
    assert localizer.text("recovery.close_windows", location="Büro") == (
        "Bitte schließen Sie die Fenster in Büro."
    )


def test_entity_monitor_presentation_is_localized() -> None:
    localizer = Localizer({"language": "de"})

    assert localizer.entity_name(
        "sensor.entity_monitor_summary", "fallback"
    ) == "Überwachte Entitäten"
    assert (
        localizer.state_label("sensor.entity_health_office", "stale")
        == "Veraltete Daten"
    )
    assert localizer.text("fault.entity_health", entity="Büro") == (
        "Entitätsproblem: Büro"
    )


@pytest.mark.parametrize("language", ["en", "pl", "de"])
def test_functional_safety_diagnostics_are_localized(language: str) -> None:
    localizer = Localizer({"language": language})

    for entity_id, state in (
        ("sensor.safety_evaluation_progress", "unknown"),
        ("sensor.safety_detector_tests", "attention"),
    ):
        assert localizer.entity_name(entity_id, "fallback") != "fallback"
        assert localizer.state_label(entity_id, state)


@pytest.mark.parametrize(
    ("language", "entity_name", "queued_label", "ack_label"),
    [
        ("en", "Notification delivery health", "Queued", "Acknowledge"),
        (
            "pl",
            "Stan dostarczania powiadomie\u0144",
            "Oczekuje w kolejce",
            "Potwierd\u017a",
        ),
        (
            "de",
            "Status der Benachrichtigungszustellung",
            "In Warteschlange",
            "Best\u00e4tigen",
        ),
    ],
)
def test_notification_delivery_presentation_is_localized(
    language: str, entity_name: str, queued_label: str, ack_label: str
) -> None:
    localizer = Localizer({"language": language})

    assert (
        localizer.entity_name("sensor.notification_delivery_health", "fallback")
        == entity_name
    )
    assert (
        localizer.state_label("sensor.notification_delivery_health", "queued")
        == queued_label
    )
    assert localizer.text("notification.action.ack") == ack_label


def test_unknown_text_key_falls_back_to_key() -> None:
    assert Localizer({"language": "de"}).text("missing.key") == "missing.key"


@pytest.mark.parametrize(
    ("language", "provider_name", "parameter_label", "coverage_label"),
    [
        ("en", "IMGW warnings", "TERYT district codes", "No current warnings in the configured coverage"),
        ("pl", "Ostrzeżenia IMGW", "Kody powiatów TERYT", "Brak aktualnych ostrzeżeń w skonfigurowanym zakresie"),
        ("de", "IMGW-Warnungen", "TERYT-Kreiskennungen", "Keine aktuellen Warnungen im konfigurierten Bereich"),
    ],
)
def test_external_provider_operator_labels_are_translated(
    language: str, provider_name: str, parameter_label: str, coverage_label: str
) -> None:
    """A healthy empty warning feed has a distinct, translated coverage meaning."""
    localizer = Localizer({"language": language})
    assert localizer.text("provider.ImgwWarningsApiComponent.name") == provider_name
    assert localizer.text("provider.parameter.teryt_codes.label") == parameter_label
    assert localizer.text("provider.coverage.no_current_warnings") == coverage_label
    assert provider_name in localizer.text("entity.external_provider", provider=provider_name)
    assert localizer.text("provider.coverage.not_configured") != coverage_label
    assert localizer.text("provider.coverage.unavailable") != coverage_label


def test_external_provider_translation_placeholders_and_labels_match() -> None:
    """All provider labels exist in each language with compatible formatting fields."""
    keys = {key for key in _TRANSLATIONS["en"] if key.startswith("provider.")}
    keys.add("entity.external_provider")
    assert {
        f"provider.coverage.{status}"
        for status in ("not_configured", "unsupported", "awaiting_evidence", "unavailable", "no_current_warnings", "available")
    }.issubset(keys)
    assert {
        f"provider.health.{status}"
        for status in ("ok", "stale", "unavailable", "schema_error")
    }.issubset(keys)
    formatter = Formatter()
    for key in keys:
        expected_fields = {
            field for _, field, _, _ in formatter.parse(_TRANSLATIONS["en"][key])
            if field is not None
        }
        for language in ("en", "pl", "de"):
            text = _TRANSLATIONS[language][key]
            assert text.strip()
            assert {field for _, field, _, _ in formatter.parse(text) if field is not None} == expected_fields


def test_private_entity_names_override_packaged_names_without_changing_ids(tmp_path) -> None:
    (tmp_path / "pl.yml").write_text(
        "entity_name.sensor.safety_app_health: Prywatna nazwa\n",
        encoding="utf-8",
    )
    localizer = Localizer({"language": "pl"}, private_locales_dir=tmp_path)

    assert localizer.entity_name("sensor.safety_app_health", "fallback") == "Prywatna nazwa"
    assert localizer.entity_name("sensor.safetysystem_state", "fallback") == "Stan systemu bezpieczeństwa"


@pytest.mark.parametrize("source", ["wrong: Name\n", "entity_name.sensor.test: ''\n", "- invalid\n"])
def test_private_locale_rejects_unknown_or_empty_entries(tmp_path, source: str) -> None:
    (tmp_path / "pl.yml").write_text(source, encoding="utf-8")
    with pytest.raises(ValueError, match="private"):
        Localizer({"language": "pl"}, private_locales_dir=tmp_path)


@pytest.mark.parametrize(
    "settings",
    [
        {"language": "fr"},
        {"entity_names": {"": "Name"}},
        {"entity_names": {"sensor.test": "  "}},
    ],
)
def test_invalid_localization_settings_are_rejected(settings: dict) -> None:
    with pytest.raises(ValidationError):
        LocalizationSettings.model_validate(settings)


def test_external_selection_and_synthetic_runtime_labels_have_locale_parity():
    keys = {
        "entity.external_source_selection", "entity.external_hazard_test",
        "provider.GermanyDummyWarningsApiComponent.name", "provider.synthetic.label",
        "provider.selection.disabled", "provider.selection.component_disabled",
        "provider.selection.unknown", "provider.selection.test", "provider.retained.label",
        "provider.parameter.region_code.label", "provider.parameter.region_code.help",
        "provider.parameter.scenario.label", "provider.parameter.scenario.help",
    }
    for language in ("en", "pl", "de"):
        assert keys.issubset(_TRANSLATIONS[language])
        assert all(_TRANSLATIONS[language][key].strip() for key in keys)
