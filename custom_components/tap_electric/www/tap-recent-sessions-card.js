/*
 * Tap Electric - Recent Sessions Card
 * A self-contained Lovelace custom card. No build step, no dependencies.
 *
 * This file is served and auto-registered by the Tap Electric integration,
 * so there is nothing to install manually. Just add a card:
 *
 *   type: custom:tap-recent-sessions-card
 *
 * Config:
 *   type:    custom:tap-recent-sessions-card   (required)
 *   entity:  sensor.tap_electric_recent_sessions   (optional, this is the default)
 *   title:   Recent charging sessions            (optional)
 *   limit:   10                                   (optional, max rows to show)
 *   power_entity: sensor.tap_electric_charging_power  (optional, for the curves)
 *
 * Tap a session to see its charging curve, read from Home Assistant's own history.
 */

const CARD_VERSION = "1.1.0b6";
const MIN_KW = 0.1; // less than this doesn't count towards the average
const MAX_GAP = 600; // seconds without a reading before the curve is interrupted

/** Turn recorded states into [{from, to, kw}], each reading lasting until the next. */
function curveFromHistory(states, start, end) {
  const curve = [];
  states.forEach((state, i) => {
    // The state at the very start is from before this session.
    if (state.lu <= start || state.lu >= end) return;
    const to = i + 1 < states.length ? Math.min(states[i + 1].lu, end) : end;
    const last = curve[curve.length - 1];
    if (state.s !== "" && isFinite(state.s)) {
      curve.push({ from: state.lu, to, kw: Number(state.s) });
    } else if (last && last.to === state.lu && to - state.lu <= MAX_GAP) {
      last.to = to; // e.g. a Home Assistant restart
    }
  });
  return curve;
}

/** The same from hourly averages, which are kept after the history is purged. */
function curveFromStatistics(rows, start, end) {
  return rows
    .filter((row) => row.mean != null)
    .map((row) => ({
      from: Math.max(row.start / 1000, start),
      to: Math.min(row.end / 1000, end),
      kw: row.mean,
    }))
    .filter((part) => part.to > part.from);
}

/** Average while drawing power, and the maximum. */
function curvePower(curve) {
  let kwh = 0, hours = 0, max = 0;
  for (const { from, to, kw } of curve) {
    max = Math.max(max, kw);
    if (kw < MIN_KW) continue;
    kwh += (kw * (to - from)) / 3600;
    hours += (to - from) / 3600;
  }
  return { avg: hours ? kwh / hours : 0, max };
}

/** Round axis values from 0 up to at least `max`, in at most four steps. */
function powerTicks(max) {
  const top = Math.max(max, 1);
  const step = [0.5, 1, 2, 5, 10, 20, 50, 100, 200].find((v) => top / v <= 4) || 500;
  return Array.from({ length: Math.ceil(top / step) + 1 }, (_, i) => i * step);
}

/** Round local times between start and end, at most five. */
function timeTicks(start, end) {
  const step = [2, 5, 10, 15, 30, 60, 120, 180, 240, 360, 720, 1440]
    .map((minutes) => minutes * 60)
    .find((v) => (end - start) / v <= 5) || Math.ceil((end - start) / 5 / 86400) * 86400;
  const midnight = new Date(start * 1000).setHours(0, 0, 0, 0) / 1000;
  const ticks = [];
  for (let t = midnight; t < end; t += step) if (t >= start) ticks.push(t);
  return ticks;
}

class TapRecentSessionsCard extends HTMLElement {
  static getStubConfig() {
    return { entity: "sensor.tap_electric_recent_sessions", title: "Recent charging sessions" };
  }

  setConfig(config) {
    if (!config) throw new Error("Invalid configuration");
    this._config = {
      entity: config.entity || "sensor.tap_electric_recent_sessions",
      title: config.title !== undefined ? config.title : "Recent charging sessions",
      limit: config.limit || 10,
      power_entity: config.power_entity || "sensor.tap_electric_charging_power",
    };
    this._curves = new Map(); // by session id
    this._open = this._open || null; // id of the unfolded session
    this._lastKey = null;
    this._built = false;
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    const n = this._sessions ? this._sessions.length : 3;
    return 1 + Math.min(n, this._config ? this._config.limit : 10);
  }

