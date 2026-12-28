<p align="center">
  <img src="server/static/icon.svg" alt="Pring logo" width="140">
</p>

<h1 align="center">Pring</h1>

<!-- GIGABYTE GROVE REPOSITORY BADGES START -->
<p align="center">
  <a href="https://github.com/gigabytegrove/pring-location"><img alt="GitHub repository" src="https://img.shields.io/badge/GitHub-Repository-181717?logo=github&logoColor=white"></a>
  <a href="https://github.com/gigabytegrove/pring-location/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/gigabytegrove/pring-location?style=flat&label=Stars&logo=github"></a>
  <a href="https://github.com/gigabytegrove/pring-location/issues"><img alt="Issues" src="https://img.shields.io/badge/Issues-View-555555?logo=github"></a>
  <a href="https://github.com/gigabytegrove/pring-location/releases"><img alt="Releases" src="https://img.shields.io/badge/Releases-View-555555?logo=github"></a>
  <a href="https://paypal.me/gigabytegrove"><img alt="Donate via PayPal" src="https://img.shields.io/badge/Donate-PayPal-0070BA?logo=paypal&logoColor=white"></a>
</p>
<p align="center">
  <a href="https://github.com/gigabytegrove/pring-location">Repository</a> · <a href="https://github.com/gigabytegrove/pring-location/stargazers">Stars</a> · <a href="https://github.com/gigabytegrove/pring-location/issues">Issues</a> · <a href="https://github.com/gigabytegrove/pring-location/releases">Releases</a> · <a href="https://paypal.me/gigabytegrove">Donate via PayPal</a>
</p>
<!-- GIGABYTE GROVE REPOSITORY BADGES END -->

