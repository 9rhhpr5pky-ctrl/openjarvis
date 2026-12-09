(() => {
  const box = document.getElementById("appointments");
  let items = [], filter = "upcoming";

  function render() {
    const list = items.filter(a => filter === "upcoming" ? a.upcoming : !a.upcoming);
    if (filter === "upcoming") list.reverse();  // ближайшие сверху
    if (!list.length) { box.innerHTML = `<p class="empty">${esc(T.no_appointments)}</p>`; return; }
    box.innerHTML = list.map(a => {
      const d = parseDate(a.date);
      return `<div class="appt">
        <div class="when"><b>${d.getDate()}</b><span>${esc(T.months[d.getMonth()])}, ${a.time}</span></div>
        <div><div style="font-weight:600">${esc(a.service || "")}</div><div class="muted small">${esc(a.doctor)}</div>
          <span class="badge ${a.status}">${esc(T["status_" + a.status] || a.status)}</span>
          ${a.video_url ? `<a class="video-link" href="${esc(a.video_url)}" target="_blank" rel="noopener">🎥 ${esc(T.video_join)}</a>` : ""}</div>
        <div>${a.upcoming ? `<button class="btn btn-ghost btn-sm" data-cancel="${a.id}">${esc(T.cancel)}</button>` : ""}</div></div>`;
    }).join("");
    box.querySelectorAll("[data-cancel]").forEach(b => b.onclick = async () => {
      if (!confirm(T.cancel_confirm)) return;
      b.disabled = true;
      try { await api(`/api/me/appointments/${b.dataset.cancel}/cancel`, { method: "POST" }); await load(); }
      catch (e) { alert(errorText(e)); b.disabled = false; }
    });
  }
  async function load() { items = await api(`/api/me/appointments?lang=${LANG}`); render(); }

  document.querySelectorAll("[data-filter]").forEach(b => b.onclick = () => {
    filter = b.dataset.filter;
    document.querySelectorAll("[data-filter]").forEach(x => x.classList.toggle("active", x === b));
    render();
  });
  document.getElementById("logout").onclick = async () => { await api("/api/auth/logout", { method: "POST" }); location.href = `/${LANG}/`; };
  load().catch(() => { box.innerHTML = `<p class="error">${esc(T.err_generic)}</p>`; });

  // ---------- Фото-консультации ----------
  const cbox = document.getElementById("consultations");
  const stamp = s => { const d = new Date(s.replace(" ", "T") + "Z"); return `${d.getDate()} ${T.months[d.getMonth()]}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };
  async function loadConsult() {
    let list;
    try { list = await api(`/api/me/consultations?lang=${LANG}`); }
    catch (e) { if (e.status === 403) return; cbox.innerHTML = `<p class="error">${esc(T.err_generic)}</p>`; return; }
    if (!list.length) { cbox.innerHTML = `<p class="empty">${esc(T.pc_empty)}</p>`; return; }
    cbox.innerHTML = list.map(c => `<div class="pc-item${c.unread ? " unread" : ""}" data-c="${c.id}">
      <div class="pc-item-head"><span class="badge pc-${c.status}">${esc(T["pc_status_" + c.status])}</span>
        ${c.unread ? `<span class="badge booked">${esc(T.pc_new_badge)}</span>` : ""}
        <span class="muted small">${esc(stamp(c.created_at))}${c.service ? " · " + esc(c.service) : ""}</span></div>
      <div class="pc-gallery">${c.photos.map(p => `<a href="/api/consult-photos/${p.id}" target="_blank" rel="noopener"><img loading="lazy" alt="" src="/api/consult-photos/${p.id}?thumb=1"></a>`).join("")}</div>
      <div class="pc-thread">${c.messages.map(m => `<div class="pc-msg ${m.author}"><div class="who">${esc(m.author === "client" ? T.pc_you : (m.author_name || T.pc_clinic))} · ${esc(stamp(m.created_at))}</div>${esc(m.text).replace(/\n/g, "<br>")}</div>`).join("")}</div>
      ${c.status !== "closed" ? `<form class="pc-reply" data-reply="${c.id}"><textarea rows="2" maxlength="3000" placeholder="${esc(T.pc_reply_ph)}" required></textarea>
        <button class="btn btn-ghost btn-sm" type="submit">${esc(T.pc_reply_send)}</button></form>` : ""}
      ${c.status === "answered" || c.status === "closed" ? `<a class="btn btn-primary btn-sm" href="/${LANG}/booking${c.service_id ? "?service=" + c.service_id : ""}">${esc(T.pc_book)}</a>` : ""}
    </div>`).join("");
    cbox.querySelectorAll("[data-reply]").forEach(f => f.onsubmit = async e => {
      e.preventDefault();
      const b = f.querySelector("button"); b.disabled = true;
      try { await api(`/api/me/consultations/${f.dataset.reply}/messages`, { method: "POST", body: { text: f.querySelector("textarea").value } }); await loadConsult(); }
      catch (ex) { alert(errorText(ex)); b.disabled = false; }
    });
    // Отметить ответы прочитанными (после показа).
    list.filter(c => c.unread).forEach(c => api(`/api/me/consultations/${c.id}/read`, { method: "POST" }).catch(() => {}));
  }
  if (cbox) loadConsult();
})();
