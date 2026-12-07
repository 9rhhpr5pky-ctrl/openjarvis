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
          <span class="badge ${a.status}">${esc(T["status_" + a.status] || a.status)}</span></div>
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
})();
