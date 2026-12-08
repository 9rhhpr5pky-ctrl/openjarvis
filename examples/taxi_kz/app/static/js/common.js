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

/* Карта: OpenStreetMap через Leaflet. Для продакшна можно заменить подложку на 2GIS. */
function createMap(el, center, zoom = 13) {
  const map = L.map(el, { zoomControl: true, attributionControl: true }).setView(center, zoom);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: "&copy; OpenStreetMap",
  }).addTo(map);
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
