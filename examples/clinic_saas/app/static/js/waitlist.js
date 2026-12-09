/* Кабинет: лист ожидания — сообщим, когда у врача освободится окно. */
(() => {
  const box = document.getElementById("waitlist");
  if (!box) return;
  const params = new URLSearchParams(location.search);
  const [preDoctor, preService] = (params.get("wait") || "").split("-").map(Number);
  let services = [], entries = [], open = !!params.get("wait");

  const today = isoDate(new Date());
  const plus = n => { const d = new Date(); d.setDate(d.getDate() + n); return isoDate(d); };
  const dd = iso => { const d = parseDate(iso); return `${d.getDate()} ${T.months[d.getMonth()]}`; };

  function formHtml() {
    return `<form class="form wl-form" data-wf>
      <div class="pc-row"><div class="field"><label>${esc(T.wl_service)}</label><select name="service_id"><option value="">${esc(T.wl_any)}</option>
        ${services.map(s => `<option value="${s.id}" ${s.id === preService ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select></div>
      <div class="field"><label>${esc(T.wl_doctor)}</label><select name="doctor_id"><option value="">${esc(T.wl_any_doctor)}</option></select></div></div>
      <div class="pc-row"><div class="field"><label>${esc(T.wl_from)}</label><input type="date" name="date_from" min="${today}" value="${today}"></div>
      <div class="field"><label>${esc(T.wl_to)}</label><input type="date" name="date_to" min="${today}" max="${plus(120)}" value="${plus(30)}"></div></div>
      <div class="field"><label>${esc(T.wl_note)}</label><input name="note" maxlength="500" placeholder="${esc(T.wl_note_ph)}"></div>
      <div class="error" data-err></div>
      <div><button class="btn btn-primary" type="submit">${esc(T.wl_join)}</button></div></form>`;
  }

  async function fillDoctors(f, keep) {
    const sid = f.service_id.value;
    const docs = await api(`/api/doctors?lang=${LANG}${sid ? "&service_id=" + sid : ""}`);
    f.doctor_id.innerHTML = `<option value="">${esc(T.wl_any_doctor)}</option>` +
      docs.map(d => `<option value="${d.id}" ${d.id === keep ? "selected" : ""}>${esc(d.name)}</option>`).join("");
  }

  function render() {
    box.innerHTML = `<section class="panel wl" id="wl"><div class="wl-head"><h2>${esc(T.wl_title)}</h2>
        ${open ? "" : `<button class="btn btn-ghost btn-sm" data-open>+ ${esc(T.wl_join)}</button>`}</div>
      <p class="muted small">${esc(T.wl_text)}</p>
      ${open ? formHtml() : ""}
      ${entries.map(w => `<div class="wl-item">
        <div class="wl-item-head"><div><b>${esc(w.service || T.wl_any)}</b> · ${esc(w.doctor || T.wl_any_doctor)}<br>
          <span class="muted small">${esc(dd(w.date_from))} — ${esc(dd(w.date_to))}</span></div>
          <button class="btn-link small" data-cancel="${w.id}">${esc(T.cancel)}</button></div>
        ${w.offers.length ? `<div class="wl-offers"><div class="small"><b>🔔 ${esc(T.wl_offers)}</b></div>${w.offers.map(o =>
          `<button class="wl-offer" data-offer="${o.id}"><b>${esc(humanDate(o.date))}, ${o.time}</b><span>${esc(o.doctor)}</span><em>${esc(T.wl_take)}</em></button>`).join("")}</div>`
          : `<p class="muted small" style="margin:8px 0 0">⏳ ${esc(T.wl_waiting)}</p>`}
      </div>`).join("")}</section>`;
    const o = box.querySelector("[data-open]");
    if (o) o.onclick = () => { open = true; render(); };
    const f = box.querySelector("[data-wf]");
    if (f) {
      fillDoctors(f, preDoctor).catch(() => {});
      f.service_id.onchange = () => fillDoctors(f, Number(f.doctor_id.value));
      f.onsubmit = async e => {
        e.preventDefault();
        const btn = f.querySelector("[type=submit]"); btn.disabled = true;
        try {
          await api("/api/me/waitlist", { method: "POST", body: {
            service_id: f.service_id.value ? Number(f.service_id.value) : null, doctor_id: f.doctor_id.value ? Number(f.doctor_id.value) : null,
            date_from: f.date_from.value, date_to: f.date_to.value, note: f.note.value } });
          open = false; history.replaceState(null, "", location.pathname); await load();
        } catch (ex) { f.querySelector("[data-err]").textContent = errorText(ex); btn.disabled = false; }
      };
    }
    box.querySelectorAll("[data-cancel]").forEach(b => b.onclick = async () => {
      if (!confirm(T.wl_cancel_confirm)) return;
      await api(`/api/me/waitlist/${b.dataset.cancel}`, { method: "DELETE" }).catch(() => {}); load();
    });
    box.querySelectorAll("[data-offer]").forEach(b => b.onclick = async () => {
      if (!confirm(T.wl_take_confirm)) return;
      b.disabled = true;
      try {
        await api(`/api/me/waitlist/offers/${b.dataset.offer}/accept`, { method: "POST", body: { lang: LANG } });
        alert(T.wl_booked); location.reload();
      } catch (ex) { alert(errorText(ex)); load(); }
    });
  }

  async function load() {
    [services, entries] = await Promise.all([services.length ? services : api(`/api/services?lang=${LANG}`), api(`/api/me/waitlist?lang=${LANG}`)]);
    render();
    if (open && location.hash === "#waitlist") box.scrollIntoView({ behavior: "smooth" });
  }
  load().catch(() => { box.innerHTML = ""; });
})();
