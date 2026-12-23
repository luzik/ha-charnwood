// The registry keeps translation keys stable across entity renames.
function stoves(hass) {
  const devices = new Map();
  for (const entity of Object.values(hass?.entities ?? {})) {
    const { platform, device_id: id, translation_key: key, entity_id } = entity;
    if (platform !== "charnwood" || !id || !key) continue;
    if (!devices.has(id)) devices.set(id, {});
    devices.get(id)[entity_id.split(".")[0] + "." + key] = entity_id;
  }
  return devices;
}

function nameFor(hass, id) {
  const device = hass.devices?.[id];
  return device?.name_by_user || device?.name || "Charnwood";
}

const translate = hass => (pl, en) => hass.language?.startsWith("pl") ? pl : en;
const valid = state => state && !["unknown", "unavailable"].includes(state.state);

class CharnwoodEditor extends HTMLElement {
  setConfig(config) { this.config = config; this.render(); }
  set hass(value) { this.ha = value; this.render(); }

  render() {
    if (!this.ha || !this.config) return;
    const t = translate(this.ha);
    const options = [...stoves(this.ha).keys()].map(id =>
      [id, nameFor(this.ha, id) + " · " + id.slice(-6)]);
    const signature = JSON.stringify([options, this.ha.language, this.config.device_id]);
    if (signature === this.signature) return;
    this.signature = signature;
    const label = document.createElement("label");
    label.textContent = t("Kominek", "Stove");
    const select = document.createElement("select");
    select.style.cssText = "display:block;width:100%;padding:12px;margin:8px 0;color:inherit;background:var(--card-background-color)";
    select.add(new Option(t("Wybierz kominek", "Select stove"), ""));
    select.options[0].disabled = true;
    for (const [id, name] of options) select.add(new Option(name, id));
    select.value = this.config.device_id || "";
    select.onchange = () => {
      this.config = { ...this.config, device_id: select.value };
      this.dispatchEvent(new CustomEvent("config-changed", {
        detail: { config: this.config }, bubbles: true, composed: true,
      }));
    };
    label.append(select);
    this.replaceChildren(label);
  }
}

class CharnwoodCard extends HTMLElement {
  static getConfigElement() { return document.createElement("charnwood-card-editor"); }
  static getStubConfig(hass) {
    const ids = [...stoves(hass).keys()];
    return ids.length === 1 ? { device_id: ids[0] } : {};
  }
  getCardSize() { return 7; }
  setConfig(config) { this.idKey = config.device_id; this.render(); }
  set hass(value) {
    const previous = this.ha;
    this.ha = value;
    const ids = this.devices?.get(this.idKey);
    if (ids && previous !== value && previous?.entities === value.entities && previous.devices === value.devices &&
        previous.language === value.language && previous.locale === value.locale &&
        Object.values(ids).every(id => previous.states[id] === value.states[id])) return;
    this.render();
  }

