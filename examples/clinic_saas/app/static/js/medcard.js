/* Кабинет: медкарта — анкета здоровья и паспорт импланта. */
(() => {
  const box = document.getElementById("medcard");
  if (!box) return;
  let DEF = null, health = null, implants = [];

  function formHtml(a) {
    a = a || { conditions: [] };
    const radios = k => `<div class="rc-seg">${DEF.choices[k].map(o => `<label><input type="radio" name="${k}" value="${o.code}" ${a[k] === o.code ? "checked" : ""}><span>${esc(o.label)}</span></label>`).join("")}</div>`;
    const text = (k, rows = 2) => `<div class="field"><label>${esc(DEF.labels[k])}</label><textarea name="${k}" rows="${rows}" maxlength="1000">${esc(a[k] || "")}</textarea></div>`;
    return `<form class="form mc-form" data-hf>
      <div class="field"><label>${esc(DEF.labels.conditions)}</label><div class="rc-flags">${DEF.conditions.map(c =>
        `<label class="check"><input type="checkbox" name="cond" value="${c.code}" ${a.conditions.includes(c.code) ? "checked" : ""}> <span>${esc(c.label)}</span></label>`).join("")}</div></div>
      <div class="field"><label>${esc(DEF.labels.anticoagulants)}</label>${radios("anticoagulants")}</div>
      <div class="field"><label>${esc(DEF.labels.smoking)}</label>${radios("smoking")}</div>
      <div class="field"><label>${esc(DEF.labels.pregnancy)}</label>${radios("pregnancy")}</div>
      ${text("medications")}${text("allergies")}${text("prev_surgeries")}
      <div class="pc-row"><div class="field"><label>${esc(DEF.labels.height)}</label><input name="height" inputmode="decimal" value="${a.height ?? ""}"></div>
        <div class="field"><label>${esc(DEF.labels.weight)}</label><input name="weight" inputmode="decimal" value="${a.weight ?? ""}"></div></div>
      ${text("other")}
      <div class="error" data-err></div>
      <div><button class="btn btn-primary" type="submit">${esc(T.mc_save)}</button></div></form>`;
  }

  function render(open) {
    const filled = health && health.updated_at;
    box.innerHTML = `<h2>${esc(T.mc_title)}</h2>
      <div class="mc-grid">
        <div class="mc-card"><h3>${esc(T.mc_health)}</h3>
          <p class="muted small">${esc(T.mc_health_hint)}</p>
          ${filled ? `<p class="small"><span class="badge booked">✓ ${esc(T.mc_filled)}</span> ${esc(humanDate(health.updated_at.slice(0, 10)))}</p>` : ""}
          <div data-hbox>${open ? formHtml(health && health.answers) : `<button class="btn ${filled ? "btn-ghost" : "btn-primary"} btn-sm" data-open>${esc(filled ? T.mc_edit : T.mc_fill)}</button>`}</div></div>
        <div class="mc-card"><h3>${esc(T.mc_implants)}</h3>
          ${implants.length ? `<ul class="mc-implants">${implants.map(i => `<li><b>${esc(i.kind)}</b>${i.side ? ` (${esc(T["mc_side_" + i.side])})` : ""} — ${esc(i.manufacturer)} ${esc(i.model)} ${esc(i.size)}<br>
              <span class="muted small">${esc(T.mc_serial)}: ${esc(i.serial || "—")} · ${esc(humanDate(i.surgery_date))}</span></li>`).join("")}</ul>
              <a class="btn btn-ghost btn-sm" href="/${LANG}/implants" target="_blank">${esc(T.mc_open_passport)}</a>`
            : `<p class="muted small">${esc(T.mc_no_implants)}</p>`}</div>
      </div>`;
    const o = box.querySelector("[data-open]");
    if (o) o.onclick = () => render(true);
    const f = box.querySelector("[data-hf]");
    if (f) f.onsubmit = async e => {
      e.preventDefault();
      const btn = f.querySelector("[type=submit]"); btn.disabled = true;
      const val = n => (f.querySelector(`[name=${n}]:checked`) || {}).value || "";
      const answers = { conditions: [...f.querySelectorAll("[name=cond]:checked")].map(x => x.value),
        anticoagulants: val("anticoagulants"), smoking: val("smoking"), pregnancy: val("pregnancy") };
      for (const k of ["medications", "allergies", "prev_surgeries", "other", "height", "weight"]) answers[k] = f[k].value;
      try {
        await api("/api/me/health", { method: "PUT", body: { answers } });
        health = await api("/api/me/health"); render(false);
        box.querySelector("[data-hbox]").insertAdjacentHTML("afterbegin", `<p class="rc-ok">✓ ${esc(T.mc_saved)}</p>`);
      } catch (ex) { f.querySelector("[data-err]").textContent = errorText(ex); btn.disabled = false; }
    };
  }

  Promise.all([api(`/api/medcard/form?lang=${LANG}`), api("/api/me/health"), api(`/api/me/implants?lang=${LANG}`)])
    .then(([d, h, i]) => { DEF = d; health = h; implants = i; render(false); })
    .catch(() => { box.innerHTML = ""; });
})();
