/* Кабинет: смета «под ключ» и электронное согласие. */
(() => {
  const box = document.getElementById("documents");
  if (!box) return;
  let data = { estimates: [], consents: [] };
  const money = n => `${fmtPrice(n)} ₸`;
  const dt = s => s ? humanDate(s.slice(0, 10)) : "";
  const status = s => ({ sent: ["wait", T.dc_st_sent], accepted: ["ok", T.dc_st_accepted], declined: ["no", T.dc_st_declined],
    pending: ["wait", T.dc_st_pending], signed: ["ok", T.dc_st_signed] })[s] || ["", s];
  const badge = s => { const [c, l] = status(s); return `<span class="dc-status ${c}">${esc(l)}</span>`; };

  function estimateCard(e) {
    return `<div class="dc-card" data-e="${e.id}">
      <div class="dc-row" style="border:0"><h4>${esc(e.title)}</h4>${badge(e.status)}</div>
      ${e.items.map(i => `<div class="dc-row"><span>${esc(i.title)}${i.qty > 1 ? ` × ${i.qty}` : ""}</span><span>${i.price ? money(i.qty * i.price) : esc(T.dc_included)}</span></div>`).join("")}
      <div class="dc-sum"><span>${esc(T.dc_total)}</span><span>${money(e.total)}</span></div>
      ${e.notes ? `<p class="small muted" style="white-space:pre-wrap">${esc(e.notes)}</p>` : ""}
      ${e.valid_until && e.status === "sent" ? `<p class="small muted">${esc(T.dc_valid)} ${esc(dt(e.valid_until))}</p>` : ""}
      ${e.client_comment ? `<p class="small">💬 ${esc(e.client_comment)}</p>` : ""}
      <div class="dc-actions">
        ${e.status === "sent" ? `<button class="btn btn-primary btn-sm" data-accept>${esc(T.dc_accept)}</button>
          <button class="btn btn-ghost btn-sm" data-question>${esc(T.dc_question)}</button>` : ""}
        <a class="btn btn-ghost btn-sm" href="/${LANG}/doc/estimate/${e.id}" target="_blank">${esc(T.mc_print)}</a>
      </div><div data-q></div><div class="error" data-err></div></div>`;
  }

  function consentCard(c) {
    const signed = c.status === "signed";
    return `<div class="dc-card" data-c="${c.id}">
      <div class="dc-row" style="border:0"><h4>${esc(c.title)}</h4>${badge(c.status)}</div>
      ${signed ? `<p class="small muted">${esc(T.dc_signed_e)}: ${esc(c.signed_name)}, ${esc(dt(c.signed_at))}</p>
        <div class="dc-actions"><a class="btn btn-ghost btn-sm" href="/${LANG}/doc/consent/${c.id}" target="_blank">${esc(T.dc_open)}</a></div>`
      : `<div class="dc-text">${esc(c.body)}</div>
        <form class="dc-form" data-sign>
          <label class="dc-check"><input type="checkbox" name="agree"> <span>${esc(T.dc_agree)}</span></label>
          <div class="field"><label>${esc(T.dc_full_name)}</label><input type="text" name="full_name" autocomplete="name" maxlength="150"></div>
          <div class="field"><label>${esc(T.dc_password)}</label><input type="password" name="password" autocomplete="current-password"></div>
          <p class="small muted">${esc(T.dc_sign_note)}</p>
          <div class="error" data-err></div>
          <div><button class="btn btn-primary" type="submit">${esc(T.dc_sign)}</button></div>
        </form>`}</div>`;
  }

  function render() {
    const { estimates: E, consents: C } = data;
    if (!E.length && !C.length) { box.innerHTML = ""; return; }
    const pending = C.filter(c => c.status === "pending").length + E.filter(e => e.status === "sent").length;
    box.innerHTML = `<section class="panel dc"><h2>${esc(T.dc_title)}${pending ? ` <span class="dc-status wait">${pending}</span>` : ""}</h2>
      <p class="muted small">${esc(T.dc_hint)}</p>
      ${C.map(consentCard).join("")}${E.map(estimateCard).join("")}</section>`;

    box.querySelectorAll("[data-e]").forEach(card => {
      const id = card.dataset.e, err = card.querySelector("[data-err]");
      const decide = async (accept, comment) => {
        try { await api(`/api/me/estimates/${id}/decision`, { method: "POST", body: { accept, comment } }); load(); }
        catch (ex) { err.textContent = errorText(ex); }
      };
      const a = card.querySelector("[data-accept]");
      if (a) a.onclick = () => { if (confirm(T.dc_accept_confirm)) decide(true, ""); };
      const q = card.querySelector("[data-question]");
      if (q) q.onclick = () => {
        card.querySelector("[data-q]").innerHTML = `<div class="dc-form"><textarea rows="3" maxlength="2000" placeholder="${esc(T.dc_question_ph)}"></textarea>
          <div><button class="btn btn-ghost btn-sm">${esc(T.dc_send)}</button></div></div>`;
        const ta = card.querySelector("[data-q] textarea"); ta.focus();
        card.querySelector("[data-q] button").onclick = () => { if (ta.value.trim()) decide(false, ta.value.trim()); };
      };
    });

    box.querySelectorAll("[data-sign]").forEach(f => f.onsubmit = async e => {
      e.preventDefault();
      const id = f.closest("[data-c]").dataset.c, err = f.querySelector("[data-err]");
      if (!f.agree.checked) { err.textContent = T.dc_need_agree; return; }
      if (f.full_name.value.trim().split(/\s+/).length < 2) { err.textContent = T.dc_need_name; return; }
      const btn = f.querySelector("[type=submit]"); btn.disabled = true;
      try {
        await api(`/api/me/consents/${id}/sign`, { method: "POST",
          body: { agree: true, full_name: f.full_name.value.trim(), password: f.password.value } });
        load();
      } catch (ex) { err.textContent = errorText(ex); btn.disabled = false; }
    });
  }

  function load() { api("/api/me/documents").then(d => { data = d; render(); }).catch(() => { box.innerHTML = ""; }); }
  load();
})();
