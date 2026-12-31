# Tap Electric for Home Assistant

Unofficial Home Assistant integration that surfaces your live Tap Electric
charging sessions (including at public stations) as sensors.

> Community project, not affiliated with or endorsed by Tap Electric. For personal use.

> ⚠️ **100% vibe-coded, no guarantees.** Thrown together for personal use — expect
> rough edges, and use it at your own risk. No warranty, no support promised.

## Install (HACS)
1. HACS → three-dot menu → **Custom repositories**.
2. Add `https://github.com/WCAve/tap_electric_HA`, category **Integration**.
3. Install, then restart Home Assistant.

## Get an access token
The integration connects using an access token for your Tap account:

1. Go to **https://web.tapelectric.app** and sign in (enter the emailed code if asked).
2. Press **F12** → **Console** tab.
   (If it warns about pasting, type `allow pasting` and press Enter first.)
3. Paste this line and press Enter:

   ```js
   (async()=>{const d=await new Promise(r=>{const q=indexedDB.open("firebaseLocalStorageDb");q.onsuccess=()=>r(q.result)});const all=await new Promise(r=>{const q=d.transaction("firebaseLocalStorage","readonly").objectStore("firebaseLocalStorage").getAll();q.onsuccess=()=>r(q.result)});for(const row of all){const v=row.value||row;if(v&&v.stsTokenManager&&v.stsTokenManager.refreshToken){console.log(v.stsTokenManager.refreshToken);return"^ copy the token above";}}return"not found - are you signed in?";})()
   ```
4. Copy the long string it prints.

(Keep that token private — it's access to your account. It's long-lived; the
integration reuses it automatically. If you change your password or sign out
everywhere, repeat these steps for a new one.)

## Set up
1. Settings → Devices & Services → **Add Integration** → **Tap Electric**.
2. Paste the token.

## Entities
One **Tap Electric** device:
- **Charging** (binary sensor)
- **Charging status**, **Session energy** (kWh), **Charging power** (kW),
  **Session cost**, **Price per kWh**, **Charger**, **Operator**, **Location**,
  **Session start**
- **Average / Max power draw this session** (kW) — the average only counts time
  that power was flowing. Also shown per session on the recent sessions card; for
  sessions from before v0.9.0 as far back as Home Assistant's history goes.
- **Preconditioning** (binary), **Last preconditioning**, **Preconditioning today / this week** —
  detects cabin heat/cool: power drawn after a charge has finished and settled.
- **This month / Last month / Lifetime** — **sessions**, **energy** (kWh), **spend** (€)
  and **avg price** (€/kWh) for each period, updated hourly.
- **Recent sessions** — your last 10 sessions, for the card below, updated hourly.
  Its attributes include the address of each charger.

For each charging location you follow, a separate device with:
- **Free sockets** — how many sockets are free, checked every minute. Sockets
  reported *out of service* aren't counted, unless you choose to: some chargers
  report that when nobody is using them. The `free_at_most` attribute always
  includes them. The sensor shows *unknown* if no socket has a usable status.
- **Spot available** — *Yes* if at least one socket is available, *Probably* if none
  is but at least one is reported out of service, *No* if all are occupied. In
  automations these states are `available`, `probably` and `full`. It is *unknown* if
  none is available or out of service and a socket has no usable status. This sensor
  is named after the location, as Android Auto cuts off long names; rename the device
  for a shorter one. The car shows the states as Available, Probably and Full.

## Recent sessions card
The integration comes with a dashboard card listing your latest sessions: where and
when, kWh, cost, price per kWh, and average / max power. There is nothing extra to
install; add a **Manual** card to your dashboard with:

```yaml
type: custom:tap-recent-sessions-card
```

Optional settings:

| Setting | Default | |
|---|---|---|
| `title` | `Recent charging sessions` | Use `""` to hide it |
| `limit` | `10` | Number of sessions to show (10 at most) |
| `entity` | `sensor.tap_electric_recent_sessions` | Only needed if you renamed the sensor |
| `power_entity` | `sensor.tap_electric_charging_power` | The power sensor for the curves, only needed if you renamed it |

Tap a session to see its charging curve: the power from plugging in to unplugging. The
curves come from Home Assistant's own history, so they also work for sessions from before
you installed the card. Once that history is deleted (after 10 days by default), you see
hourly averages instead. How detailed a curve is depends on how often the charger reports.

If the card isn't found right after installing, refresh your browser.

## Options
Integration → **Configure**:
- **Show free sockets at** — pick from the locations where you have charged since
  v1.1.0. This also works for chargers that aren't on the public map, such as at work.
  You can also add a location with **Add service**; that uses the account that is
  already connected.
- **Count out of service as free at** — for locations whose chargers report idle
  sockets as out of service.
- **Poll interval while charging** (default 60s) and **while idle** (default 5 min).
  The integration polls quickly during a session and backs off when nothing is
  happening, so it's light on the API.
- **Preconditioning: minutes idle after charge** (default 15) — how long the car must
  draw no power before the charge counts as finished. Any power drawn after that, until
  you unplug, counts as preconditioning.
- **Preconditioning: minimum power** (default 0.1 kW) — anything below this counts as
  no power. Also used for the average power sensor and to choose the poll interval.
- **Live charging notifications (Android)** — enable and pick one or more
  companion-app devices. While charging you get a single *ongoing*, silently
  self-updating notification (since / speed / kWh / cost / €-per-kWh); it turns
  into a dismissable summary when you unplug. It stays pinned the whole time the
  car is connected and only re-sends on a meaningful change (a kWh step, default
  0.5 kWh, or a state change) to stay well under the companion app's 500/day push
  cap. **Notification update step** tunes that kWh threshold, and **Tap action** sets
  which dashboard opens when you tap the notification.

If your access token is ever revoked (password change, sign-out-everywhere),
Home Assistant prompts you to paste a new one — no need to remove the integration.

## Notes
- Unofficial; relies on app behaviour that can change, so a Tap app update may
  occasionally require an update here.
- The only value tied to your account is the access token you paste at setup — it
  stays in your Home Assistant config. Other identifiers in the code are public,
  app-level values, not personal secrets.

## License
MIT — see [LICENSE](LICENSE). Provided as-is, without warranty of any kind.