[![Join the Gigabyte Grove Discord](https://img.shields.io/badge/Discord-Join%20Our%20Community-5865F2?style=for-the-badge&logo=discord&logoColor=white)](https://discord.gg/6Nvbc5cjtj)

**Join the Gigabyte Grove community.** Join our [official Discord community](https://discord.gg/6Nvbc5cjtj) to get faster help, connect with other users and developers, suggest features, test upcoming releases, and contribute to the development and continued support of this project.

<p align="center"><strong>Family location sharing on your own server.</strong></p>

Self-hosted family location sharing: a Docker server with a web map, an Android app, and a Home Assistant integration. Locations go from your phones to your server. The one exception is looking up the street address of unnamed stops, which you can turn off.

![The map with one person's last 24 hours](docs/map.png)

![The app: map, activity and settings](docs/phone.png)

(Sample data.)

- **Family icons:** upload a photo, or choose from more than 320 people, animals, food, hobbies and symbols, plus initials. Places have over 100 icons of their own
- **Friends:** invite someone outside the family and choose, person by person, who they see and who sees them
- **Places by search:** find an address or a place by name, or tap the map. Places are grouped by category: doctors, stores, schools and more
- **Follow someone:** open a person and the map moves along with them until you drag it away; the target button starts following again
- **Works offline:** the app opens with no connection and shows the last known positions, saved days and any map area you've looked at
- **Live map** with who is where, how long they have been there, speed, battery and accuracy
- **Last 24 hours** of movement on the map, with a timeline of stops, durations and trips
- **Didn't arrive:** be told when someone isn't at school or work by a set time, with one tap for a sick day
- **On my way:** share a live arrival time, taken from Google Maps while it guides you, and tell everyone when you get there
- **Ring on silent:** an urgent ping at full volume with a message, also for finding a lost phone
- **Check in** with one tap, **messages** to everyone or one person, and **speed alerts** for the people you choose
- **Home screen widget** on Android, and **map and people cards** for Home Assistant dashboards
- **Any moment:** drag the time bar, or pick a date and time, to see where someone was
- **Ping:** a button on every family member's card. It rings a person's phone, fetches a fresh location, and shows when they answer
- **Call for help:** a small SOS button, then one confirmation you hold for two seconds. In the app and in the browser. Sounds an alarm on every other phone, even on silent, until someone reacts
- **Alerts:** know when someone arrives or leaves, when a phone is almost empty, and when one goes silent
- **Texts for help:** if the server can't be reached, one tap opens a text to your family with your position
- **Driving reports:** distance, top speed, hard brakes and fast starts, for each trip
- **Crash detection (experimental)**
- **15-second updates,** changed on the server and applied to phones within moments. Phones that lie still check in once a minute and sleep in between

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
3. Say yes to the questions Android asks, one after another: location, notifications, **Allow all the time**, running in the background, and installing its own updates. That is everything.

The app builds on x86-64 Linux; Google does not publish the Android build tools for ARM Linux.

### Reaching it away from home

Phones need to reach the server wherever they are. Use a VPN such as Tailscale or WireGuard, or an HTTPS reverse proxy. The app refuses plain `http://` for anything except private network addresses.

**NPM Improved or Nginx Proxy Manager.** Add a proxy host:

| Setting | Value |
| --- | --- |
| Domain | `pring.example.com` |
| Scheme, host, port | `http`, the address of the Docker server, `8420` |
| Websockets Support | On. Pings and alarms arrive late without it |
| Cache Assets | Off |
| Access List | Publicly accessible. A password there blocks the phones; Pring has its own sign-in |
| SSL | A certificate, with Force SSL on |

Then open `/manage`, and under **Server** enter `https://pring.example.com` as the address for phones and choose **Save and test**. It tells you if the proxy isn't passing live updates. Last, open the page through that address: in the same section, press the button that offers to trust your proxy. It counts at once, without a restart.

Phones that were connected through a home address switch to the public one by themselves once they can reach it. You can also do it by hand in the app, under **Settings, This phone, Server address**. The app saves the new address only if it leads to the same server. In Home Assistant, use **Reconfigure** on the Pring integration. It has to work from inside your home network too.

## Managing it

Open `http://your-server:8420/manage` for people, phones, tracking, Home Assistant, server status and passwords. It is part of the same container; there is nothing else to install. Only admins who sign in with a password can change settings. In the app, admins find the same settings under **Settings, Server settings**: your password opens them for 30 minutes. Anyone can add a place, but only an admin or the person who added it can change or delete it.

## Keeping strangers out

**Settings, Security** shows admins what still needs doing, every browser that is signed in, and who signed in or tried to.

- **Two-step sign-in.** Turn it on under **Settings, My sign-in** with any authenticator app. Save the recovery codes. Admins should all have it, since they can see everything. The phone app doesn't ask for codes: the phone is the second step.
- **Trust your proxy** under **Server**. Until then every visitor seems to come from the proxy, and sign-ins aren't marked as https-only.
- **Passwords only over https.** Turn it on under **Security** once the https address works. Phones and Home Assistant don't sign in with passwords, so nothing changes for them.
- **Guessing** is stopped after 10 wrong passwords in 5 minutes, and 40 a day from one address. Browsers you've used before still work during an attack. You get a message in Pring about sign-ins from a new browser and about repeated wrong passwords.
- **Browsers are signed out** after 30 days without use, after 90 days in any case, and when the password changes.

Locked out? On the server:

```sh
docker compose exec pring python -m app.rescue password alex       # new password, and every browser signed out
docker compose exec pring python -m app.rescue two-step-off alex   # lost the authenticator and the recovery codes
docker compose exec pring python -m app.rescue reset-access        # allow http again, forget the proxies set in the web page
```

Pring also tells you, in Messages, when your account moves to another phone. Admins hear about a new Home Assistant connection, and when a nightly backup fails.

Refused sign-ins are also in `docker compose logs pring` as `Sign-in refused from <address>`, for tools such as fail2ban. Your router should forward only the proxy's port 443, never 8420.

## Alerts and driving

**Home.** The family has one place with the category Home. Only admins can change it, and it can't be deleted; to move it, give another place that category. Coming home and leaving home is always told within the family, whatever anyone's settings say. After an hour at home the people list just says "Home".

**Together.** When several people arrive or leave together, everyone else gets one alert with all the names, and the people who were along get none about each other. If someone nearby hasn't quite come in yet, the alert waits for them, up to two minutes. Someone whose phone had no signal on the way is added to the alert later, without another sound. Speed and trip alerts work the same way: one per car.

**Who gets which alerts.** An admin decides under **Settings, Who gets which alerts**: pick a person, then who is told when they arrive or leave, travel, check in, run low on battery, go silent, speed or don't arrive. **All other places** covers every place without its own choice, including ones you add later. The admin's choice comes first; within it, everyone can still turn off alerts they don't want. Home stays on for the whole family, and calls for help always reach everyone who can see that person.

**Place suggestions.** Someone who has stopped at the same unnamed spot three times, for ten minutes or more and on at least two days, gets a notification: "You've been here 3 times. Create a place for it in Pring?" Each spot is asked about once, only to that person, and stays under **Places** until they answer. Adults in the family get these, children don't; change it per person under **Settings, Family and friends**, and the number of visits under **Tracking**.

**Markers.** Not every place needs alerts. Stores, restaurants, parks, services, travel and entertainment start as markers: they have a name on the map and show up in **Activity**, but nobody is notified. Switch any place either way with its bell under **Places**, or when you edit it.

**Arrivals and departures.** Within the family these are on for everyone, at every place that isn't a marker. Change it under **Settings, Alerts**, or with the bell next to a place. Everyone chooses for themselves. An arrival is announced after about a minute and a departure after about three, so GPS drift doesn't set them off. **Activity** lists what happened.

**Low battery and silent phones.** You're told when a phone drops to 15%, and when one hasn't reported for an hour or has location turned off. Change both limits under **Settings, Tracking**.

**Texting for help.** Each person saves a mobile number under **Settings, Me**. The help screen then has a button that opens your messaging app with your position filled in, to everyone who saved a number and is allowed to see you. You press Send. Pring doesn't text by itself: Android treats that permission as a scam risk for apps from outside a store.

**Driving reports** are on each person's page. They and top speeds are for family only: friends can't see them, the family doesn't get them about friends, and a friend's phone doesn't collect them. Hard brakes and fast starts come from GPS speed, so they are estimates, and the app can't tell a driver from a passenger. Turn them off under **Settings, Tracking**.

**Crash detection** is on until you turn it off under **Settings, Safety and trips**. It watches for a hard impact followed by a stop while driving. The phone sounds an alarm for 30 seconds, then calls your family for help unless you say you're OK.

**Didn't arrive.** Under **Settings, Alerts**, add who should be where, by when, and on which days. If they aren't there and haven't been that day, the adults in the family are told, and told again once they arrive. For a sick day or vacation, press **Off today** next to the alert, on the person's page, on the notification itself, or use the **Day off** switch in Home Assistant. You can also choose the last day off. It ends by itself, and children can't set it. Times use `TZ` from `.env`.

**Speed alerts** are per person: an admin sets a limit under **Settings, Family and friends**. The adults and that person are told, once per stretch. A phone can't tell a driver from a passenger.

**Trips.** Press **On my way** and choose a place or address. Everyone who can see you gets your arrival time on the map, and is told when you arrive. Friends see the time but not where you're going. The time is an estimate from distance and speed, unless navigation knows better:

- Optional: turn on **Automatic trip mode** under **Settings, Safety and trips**. When Google Maps starts guiding you, trip mode starts by itself with Google's arrival time. Google Maps doesn't tell other apps the destination or the route, so Pring shows the time only.
- Waze often doesn't put its arrival time where other apps can read it. Start with **On my way** in Pring and choose Waze there; Pring then knows the destination and estimates the time.
- Android calls this notification access and warns about it. Pring looks only at the navigation apps listed in `Navigation.kt`, and keeps only the arrival time and distance. If Android blocks it for an app from outside a store, open the app's page in Android settings, tap the three dots, and choose **Allow restricted settings**.

**Ring on silent** is on each person's page. The phone rings at full alarm volume for up to two minutes, with your message on the screen, until someone answers or you stop it. To find your own phone, open your own page in a browser. Friends can't use it. A phone set to total silence, with alarms blocked too, stays quiet.

## Friends and children

Under **Settings, Family and friends**, use **Invite a friend**. You get a link that works once, for 7 days.

Edit anyone there to choose **who sees whom**, one person and one direction at a time. To start with:

- Family sees family.
- A friend sees, and is seen by, only the person who invited them. That includes admins: your friend doesn't show up on another admin's map until someone ticks it.
- Marking someone with **This is a child** hides them from every friend at once, and friends from them.

The server applies this to everything it sends: the map, history, photos, messages, pings and calls for help. **People who can't see someone don't get their calls for help either**, so think twice before hiding family from each other.

Friends don't learn the names of your places. They see that someone has stopped, but not "Home" or "Sam's school", unless you tick **Friends can see this place**. Friends can't add places. Home Assistant sees everyone.

## What works offline

The app's interface is built into the app. The phone keeps its own copy of the data, so without a connection you still get:

- everyone's last known position, and your own live from the phone's GPS
- the past day for each person, refreshed hourly on Wi-Fi, plus other days you have opened
- map areas you have already looked at, at that zoom or closer (up to 300 MB)

Your positions are stored and sent when the connection returns. Pings and calls for help need the server; the app says so when one hasn't been sent and keeps trying calls for help. OpenStreetMap's public map server [doesn't allow downloading whole areas](https://operations.osmfoundation.org/policies/tiles/) for offline use, so the app keeps only what you have viewed.

## Home Assistant

In HACS, add this repository as a custom repository of type **Integration** and install Pring, or copy `custom_components/pring` into your `config/custom_components`. Restart, then add **Pring** under Settings, Devices & services. It asks for the server address and a code from Pring's **Settings, Connect Home Assistant**.

**Dashboard cards.** Edit a dashboard, choose **Add card**, and search for Pring:

- **Pring map:** the live map with your family's icons, places, stacks and arrival times
- **Pring people:** where everyone is, with ping buttons

![Both cards on a dashboard](docs/home-assistant.png)

They come with the integration, so there is nothing else to install. If they don't show up after an update, restart Home Assistant and reload the page. Everything goes through Home Assistant's own address, so the cards also work away from home. In YAML:

```yaml
type: custom:pring-map-card
title: Family
height: 420          # pixels
people: [Sam, Dana]  # leave out for everyone
places: true
layer: hybrid        # street, photo or hybrid; the buttons on the map switch too
follow: true         # keep everyone in view as they move
controls: true       # the buttons on the map
```

**Pring in the sidebar.** The complete Pring page opens inside Home Assistant, with every setting. Sign in there once with your Pring username and password. This needs Home Assistant's own addresses to be set under Settings, System, Network, because Pring lets only those show its pages. Browsers keep the sign-in only when both are on the same domain, such as `ha.example.com` and `pring.example.com`, and both use https. Otherwise the page offers to open Pring in its own tab. To hide it, open the integration's **Configure**.

Your family's icons also appear on Home Assistant's own map.

Each person becomes a device:

| Entity | What it is |
| --- | --- |
| `device_tracker` | Position, for the map, zones and person entities |
| Place, Arrived, Time at place | Where they are, since when, and for how many minutes |
| Speed, Battery, Last update | Last update is off by default |
| Call for help | On while that person's alarm is active |
| Phone reporting | Off when the phone has gone quiet |
| Arrival time, Destination | While they are on the way |
| Ping, Ring on silent | Buttons for their phone |
| Day off | Switch that silences "didn't arrive" alerts for today |

Events: `pring_sos` (`person`, `active`, `reason`, `latitude`, `longitude`; the reason is `help` or `crash`), `pring_alert` (`person`, `kind`: `low_battery`, `quiet`, `back`, `location_off`, `missing`, `there`, `checkin`, `trip`, `trip_end` or `speed`, `value`, `place`), `pring_place_changed` (`person`, `from`, `to`), `pring_ping_answered` (`person`, `from`). `pring_suggestion` (`person`, `suggestion`, `visits`, `latitude`, `longitude`, `address`) comes when someone keeps going back to a spot without a name.

| Action | What it does |
| --- | --- |
| `pring.location_at` | Returns where a person was at a given time |
| `pring.ring`, `pring.send_message` | Reach a phone, one person or everyone |
| `pring.set_alerts`, `pring.who_is_told` | Choose, or look up, who is told what about a person |
| `pring.add_place`, `pring.update_place`, `pring.remove_place` | Manage places |
| `pring.dismiss_suggestion` | Don't suggest that spot again |

Only Home Assistant admins and automations can change places and alerts. The connection itself can do both, so disconnect a Home Assistant you no longer trust under **Settings, Home Assistant**.

For example, only Casey is told when Alex comes and goes:

```yaml
action: pring.set_alerts
data:
  device_id: <Alex>
  about: arrivals
  tell: [<Casey>]
```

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

The actions `pring.ring` (a person and an optional message) and `pring.send_message` (one person, or everyone) reach phones from automations:

```yaml
actions:
  - action: pring.send_message
    data: { message: "The garage door is still open" }
```

## Settings

Tracking settings are under **Settings, Tracking** in the web UI: update interval, a slower interval while staying put, what counts as a stop, history length (30 days by default), units, and the emergency number. Server settings are in `.env`; each is explained in `.env.example`.

**Battery.** Phones report every 15 seconds while they are on the move or in use. To keep that affordable, the app works out how much it really has to do:

| The phone is | What runs | It reports |
| --- | --- | --- |
| On the move | GPS and the processor | Every 15 seconds, or every 5 during a call for help |
| In a pocket or a hand, in one spot for two minutes | Motion sensors, and Wi-Fi twice a minute. No GPS | Every 15 seconds |
| Lying still for a minute | Only the motion sensors. The processor sleeps in between | About once a minute |

- Walking or driving off ends all of that, usually within seconds: the phone's motion chip wakes the app. A buzz or a nudge doesn't start GPS.
- In between, the phone asks Wi-Fi where it is, and starts GPS if that is somewhere else.
- During a call for help, your own or someone else's, the phone stays awake. A phone calling for help also keeps GPS on.
- When the server can't be reached, the phone tries less and less often, and at once when the network changes. Positions are kept and sent later.
- The processor sleeps only on phones that have a motion chip and where **Run in the background** is allowed. If a phone maker holds back the app's clock anyway, Pring notices and keeps that phone's processor on.

To see what it costs, click a phone under **Settings, Family and friends**. It shows the battery use for each version of the app, and what the phone is doing right now. Everything on the phone counts, not only Pring. For still phones to report as often as moving ones, set **When lying still, check in every** to 15 under **Settings, Tracking**.

**Renaming.** Set `PRING_NAME`, then rebuild both the server and the APK. Phones and data carry over.

**Sounds.** Under **Settings, Sounds** in the app, choose a sound for each kind of alert: ping, ring on silent, find my phone, messages, arrivals and trips, warnings, calls for help, and the crash check. Use one of Pring's 12 or any ringtone on the phone. Each phone has its own choices. The four that ring in a loop at alarm volume can't be made silent.

**The "Sharing your location" notification.** Android requires one while an app shares location in the background, and only you can hide it: tap it and turn off the switch at the top. That is permanent, and sharing keeps working. Choosing "Silent" only mutes it. Swiping it away works too, on Android 13 and newer, until the phone restarts or the app updates.

## Know the limits

- A call for help alerts the other connected phones and Home Assistant. **It does not contact emergency services.** The screen offers a button to call them.
- It needs your server and the phone's data connection. If either is down, the app says it has not been sent, keeps trying, and offers a ready-made text to your family. After a suspected crash nobody may be there to send it.
- Crash detection can miss real crashes and react to a dropped phone. Don't rely on it.
- Some phone makers, notably Samsung, Xiaomi and OnePlus, stop background apps despite Android's setting. If updates stop, look for the phone's own battery settings and exempt the app.
- A connected phone can't change server settings without an admin's password.

## Updating and backup

**Coming from a version before 1.6?** The Android app is now called `com.gigabytegrove.pring` instead of `app.pring`. To Android that is a different app, so each phone needs one last install by hand: under **Settings, Family and friends**, click the phone, then **Move to the new app**, and open the link on that phone. Uninstall the old Pring afterwards. Until then the old app keeps working.

```sh
./update.sh
```

This pulls the newest version, rebuilds the app if it changed, and restarts the server. Existing data is upgraded on first start.

**Phones update themselves.** Most releases change only Pring's screens. Each phone hears about them the next time it reports in, downloads them, checks that they are signed with your server's key, and shows them the next time the app opens. There is nothing to tap, and Android's installer isn't involved. A release that also changes the app underneath needs that installer: on Android 12 and newer it runs silently once the app is closed and nobody is calling for help, as long as **Update by itself** was allowed during setup. Older versions show a notification to tap. Turn all of this off under **Settings, Tracking**.

**Force an update.** Under **Settings, Family and friends**, click someone's phone, then **Force update**. The phone starts at once, even with the app open; only a call for help comes first. A phone that is offline gets the request when it's back. The same window says what is in the way: a missing permission, a tap Android wants, or the reason an install failed. **Update by itself** must still be allowed on the phone. Versions before 1.7 still use Android's installer for everything, and wait for Wi-Fi for up to a day. If one stays behind, open `/download/pring.apk` at your server's address in the phone's browser and install it over the old app.

Android accepts an update only if it is signed with the same key, so keep `signing/`.

Google is bringing [developer verification](https://developer.android.com/developer-verification) to all certified Android phones from 2027. Installs and updates from outside a store may then need a one-time setting on each phone, or a free limited-distribution registration of the app.

**Backups.** The server copies its database to `backups/` every night at 3 AM and keeps the last 14. Each copy is checked first, so a damaged one never replaces a good one. Change the hour and the number under **Settings, Tracking**, or make one by hand under **Settings, Backups**. They are on the same disk until you copy them elsewhere: set `PRING_BACKUP_DIR` in `.env` to a folder on another disk or a network share, and `TZ` to your time zone. Backups contain everyone's history and are not encrypted.

To put one back:

```sh
docker compose stop pring
docker compose run --rm pring python -m app.backup restore pring-2026-12-23.db.gz
docker compose up -d pring
```

Also keep a copy of `signing/` (the app's signing key), which is not in the backups. If you lose the key, phones must uninstall the app before they can install a new build.

**Address search** looks around you, closest first. While you type, your server asks [Photon](https://photon.komoot.io), a free service built on OpenStreetMap data. When you press Search it also asks OpenStreetMap's Nominatim, whose [rules](https://operations.osmfoundation.org/policies/nominatim/) allow one search per second and none while typing. Both get the text you typed and your area rounded to about 10 km, never an exact position or a name. The distances are worked out on your server. Answers are remembered for a day. To use your own servers or turn this off, set `PRING_SUGGEST_URL` and `PRING_GEOCODER_URL`.

**Street addresses** for stops at unnamed places use the same service. When someone opens a day, your server sends the position of each unnamed stop, once and without a name. Turn that off under **Settings, Tracking**; then only stops where someone presses **Find address** are sent.

**Maps.** The layers button switches between **Street**, **Satellite** and **Hybrid** (photos with roads and names). All pictures come through your server, which caches them, so map providers never see your family's phones. Streets come from OpenStreetMap, which volunteers draw, so some buildings are missing there. Photos come from the US Geological Survey and the USDA: public domain, free, United States only, and often a few years old. For another country or newer photos, enter a provider's address under **Settings, Maps**. The first look at an area can take some seconds to turn sharp; after that it is stored for `PRING_TILE_CACHE_DAYS`.

## Tests

```sh
tools/check.sh            # everything: server, Android app, Home Assistant, known vulnerabilities
tools/check.sh server     # or just one: server, android, ha, audit
```

It needs only Docker, runs on your own machine, and doesn't touch the running server.

## Security

Found a problem? [Report it privately](https://github.com/gigabytegrove/pring-location/security/advisories/new). [SECURITY.md](SECURITY.md) has the details.

## License

[MIT](LICENSE)

## Third-party parts

Leaflet (BSD-2-Clause), apksig (Apache-2.0), Fluent Emoji (MIT), Phosphor Icons (MIT) and the Fredoka and Nunito typefaces (SIL Open Font License) are included; their licenses are next to the files. Map data © OpenStreetMap contributors.
