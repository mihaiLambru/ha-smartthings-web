# SmartThings Web for Home Assistant: design (approved 2026-12-21)

## Intent
Control a Samsung robot vacuum from Home Assistant through the my.smartthings.com
web session, with no separate container and no MQTT.

## Goals (v0.1)
- Config flow: paste cookies, validate them, choose vacuums from the account.
- One vacuum entity per device (start, pause, return to base) and a battery sensor.
- Live push updates, plus a 60 second poll as a safety net.
- Extend the web session automatically; ask for new cookies (reauth) when it ends.
- Rejected commands surface as errors.

## Added in v0.2
- Suction power, cleaning by room, dust bag and motor filter status, do not disturb,
  double pass and volume.

## Non-goals
- The map image: the dashboard only reports room names, not the drawing.
- Spot cleaning: the command needs map coordinates, so it is not useful without the map.
- Schedules and other device types.

## Approaches considered
- **Direct connection (chosen):** the integration holds the Socket.IO session itself.
- **Through the smartthings-mqtt-bridge container:** less code, but needs an extra
  always-on service with an unauthenticated port, and its API is poll only.

## Decisions
- Only cookies that my.smartthings.com would receive are stored. Samsung account
  cookies in a pasted export are dropped. Cookies are stored unencrypted in the
  config entry, and are never logged.
- The coordinator owns reconnecting: each poll reconnects if needed, and a dropped
  socket requests a refresh.
- Commands use `patch` on `api/device`, like the official dashboard.

## Risks
The dashboard API is private: Samsung can change or block it at any time, and using
it this way may be against their terms.
