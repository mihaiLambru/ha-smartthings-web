# SmartThings Web for Home Assistant

A custom integration that controls Samsung robot vacuums through the
[my.smartthings.com](https://my.smartthings.com) web session. It needs no MQTT broker,
no extra container and no SmartThings API plan.

> **Unofficial.** It uses the dashboard's private API. Samsung can change or block it at
> any time, and this use may be against their terms. Use it at your own risk.

## What you get

For each vacuum you choose:

- a vacuum entity with start, pause and return to base
- a battery sensor

State changes arrive live, with a full refresh every 60 seconds.

Developed with a Samsung POWERbot (`POWERBOT_9500_19P`). Other models that report
`samsungce.robotCleanerOperatingState` may work.

## Install

Requires Home Assistant 2026.10 or newer.

On Home Assistant 2026.11 or newer, open **Settings > Marketplace > Add from link**, add
`https://github.com/mihaiLambru/ha-smartthings-web`, then open it and select **Install**.
Home Assistant asks you to connect a GitHub account, which custom repositories need.

On 2026.10 with HACS, add the same link under **Custom repositories** with the type
**Integration**, download it, then restart Home Assistant.

Manually: copy `custom_components/smartthings_web` into the `custom_components` folder of your
Home Assistant configuration, then restart Home Assistant.

## Set up

1. Sign in at [my.smartthings.com](https://my.smartthings.com) and enable
   **Keep me signed in** in its settings.
2. Export the cookies as JSON, for example with the Cookie-Editor browser extension.
3. In Home Assistant, open **Settings > Devices & services > Add integration**, choose
   **SmartThings Web** and paste the cookies.
4. Choose your vacuums.

The integration asks SmartThings to extend the session every 30 minutes. If the session
still ends, Home Assistant asks for new cookies.

## Your cookies

The cookies give access to your SmartThings account. Home Assistant stores them
unencrypted in its configuration, so they are also in your backups. Cookies for other
sites, such as your Samsung account, are dropped. Signing out on the website may end the
session that the integration uses.

## Development

Run `pytest` with `pytest-homeassistant-custom-component` installed (Python 3.14).
See [docs/design.md](docs/design.md) for the design.

## Credits

The dashboard protocol comes from
[smartthings-mqtt-bridge](https://github.com/willyzha/smartthings-mqtt-bridge) by
willyzha. MIT licensed.
