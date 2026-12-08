/* Общие помощники: API, форматирование, карта. */
const T = window.I18N, LANG = window.LANG;

async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {}, credentials: "same-origin" };
  if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const sep = path.includes("?") ? "&" : "?";
  const res = await fetch(path + sep + "lang=" + LANG, init);
  let data = null;
  try { data = await res.json(); } catch (_) {}
  if (!res.ok) {
    const d = data && data.detail;
    const err = new Error((d && (d.message || (typeof d === "string" ? d : ""))) || T.err_generic);
    err.code = d && d.code; err.status = res.status;
    throw err;
  }
  return data;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmt(tpl, vars) { return tpl.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? ""); }
function money(n) { return String(Math.round(n || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, " ") + " " + T.currency; }
function hhmm(iso) { if (!iso) return ""; const d = new Date(iso); return d.toLocaleTimeString(LANG === "kk" ? "kk-KZ" : "ru-RU", { hour: "2-digit", minute: "2-digit" }); }
function initials(name) { const p = (name || "?").split(" "); return (p[0] || "").slice(0, 1) + (p[1] || "").slice(0, 1); }
function payName(p) { return T["pay_" + p] || p; }
function statusName(s) { return T["st_" + s] || s; }

function errorText(e) {
  const map = { bad_phone: "err_phone", bad_code: "err_code", bad_login: "err_login", has_active: "err_has_active",
                taken: "err_taken", role_conflict: "err_role" };
  return (map[e.code] && T[map[e.code]]) || e.message || T.err_generic;
}

let toastTimer;
function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg; el.classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove("show"), 3500);
}

/* Карта: Leaflet; подложка задаётся на сервере (MAP_TILES_URL), по умолчанию OpenStreetMap. */
function createMap(el, center, zoom = 13) {
  const map = L.map(el, { zoomControl: true, attributionControl: true }).setView(center, zoom);
  L.tileLayer(window.GEO.tiles, { maxZoom: 19, attribution: window.GEO.attribution }).addTo(map);
  return map;
}
const ICONS = {
  from: () => L.divIcon({ className: "", html: '<div class="pin pin-from"></div>', iconSize: [18, 18], iconAnchor: [9, 9] }),
  to: () => L.divIcon({ className: "", html: '<div class="pin pin-to"></div>', iconSize: [18, 18], iconAnchor: [9, 9] }),
  car: (color) => L.divIcon({ className: "", html: `<div class="car-marker" style="${color ? "opacity:" + color : ""}">🚕</div>`, iconSize: [24, 24], iconAnchor: [12, 12] }),
};

function setMarker(map, marker, latlng, icon) {
  if (!latlng || latlng[0] == null) { if (marker) map.removeLayer(marker); return null; }
  if (marker) { marker.setLatLng(latlng); return marker; }
  return L.marker(latlng, { icon }).addTo(map);
}

document.addEventListener("click", async (e) => {
  if (e.target.id === "logout-btn") {
    await api("/api/auth/logout", { method: "POST" }).catch(() => {});
    location.href = `/${LANG}/`;
  }
});

/* Линия маршрута: по дорогам (2GIS) — сплошная, оценка по прямой — пунктир. */
function drawRoute(map, line, path, source) {
  if (line) map.removeLayer(line);
  if (!path || path.length < 2) return null;
  return L.polyline(path, source === "2gis"
    ? { color: "#0a8fb0", weight: 5, opacity: .85 }
    : { color: "#0a8fb0", weight: 4, dashArray: "6 8" }).addTo(map);
}

/* Подсказки адресов под полем ввода (2GIS или популярные места). */
function attachSuggest(input, { cityId, onPick }) {
  const box = document.createElement("div");
  box.className = "suggest"; box.hidden = true; box.setAttribute("role", "listbox");
  input.parentElement.style.position = "relative";
  input.insertAdjacentElement("afterend", box);
  input.setAttribute("autocomplete", "off");
  let items = [], active = -1, timer, seq = 0;

  function close() { box.hidden = true; active = -1; }
  function render() {
    box.innerHTML = items.map((p, i) => `<button type="button" role="option" class="${i === active ? "active" : ""}" data-i="${i}">
      <b>${esc(p.name)}</b>${p.address ? `<small>${esc(p.address)}</small>` : ""}</button>`).join("");
    box.hidden = !items.length;
  }
  function pick(i) {
    const p = items[i]; if (!p) return;
    input.value = p.address ? `${p.name}, ${p.address}` : p.name;
    close(); onPick(p);
  }
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (q.length < 2) { items = []; close(); return; }
    timer = setTimeout(async () => {
      const my = ++seq;
      try {
        const res = await api(`/api/geo/suggest?city_id=${cityId()}&q=${encodeURIComponent(q)}`);
        if (my !== seq) return;
        items = res; active = -1; render();
      } catch (_) { items = []; close(); }
    }, 250);
  });
  input.addEventListener("keydown", (e) => {
    if (box.hidden) return;
    if (e.key === "ArrowDown") { active = Math.min(items.length - 1, active + 1); render(); e.preventDefault(); }
    else if (e.key === "ArrowUp") { active = Math.max(0, active - 1); render(); e.preventDefault(); }
    else if (e.key === "Enter" && active >= 0) { pick(active); e.preventDefault(); }
    else if (e.key === "Escape") close();
  });
  box.addEventListener("mousedown", (e) => {          // mousedown — раньше, чем blur поля
    const b = e.target.closest("button[data-i]"); if (!b) return;
    e.preventDefault(); pick(+b.dataset.i);
  });
  input.addEventListener("blur", () => setTimeout(close, 150));
}

async function reverseAddress(lat, lng) {
  try { return (await api(`/api/geo/reverse?lat=${lat}&lng=${lng}`)).address; } catch (_) { return null; }
}
