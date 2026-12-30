# Changelog

## 0.4.0

- Add read-only Heating Monitoring to Safety Home, with coverage, source age,
  active and retained incidents, and incident-filtered notification history.
- Map boiler and room entities to shared heating signals in installation
  configuration. Diagnostic profiles supervise source quality. Thermal rules
  require reviewed input evidence and equipment policy.
- Preserve active heating alarms and unresolved deadlines through restart and
  reconfiguration. A newer committed clear takes precedence during startup
  import. Clear requires fresh comparable evidence and a matching durable write.
- Bound shared SQLite write contention, post-startup diagnostic release and
  recovery-dispatch admission across reconnects.
- Require explicit external source selection in model 2 configuration. Move
  existing IMGW district codes from `installation.site.teryt_codes` to
  `provider_parameters.ImgwWarningsApiComponent.teryt_codes`.

## 0.3.1

- Add Ruff linting and targeted mypy type checks to backend CI before tests.
- Resolve static-analysis findings and restore a recovery test previously hidden
  by a duplicate test name. The App configuration contract is unchanged.

## 0.3.0

- Introduce configuration model 2 with validated installation bindings and
  packaged system defaults. Existing version 1 `user_config.yml` files must be
  migrated before upgrading; the App does not accept them automatically.
- Add a Safety Home configuration editor for first-run setup, YAML import, and
  schema-guided editing of rooms, openings, detectors, and monitored entities.
- Read location coordinates from Home Assistant at startup and keep private
  entity display names in installation localization files, outside the public
  repository.
- Keep system policy and calibration outside the user-facing editor.

## 0.2.0

- Start the public repository with a clean history that contains no production
  installation configuration.
- Keep `user_config.yml` and generated `app_cfg.yaml` outside version control;
  ship only a safe example configuration.
- Move the published App image to `ghcr.io/arkaqius/safetyfunctions`.

## 0.1.3

- Generate AppDaemon's required latitude, longitude, elevation, and time zone
  from Home Assistant Core configuration before starting the runtime.
- Keep Home Assistant runtime location settings out of the App options and
  installation-owned safety configuration.

## 0.1.2

- Execute the App configuration initializer from the S6 oneshot service's
  `up` command before starting the backend and frontend dependencies.
- Ensure the generated AppDaemon configuration exists before its runtime
  starts.

## 0.1.1

- Register the initialization, backend, and frontend services in the Home
  Assistant base image's S6 `user` bundle so they start with the container.
- Restore first-start creation of the App-specific `user_config.yml`.

## 0.1.0

- Package AppDaemon, SafetyFunctions, and the built Safety Home frontend in one
  Home Assistant App image.
- Add authenticated Ingress and a `mdi:alarm-light` sidebar entry.
- Persist installation configuration and runtime state in the App-specific
  configuration directory.