  constructor() {
    super();
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        ha-card{display:block;padding:18px;font-variant-numeric:tabular-nums;--ember:#ed8034}
        [hidden]{display:none!important}
        header,.row,nav,.adjust{display:flex;align-items:center;gap:8px;justify-content:space-between}
        header{font-size:17px;font-weight:600;overflow-wrap:anywhere}
        small,summary,.row span{color:var(--secondary-text-color);font-size:13px}
        #alert,#error{color:var(--error-color);margin-top:10px}
        button{cursor:pointer;color:inherit;font:inherit;border:0;border-radius:12px;
          min-height:44px;background:var(--secondary-background-color);padding:6px 12px}
        button:disabled{opacity:.55;cursor:default}
        button[aria-pressed=true]{background:var(--primary-color);color:var(--text-primary-color);opacity:1}
        nav button{flex:1;font-size:13px;overflow-wrap:anywhere}
        #heat{border-radius:12px;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:12px;width:100%;
          background:linear-gradient(120deg,color-mix(in srgb,var(--ember) 17%,transparent),transparent);
          margin:14px 0;font-size:clamp(26px,8vw,40px);font-weight:500;line-height:1.2;padding:16px 4px}
        button.history{background:transparent;padding:0;min-height:32px}
        button.history.row{width:100%;text-align:left}
        button.history:not(:disabled):hover{text-decoration:underline}
        #link,#phase,#nightLabel,#door,#fuel{font-size:13px;color:var(--secondary-text-color)}
        #temp,#phase{display:block;width:100%}
        #alert button{color:inherit;text-decoration:underline;margin-right:8px}
        #slider{min-width:0;flex:1;accent-color:var(--primary-color);height:40px}
        #apply{min-width:8.5em;font-size:14px;background:var(--primary-color);color:var(--text-primary-color)}
        svg{width:42px;fill:var(--ember);transform-origin:50% 95%}
        @media(prefers-reduced-motion:no-preference){svg.lit{animation:flicker var(--speed) ease-in-out infinite alternate}}
        @keyframes flicker{to{transform:scale(.94,1.08) rotate(3deg)}}
        .row{margin:9px 0;flex-wrap:wrap}
        nav,.adjust,details{margin-top:14px}
        .adjust button:not(.history){width:48px;font-size:22px}
        .adjust{text-align:center;font-size:20px}
        .adjust small{display:block}
        summary{cursor:pointer}
        #progress{display:flex;align-items:center;justify-content:center;gap:8px;
          color:var(--primary-color);font-weight:500;margin-top:12px;padding:9px;
          border-radius:12px;background:color-mix(in srgb,currentColor 9%,transparent)}
        #progress::before{content:"";width:14px;height:14px;border:2px solid currentColor;
          border-right-color:transparent;border-radius:50%}
        @media(prefers-reduced-motion:no-preference){#progress::before{animation:spin .8s linear infinite}}
        @keyframes spin{to{transform:rotate(360deg)}}
        meter{width:100%;height:13px;accent-color:var(--ember)}
        .valve meter{flex:1;min-width:40px}
        .valve b{min-width:56px;text-align:right}
      </style>
      <ha-card>
        <header><span id="title"></span><button class="history" id="link"></button></header>
        <div id="alert" role="status"></div>
        <div id="body">
          <div id="heat" style="box-sizing:border-box"><svg viewBox="0 0 48 60" aria-hidden="true">
            <path fill-rule="evenodd" d="M22 1C25 16 6 21 5 36Q4 56 24 59Q48 56 43 32Q41 23 35 18Q36 26 31 29Q35 12 22 1M24 55Q10 51 24 32Q39 51 24 55"/>
          </svg><div><button class="history" id="temp"></button><button class="history" id="phase"></button></div></div>
          <button class="history row" id="roomHistory"><span id="roomLabel"></span><b id="room"></b></button>
          <button class="history row" id="powerHistory"><span id="powerLabel"></span><b id="power"></b>
          <meter max="100" aria-labelledby="powerLabel"></meter></button>
          <nav><button id="automatic"></button><button id="room_temperature"></button></nav>
          <div class="adjust"><button id="minus">−</button><button class="history" id="settingHistory"><small id="setting"></small><b id="value"></b></button><button id="plus">+</button></div>
          <div class="row" id="quick" hidden>
            <input id="slider" type="range" aria-labelledby="setting">
            <button id="apply"></button>
          </div>
          <div id="progress" role="status" hidden></div>
          <div id="error" role="alert"></div>
          <div class="row"><button class="history" id="door"></button><button class="history" id="fuel"></button></div>
          <details><summary></summary>
            <div class="row"><button class="history" id="nightLabel"></button><ha-switch id="overnight" aria-labelledby="nightLabel"></ha-switch></div>
            ${[1,2,3].map(n => `<button class="history row valve" id="valve${n}"><span id="label${n}"></span><meter max="100" aria-labelledby="label${n}"></meter><b id="v${n}"></b></button>`).join("")}
          </details>
        </div>
      </ha-card>`;
    this.find = selector => root.querySelector(selector);
  }

  async send(entity, service, data, target) {
    if (this.busy) return;
    this.busy = true;
    const progress = this.find("#progress");
    progress.textContent = translate(this.ha)("Ustawiam", "Applying") + " · " + target;
    progress.hidden = false;
    const error = this.find("#error");
    error.textContent = "";
    this.render();
    try {
      await this.ha.callService(entity.entity_id.split(".")[0], service,
        { entity_id: entity.entity_id, ...data });
    } catch (err) {
      error.textContent = err.message || String(err);
    } finally {
      progress.hidden = true;
      this.busy = false;
      this.render();
    }
  }

  render() {
    const hass = this.ha;
    if (!hass) return;
    const t = translate(hass);
    const $ = this.find;
    const text = (selector, value) => {
      if ($(selector).textContent !== value) $(selector).textContent = value;
    };
    if (this.registry !== hass.entities) {
      this.registry = hass.entities;
      this.devices = stoves(hass);
    }
    const ids = this.devices?.get(this.idKey);
    text("#title", ids ? nameFor(hass, this.idKey) : "Charnwood");
    $("#body").hidden = !ids;
    if (!ids) {
      this.sliderSource = null;
      $("#link").disabled = true;
      text("#link", "");
      text("#alert", t("Wybierz kominek w edytorze karty.", "Select a stove in the card editor."));
      return;
    }
    const get = key => hass.states[ids[key]];
    const sensor = key => get("sensor." + key);
    const flag = key => get("binary_sensor." + key);
    const format = state => valid(state) ? hass.formatEntityState(state) : "—";
    const fire = sensor("stove_temperature");
    const online = valid(fire);
    text("#link", online ? t("Połączono", "Connected") : t("Brak odczytu", "No reading"));
    const history = (button, entity) => {
      button.disabled = !entity;
      button.title = t("Szczegóły i historia", "Details and history");
      button.onclick = () => this.dispatchEvent(new CustomEvent("hass-more-info", {
        detail: { entityId: entity.entity_id }, bubbles: true, composed: true,
      }));
    };
    history($("#link"), fire);
    $("#link").title = t("Dostępność odczytu paleniska", "Firebox reading availability");
    $("#heat").onclick = event => {
      if (!event.target.closest("button")) $("#temp").click();
    };
    history($("#temp"), fire);
    history($("#phase"), sensor("burn_cycle"));
    history($("#roomHistory"), sensor("room_temperature"));
    history($("#powerHistory"), sensor("intensity"));
    history($("#door"), flag("door_open"));
    history($("#fuel"), flag("check_fuel"));
    history($("#nightLabel"), flag("overnight"));
    const alert = $("#alert");
    alert.replaceChildren();
    for (const key of ["overfire", "fault", "check_fuel", "door_open"]) {
      const entity = flag(key);
      if (entity?.state !== "on") continue;
      const button = document.createElement("button");
      button.className = "history";
      button.textContent = entity.attributes.friendly_name || key;
      history(button, entity);
      alert.append(button);
    }
    text("#temp", format(fire));
    text("#phase", format(sensor("burn_cycle")));
    const power = sensor("intensity");
    const intensity = valid(power) ? Number(power.state) : 0;
    const hot = flag("overfire")?.state === "on";
    $("ha-card").style.setProperty("--ember", hot ? "var(--error-color)" :
      online && intensity > 0 ? "#ed8034" : "var(--secondary-text-color)");
    $("svg").classList.toggle("lit", online && intensity > 0);
    $("svg").style.setProperty("--speed", (1.3 - Math.min(100, intensity) / 100) + "s");
    text("#roomLabel", t("Temperatura pomieszczenia", "Room temperature"));
    text("#room", format(sensor("room_temperature")));
    text("#powerLabel", t("Intensywność spalania", "Burn intensity"));
    text("#power", format(power));
    $("meter").value = intensity;
    $("meter").hidden = !valid(power);

    const selector = get("select.mode");
    const mode = valid(selector) ? selector.state : sensor("mode")?.state;
    for (const option of ["automatic", "room_temperature"]) {
      const button = $("#" + option);
      text("#" + option, option === "automatic" ? t("Automatyczny", "Automatic") : t("Temperatura", "Thermostat"));
      button.setAttribute("aria-pressed", String(mode === option));
      if (mode === option) {
        history(button, sensor("mode"));
        continue;
      }
      button.title = "";
      button.disabled = this.busy || !online || mode === "test" ||
        !valid(selector) || !selector.attributes.options?.includes(option);
      button.onclick = () => this.send(selector, "select_option", { option }, button.textContent);
    }
    const automatic = mode === "automatic";
    const key = automatic ? "dial_position" : "setpoint";
    const number = get("number." + key);
    const normal = automatic || mode === "room_temperature";
    text("#setting", automatic ? t("Poziom spalania", "Burn level") : t("Temperatura zadana", "Target temperature"));
    text("#value", format(valid(number) ? number : sensor(key)));
    $(".adjust").hidden = !normal;
    $("nav").hidden = !normal;
    history($("#settingHistory"), sensor(key) || number);
    if (mode === "test") {
      const service = document.createElement("button");
      service.className = "history";
      service.textContent = t("Tryb serwisowy", "Service mode");
      history(service, sensor("mode"));
      alert.append(service);
    }
    const { min, max, step } = number?.attributes ?? {};
    const slider = $("#slider");
    const apply = $("#apply");
    const targetLabel = value => automatic ? t("Poziom ", "Level ") + value :
      value.toLocaleString(hass.language) + " " +
      (number.attributes.unit_of_measurement || "");
    const adjustable = normal && valid(number) &&
      Number.isFinite(min) && Number.isFinite(max) && step > 0;
    $("#quick").hidden = !adjustable;
    if (adjustable) {
      // Preserve the draft across telemetry updates, but never across devices or setpoints.
      const source = [this.idKey, number.entity_id, number.state, min, max, step].join("/");
      if (this.sliderSource !== source || this.busy || !online) {
        Object.assign(slider, { min, max, step, value: number.state });
        this.sliderSource = source;
      }
      slider.disabled = this.busy || !online;
      slider.oninput = () => {
        const value = slider.valueAsNumber;
        const target = targetLabel(value);
        slider.setAttribute("aria-valuetext", target);
        apply.textContent = t("Ustaw ", "Set ") + (automatic ? value : target);
        apply.disabled = slider.disabled || value === Number(number.state);
      };
      slider.oninput();
      apply.onclick = () => {
        const value = slider.valueAsNumber;
        if (apply.disabled || !slider.checkValidity()) return;
        return this.send(number, "set_value", { value }, targetLabel(value));
      };
    } else {
      this.sliderSource = null;
      slider.disabled = apply.disabled = true;
    }
    for (const direction of [-1, 1]) {
      const button = $(direction === 1 ? "#plus" : "#minus");
      const value = Number((Number(number?.state) + direction * step).toFixed(4));
      button.disabled = this.busy || !online || !normal || !valid(number) || !(value >= min && value <= max);
      button.onclick = () => {
        const target = targetLabel(value);
        return this.send(number, "set_value", { value }, target);
      };
    }
    text("#door", t("Drzwiczki · ", "Door · ") + format(flag("door_open")));
    text("#fuel", !valid(flag("check_fuel")) ? t("Opał · —", "Fuel · —") :
      flag("check_fuel").state === "on" ? t("Dołóż opał", "Refuel") : t("Opał OK", "Fuel OK"));
    text("summary", t("Wydłużone spalanie i przepustnice", "Extended burn and valves"));
    const overnight = get("switch.overnight");
    const enabled = overnight?.state === "on";
    const night = $("#overnight");
    const label = t("Wydłużone spalanie", "Extended burn");
    text("#nightLabel", label);
    night.checked = enabled;
    night.disabled = this.busy || !online || !valid(overnight);
    night.onchange = () => {
      if (night.disabled || night.checked === enabled) return;
      return this.send(overnight, night.checked ? "turn_on" : "turn_off", {},
        label + " · " + (night.checked ? t("Wł.", "On") : t("Wył.", "Off")));
    };
    for (const n of [1,2,3]) {
      const valve = sensor("valve_" + n);
      history($("#valve" + n), valve);
      text("#label" + n, t("Przepustnica ", "Valve ") + n);
      text("#v" + n, format(valve));
      const meter = $("#label" + n).nextElementSibling;
      meter.hidden = !valid(valve);
      meter.value = valid(valve) ? Number(valve.state) : 0;
    }
  }
}

if (!customElements.get("charnwood-card")) {
  customElements.define("charnwood-card-editor", CharnwoodEditor);
  customElements.define("charnwood-card", CharnwoodCard);
  (window.customCards ??= []).push({
    type: "charnwood-card", name: "Charnwood", preview: true,
    description: "Charnwood Aire Intelligent",
  });
}