  _fmtDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return iso;
    const lang = (this._hass && this._hass.locale && this._hass.locale.language) || "en";
    try {
      return new Intl.DateTimeFormat(lang, {
        day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
      }).format(d);
    } catch (e) {
      return d.toLocaleString();
    }
  }

  _eur(v) {
    const n = Number(v) || 0;
    return "€" + n.toFixed(2);
  }

  _render() {
    if (!this._hass || !this._config) return;
    const stateObj = this._hass.states[this._config.entity];

    if (!stateObj) {
      this._shell();
      this._body.innerHTML =
        `<div class="empty">Entity <code>${this._config.entity}</code> not found.</div>`;
      return;
    }

    let sessions = (stateObj.attributes && stateObj.attributes.sessions) || [];
    if (!Array.isArray(sessions)) sessions = [];
    sessions = sessions.slice(0, this._config.limit);
    this._sessions = sessions;
    this._loadCurves();

    // Skip DOM churn if nothing changed.
    const curves = sessions.map((s) => (this._curves.get(s.id) || {}).version || 0);
    const key = JSON.stringify([sessions, this._config.title, this._open, curves]);
    if (this._built && key === this._lastKey) return;
    this._lastKey = key;

    this._shell();

    if (!sessions.length) {
      this._body.innerHTML = `<div class="empty">No sessions yet.</div>`;
      return;
    }

    const rows = sessions.map((s) => {
      const loc = s.address || s.city || s.operator || "Unknown location";
      const subParts = [];
      if (s.address && s.city) subParts.push(s.city);
      if (s.operator) subParts.push(s.operator);
      const sub = [this._fmtDate(s.start), subParts.join(" · ")].filter(Boolean).join(" · ");
      const kwh = (Number(s.kwh) || 0).toFixed(1);
      const cost = this._eur(s.cost);
      const price = (Number(s.cost_per_kwh) || 0).toFixed(3);
      const entry = this._curves.get(s.id) || {};
      const measured = s.max_kw ? { avg: Number(s.avg_kw), max: Number(s.max_kw) } : entry.power;
      const power = measured && measured.max
        ? `<div class="sub">avg ${measured.avg.toFixed(1)} kW · max ${measured.max.toFixed(1)} kW</div>`
        : "";
      const open = s.id === this._open;
      const live = s.ongoing
        ? `<span class="live" title="Charging now"></span>`
        : "";
      return `
        <div class="session">
        <div class="row" role="button" tabindex="0" aria-expanded="${open}" data-id="${this._esc(s.id)}">
          <div class="icon"><ha-icon icon="mdi:ev-station"></ha-icon></div>
          <div class="main">
            <div class="loc">${live}${this._esc(loc)}</div>
            <div class="sub">${this._esc(sub)}</div>
            ${power}
          </div>
          <div class="nums">
            <div class="energy">${kwh} kWh</div>
            <div class="cost">${cost}</div>
            <div class="price">€${price}/kWh</div>
          </div>
        </div>
        ${open ? this._curveHtml(s, entry) : ""}
        </div>`;
    });

    const focused = this._body.querySelector(":focus");
    this._body.innerHTML = rows.join("");
    if (focused) {
      const target = [...this._body.querySelectorAll(".row, .plot")]
        .find((el) => el.dataset.id === focused.dataset.id);
      if (target) target.focus({ preventScroll: true });
    }
  }

  _toggle(id) {
    this._open = this._open === id ? null : id;
    const entry = this._curves.get(id);
    if (entry && entry.error) this._curves.delete(id); // try again
    this._render();
  }

  /** Load what is needed: the unfolded session, and sessions without a known power. */
  _loadCurves() {
    const power = this._hass.states[this._config.power_entity];
    for (const s of this._sessions) {
      const open = s.id === this._open;
      if (!s.id || !s.start || !(open || !s.max_kw)) continue;
      // A running session gets new readings; a finished one changes only when it ends.
      const stamp = s.end || (open && power ? power.last_updated : "running");
      const entry = this._curves.get(s.id);
      if (!entry || entry.stamp !== stamp) this._loadCurve(s, stamp, entry);
    }
  }

  async _loadCurve(s, stamp, previous) {
    const entry = { ...previous, stamp };
    this._curves.set(s.id, entry);
    const start = Date.parse(s.start) / 1000;
    const end = s.end ? Date.parse(s.end) / 1000 : Date.now() / 1000;
    const id = this._config.power_entity;
    const period = {
      start_time: new Date(start * 1000).toISOString(),
      end_time: new Date(end * 1000).toISOString(),
    };
    try {
      const history = await this._hass.callWS({
        type: "history/history_during_period",
        ...period,
        entity_ids: [id],
        minimal_response: true,
        no_attributes: true,
        significant_changes_only: false,
      });
      let curve = curveFromHistory(history[id] || [], start, end);
      let hourly = false;
      if (!curve.length) {
        const statistics = await this._hass.callWS({
          type: "recorder/statistics_during_period",
          ...period,
          // Also the hour in which the session started.
          start_time: new Date(Math.floor(start / 3600) * 3600000).toISOString(),
          statistic_ids: [id],
          period: "hour",
          types: ["mean"],
          units: { power: "kW" },
        });
        curve = curveFromStatistics(statistics[id] || [], start, end);
        hourly = curve.length > 0;
      }
      Object.assign(entry, { curve, hourly, start, end, error: false });
      // Hourly averages say nothing about the maximum.
      entry.power = curve.length && !hourly ? curvePower(curve) : null;
    } catch (err) {
      console.warn("tap-recent-sessions-card: could not load a charging curve", err);
      entry.error = !entry.curve;
    }
    entry.version = (entry.version || 0) + 1;
    // Skip the result if a newer request for this session is under way.
    if (this._curves.get(s.id) === entry) this._render();
  }

  _fmtTime(seconds) {
    const lang = (this._hass && this._hass.locale && this._hass.locale.language) || "en";
    const options = { hour: "numeric", minute: "2-digit" };
    try {
      return new Intl.DateTimeFormat(lang, options).format(new Date(seconds * 1000));
    } catch (e) {
      return new Date(seconds * 1000).toLocaleTimeString();
    }
  }

  _curveHtml(s, entry) {
    const note = (text) => `<div class="curve note">${text}</div>`;
    if (entry.error) return note("Couldn't load the charging curve. Tap the session to close it, then try again.");
    if (!entry.curve) return note("Loading…");
    const { curve, start, end } = entry;
    if (!curve.length) return note("No power readings were recorded for this session.");

    const yTicks = powerTicks(curvePower(curve).max);
    const top = yTicks[yTicks.length - 1];
    const left = (t) => ((t - start) / (end - start)) * 100;
    const y = (kw) => 100 - (kw / top) * 100;
    const n = (v) => Number(v.toFixed(2));

    let line = "", area = "";
    curve.forEach((part, i) => {
      const from = n(left(part.from)), to = n(left(part.to)), at = n(y(part.kw));
      const joined = i > 0 && curve[i - 1].to === part.from;
      line += joined ? `V${at}H${to}` : `M${from} ${at}H${to}`;
      area += `M${from} 100V${at}H${to}V100Z`;
    });
    return `
      <div class="curve">
        <div class="unit">kW${entry.hourly ? " · hourly averages" : ""}</div>
        <div class="plot" tabindex="0" role="img"
          aria-label="Charging power over time. Use the arrow keys to read values.">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            ${yTicks.map((v) => `<path class="grid" d="M0 ${n(y(v))}H100"/>`).join("")}
            <path class="area" d="${area}"/>
            <path class="line" d="${line}"/>
          </svg>
          ${yTicks.map((v) => `<span class="y" style="top:${n(y(v))}%">${v}</span>`).join("")}
          ${timeTicks(start, end).filter((t) => left(t) <= 94).map((t) =>
            `<span class="x" style="left:${n(left(t))}%">${this._esc(this._fmtTime(t))}</span>`).join("")}
          <div class="cross" hidden></div>
          <div class="tip" aria-live="polite" hidden><b></b> <span></span></div>
        </div>
      </div>`;
  }

  /** Show the reading at this position (0 to 1), or the nearest one. */
  _showReading(position) {
    const entry = this._curves.get(this._open);
    const plot = this._body.querySelector(".plot");
    if (!plot || !entry || !entry.curve) return;
    const { curve, start, end } = entry;
    const time = start + Math.min(Math.max(position, 0), 1) * (end - start);
    const distance = (part) => Math.max(part.from - time, time - part.to, 0);
    this._reading = curve.reduce((best, part, i) =>
      distance(part) < distance(curve[best]) ? i : best, 0);
    const part = curve[this._reading];
    const at = Math.min(Math.max(time, part.from), part.to);
    this._mark(plot, part, ((at - start) / (end - start)) * 100, at);
  }

  _stepReading(step) {
    const entry = this._curves.get(this._open);
    const plot = this._body.querySelector(".plot");
    if (!plot || !entry || !entry.curve || !entry.curve.length) return;
    const last = entry.curve.length - 1;
    const next = this._reading == null ? (step > 0 ? 0 : last) : this._reading + step;
    this._reading = Math.min(Math.max(next, 0), last);
    const part = entry.curve[this._reading];
    this._mark(plot, part, ((part.from - entry.start) / (entry.end - entry.start)) * 100, part.from);
  }

  _mark(plot, part, left, time) {
    const cross = plot.querySelector(".cross");
    const tip = plot.querySelector(".tip");
    cross.style.left = tip.style.left = `${left}%`;
    tip.style.transform = `translateX(-${left}%)`; // stays inside the plot
    tip.querySelector("b").textContent = `${part.kw.toFixed(1)} kW`;
    tip.querySelector("span").textContent = this._fmtTime(time);
    cross.hidden = tip.hidden = false;
  }

  _hideReading() {
    this._reading = null;
    this._body.querySelectorAll(".cross, .tip").forEach((el) => { el.hidden = true; });
  }

  _listen() {
    const body = this._body;
    const row = (ev) => ev.target.closest(".row");
    const point = (ev) => {
      const plot = ev.target.closest(".plot");
      if (!plot) return;
      const box = plot.getBoundingClientRect();
      if (box.width) this._showReading((ev.clientX - box.left) / box.width);
    };
    body.addEventListener("click", (ev) => { if (row(ev)) this._toggle(row(ev).dataset.id); });
    body.addEventListener("keydown", (ev) => {
      if (row(ev) && (ev.key === "Enter" || ev.key === " ")) {
        ev.preventDefault();
        this._toggle(row(ev).dataset.id);
      } else if (ev.target.closest(".plot") && (ev.key === "ArrowLeft" || ev.key === "ArrowRight")) {
        ev.preventDefault();
        this._stepReading(ev.key === "ArrowRight" ? 1 : -1);
      }
    });
    body.addEventListener("pointerdown", point);
    body.addEventListener("pointermove", point);
    body.addEventListener("pointerout", (ev) => {
      // On a touch screen the value stays visible after lifting your finger.
      const plot = ev.target.closest(".plot");
      if (plot && ev.pointerType !== "touch" && !plot.contains(ev.relatedTarget)) this._hideReading();
    });
    body.addEventListener("focusout", (ev) => { if (ev.target.closest(".plot")) this._hideReading(); });
  }

  _esc(str) {
    return String(str == null ? "" : str).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
  }

  _shell() {
    if (this._built) {
      const h = this.querySelector(".card-title");
      if (h) h.textContent = this._config.title || "";
      if (h) h.style.display = this._config.title ? "" : "none";
      return;
    }
    this.innerHTML = `
      <ha-card>
        <style>
          .card-title {
            font-size: 1.25rem;
            font-weight: 500;
            padding: 16px 16px 4px;
            color: var(--primary-text-color);
          }
          .list { padding: 8px 4px 8px; }
          .row {
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 10px 14px;
            border-radius: 12px;
            cursor: pointer;
          }
          .row:focus-visible, .plot:focus-visible {
            outline: 2px solid var(--primary-color);
          }
          .session { border-radius: 12px; }
          .session:nth-child(odd) {
            background: var(--table-row-alternative-background-color, rgba(127,127,127,0.06));
          }
          .icon {
            flex: 0 0 auto;
            width: 38px; height: 38px;
            display: flex; align-items: center; justify-content: center;
            border-radius: 50%;
            background: var(--primary-color);
            color: var(--text-primary-color, #fff);
          }
          .icon ha-icon { --mdc-icon-size: 22px; }
          .main { flex: 1 1 auto; min-width: 0; }
          .loc {
            font-weight: 500;
            color: var(--primary-text-color);
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
          }
          .sub {
            font-size: 0.82rem;
            color: var(--secondary-text-color);
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
          }
          .nums { flex: 0 0 auto; text-align: right; line-height: 1.25; }
          .energy { font-weight: 600; color: var(--primary-text-color); }
          .cost { font-size: 0.9rem; color: var(--primary-text-color); }
          .price { font-size: 0.75rem; color: var(--secondary-text-color); }
          .live {
            display: inline-block;
            width: 8px; height: 8px;
            margin-right: 6px;
            border-radius: 50%;
            background: var(--success-color, #43a047);
            box-shadow: 0 0 0 0 var(--success-color, #43a047);
            animation: tap-pulse 1.8s infinite;
            vertical-align: middle;
          }
          @keyframes tap-pulse {
            0% { box-shadow: 0 0 0 0 rgba(67,160,71,0.6); }
            70% { box-shadow: 0 0 0 7px rgba(67,160,71,0); }
            100% { box-shadow: 0 0 0 0 rgba(67,160,71,0); }
          }
          .curve { padding: 0 20px 12px 14px; color: var(--secondary-text-color); font-size: 0.75rem; }
          .curve.note { font-size: 0.82rem; }
          .unit { margin-bottom: 10px; }
          .plot {
            position: relative;
            height: 120px;
            margin: 0 0 22px 28px;
            touch-action: pan-y;
          }
          .plot svg { display: block; width: 100%; height: 100%; overflow: visible; }
          .plot path { vector-effect: non-scaling-stroke; }
          .grid { stroke: var(--divider-color, rgba(127,127,127,0.3)); stroke-width: 1; }
          .line {
            fill: none; stroke: var(--primary-color); stroke-width: 2;
            stroke-linejoin: round; stroke-linecap: round;
          }
          .area { fill: var(--primary-color); opacity: 0.1; }
          .x, .y { position: absolute; white-space: nowrap; pointer-events: none; }
          .y { right: calc(100% + 6px); transform: translateY(-50%); }
          .x { top: calc(100% + 6px); transform: translateX(-50%); }
          .cross {
            position: absolute; top: 0; bottom: 0; width: 1px;
            background: var(--secondary-text-color); pointer-events: none;
          }
          .tip {
            position: absolute; top: -26px; padding: 3px 8px;
            border-radius: 6px; white-space: nowrap; pointer-events: none;
            background: var(--card-background-color, #fff);
            border: 1px solid var(--divider-color, rgba(127,127,127,0.3));
          }
          .tip b { color: var(--primary-text-color); }
          .cross[hidden], .tip[hidden] { display: none; }
          .empty { padding: 24px 16px; color: var(--secondary-text-color); text-align: center; }
        </style>
        <div class="card-title"></div>
        <div class="list"></div>
      </ha-card>`;
    const title = this.querySelector(".card-title");
    title.textContent = this._config.title || "";
    title.style.display = this._config.title ? "" : "none";
    this._body = this.querySelector(".list");
    this._listen();
    this._built = true;
  }
}

customElements.define("tap-recent-sessions-card", TapRecentSessionsCard);

// Make it findable in the "By card" picker.
window.customCards = window.customCards || [];
window.customCards.push({
  type: "tap-recent-sessions-card",
  name: "Tap Electric: Recent Sessions",
  description: "The last charging sessions from your Tap Electric account.",
  preview: false,
});

console.info(
  `%c TAP-ELECTRIC-RECENT-SESSIONS-CARD %c ${CARD_VERSION} `,
  "color:#fff;background:#3b5bdb;font-weight:700;border-radius:3px 0 0 3px;padding:2px 4px;",
  "color:#3b5bdb;background:#eef;border-radius:0 3px 3px 0;padding:2px 4px;"
);
