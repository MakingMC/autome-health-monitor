# Autome Health Monitor

Home Assistant custom integration for Autome Electronics customer health monitoring.

This integration monitors selected Home Assistant devices and health signals, then pushes compact health updates to the Autome Admin portal.

## Installation With HACS

1. Open HACS in Home Assistant.
2. Go to **Integrations**.
3. Open **Custom repositories**.
4. Add this repository:

```text
https://github.com/MakingMC/autome-health-monitor
```

5. Select **Integration** as the type.
6. Install **Autome Health Monitor**.
7. Restart Home Assistant.

## Setup

1. Go to **Settings** -> **Devices & Services** -> **Add Integration**.
2. Search for **Autome Health Monitor**.
3. Configure the polling interval, heartbeat interval, full sync interval, portal URL, and sync token.

## Default Sync Behavior

- Rebuilds the local health report every 300 seconds.
- Sends a compact heartbeat every 900 seconds when the report has not changed.
- Sends a full snapshot every 7200 seconds, when the report changes, or when a manual full sync is requested.

To force a full sync from Home Assistant, call the `autome_health.force_full_sync` service.

## Release Process

1. Update `custom_components/autome_health/manifest.json`.
2. Commit the change.
3. Tag the release with the same version, for example:

```bash
git tag v1.3.0
git push origin main --tags
```

The release workflow builds `autome_health.zip` and publishes a GitHub Release for HACS.
