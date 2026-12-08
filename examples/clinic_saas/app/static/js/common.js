/* Общие помощники сайта. */
const T = window.I18N, LANG = window.LANG;

async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {}, credentials: "same-origin" };
  if (opts.form) init.body = opts.form;
  else if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, init);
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

function parseDate(iso) { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); }
function isoDate(d) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
function weekday(d) { return T.weekdays[(d.getDay() + 6) % 7]; }
function humanDate(iso) {
  const d = parseDate(iso);
  return `${d.getDate()} ${T.months[d.getMonth()]}, ${weekday(d)}`;
}
function fmtPrice(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " "); }
function priceText(s) {
  if (s.price_to && s.price_to !== s.price_from) return `${fmtPrice(s.price_from)} – ${fmtPrice(s.price_to)} ${T.currency}`;
  return LANG === "kk" ? `${fmtPrice(s.price_from)} ${T.currency} ${T.price_from}` : `${T.price_from} ${fmtPrice(s.price_from)} ${T.currency}`;
}
function initials(name) { const p = name.split(" "); return (p[0] || "").slice(0, 1) + (p[1] || "").slice(0, 1); }
function errorText(e) {
  if (e.code === "slot_taken") return T.err_slot_taken;
  if (e.code === "bad_phone") return T.err_phone;
  if (e.code === "bad_login") return T.err_login;
  if (e.code === "exists") return T.err_exists;
  if (e.code === "bad_password") return T.err_password;
  if (e.code === "no_photos") return T.pc_need_photo;
  if (e.code === "consent") return T.pc_need_consent;
  return e.message || T.err_generic;
}
