# Pring

Self-hosted family location sharing: a Docker server with a web map, an Android app, and a Home Assistant integration. Locations go from your phones to your server and nowhere else.

![The map with one person's last 24 hours](docs/map.png)

![The map on a phone, and the icon picker](docs/phone.png)

(Sample data.)

- **Family icons:** everyone picks a face or an animal and a color, and places get icons too
- **Live map** with who is where, how long they have been there, speed, battery and accuracy
- **Last 24 hours** of movement on the map, with a timeline of stops, durations and trips
- **Any moment:** drag the time bar, or pick a date and time, to see where someone was
- **Ping:** a button on every family member's card. It rings a person's phone, fetches a fresh location, and shows when they answer
- **Call for help:** one button, one confirmation, in the app and in the browser. Sounds an alarm on every other phone, even on silent, until someone reacts
- **15-second updates,** changed on the server and applied to phones within moments

## Install

```sh
git clone https://github.com/gigabytegrove/pring-location && cd pring-location
cp .env.example .env                       # set PRING_PUBLIC_URL to the address phones will use
docker compose run --rm --build apk        # builds and signs the Android app into ./apk
docker compose up -d --build pring
docker compose logs pring                  # shows the setup code
```

Open `http://your-server:8420`, enter the setup code, and create your admin account. Then in **Settings**:

1. **Add a person** for each family member.
2. **Connect phone** shows a QR code. Scan it with the phone's camera: the page it opens installs the app and connects it.
3. In the app, allow the five items it lists. Location must be **Allow all the time**.

The app builds on x86-64 Linux; Google does not publish the Android build tools for ARM Linux.

### Reaching it away from home

Phones need to reach the server wherever they are. Use a VPN such as Tailscale or WireGuard, or an HTTPS reverse proxy. The app refuses plain `http://` for anything except private network addresses.

For a reverse proxy, set `PRING_PUBLIC_URL=https://pring.example.com` and put the proxy's address in `PRING_TRUSTED_PROXIES`. WebSockets must be enabled (in Nginx Proxy Manager, the **Websockets Support** switch).

## Home Assistant

In HACS, add this repository as a custom repository of type **Integration** and install Pring, or copy `custom_components/pring` into your `config/custom_components`. Restart, then add **Pring** under Settings, Devices & services. It asks for the server address and a code from Pring's **Settings, Connect Home Assistant**.

HACS can only read this repository if it is public or your HACS GitHub account can access it. Otherwise, copy the folder.

Each person becomes a device:

| Entity | What it is |
| --- | --- |
| `device_tracker` | Position, for the map, zones and person entities |
| Place, Arrived, Time at place | Where they are, since when, and for how many minutes |
| Speed, Battery, Last update | Last update is off by default |
| Call for help | On while that person's alarm is active |
| Phone reporting | Off when the phone has gone quiet |
| Ping | Button that rings their phone |

Events: `pring_sos` (`person`, `active`, `latitude`, `longitude`), `pring_place_changed` (`person`, `from`, `to`), `pring_ping_answered` (`person`, `from`). The action `pring.location_at` returns where a person was at a given time.

```yaml
automation:
  - alias: Turn on every light when someone calls for help
    triggers:
      - trigger: event
        event_type: pring_sos
        event_data: { active: true }
    actions:
      - action: light.turn_on
        target: { entity_id: all }
```

## Settings

Tracking settings are under **Settings, Tracking** in the web UI: update interval, a slower interval while staying put, what counts as a stop, history length (30 days by default), units, and the emergency number. Server settings are in `.env`; each is explained in `.env.example`.

**Battery.** GPS every 15 seconds is hard on a phone's battery. Raising "When staying put, send every" to 60 helps most, because phones sit still most of the day.

**Renaming.** Set `PRING_NAME`, then rebuild both the server and the APK. Phones and data carry over.

## Know the limits

- A call for help alerts the other connected phones and Home Assistant. **It does not contact emergency services.** The screen offers a button to call them.
- It needs your server and the phone's data connection. If either is down, the app says it has not been sent and keeps trying.
- Some phone makers, notably Samsung, Xiaomi and OnePlus, stop background apps despite Android's setting. If updates stop, look for the phone's own battery settings and exempt the app.
- A connected phone can never change server settings, even an admin's phone. Use a browser.

## Updating and backup

```sh
git pull
docker compose run --rm --build apk && docker compose up -d --build pring
```

Existing data is upgraded on first start. Phones update by opening `https://your-server/download/pring.apk`. Raise `versionCode` in `android/app/build.gradle.kts` when you change the app.

Back up `data/` (everything) and `signing/` (the app's signing key), with the server stopped. If you lose the key, phones must uninstall the app before they can install a new build.

Map images come from OpenStreetMap through your server, which caches them. For heavy use, point `PRING_TILE_URL` at another provider.

## Tests

```sh
# Server
docker build -t pring:local server && docker run --rm -v "$PWD/server/tests:/srv/tests:ro" pring:local \
  sh -c "pip install -q pytest && python -m pytest -q -p no:cacheprovider tests"
# Android app: tests and lint
docker compose run --rm --build apk test
# Home Assistant integration
docker run --rm -v "$PWD:/w" -w /w python:3.13 \
  sh -c "pip install -q pytest-homeassistant-custom-component && python -m pytest -q -c tests/ha/pytest.ini tests/ha"
```

## Third-party parts

Leaflet (BSD-2-Clause) and the Fredoka and Nunito typefaces (SIL Open Font License) are included; their licenses are next to the files. Map data © OpenStreetMap contributors.
