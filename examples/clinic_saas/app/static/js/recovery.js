/* Кабинет пациента: дневник восстановления после операции. */
(() => {
  const root = document.getElementById("recovery");
  if (!root) return;
  let FLAGS = [];
  const fmtDay = iso => { const d = parseDate(iso); return `${d.getDate()} ${T.months[d.getMonth()]}`; };
  const nl2br = s => esc(s).replace(/\n/g, "<br>");
  const telHref = p => "tel:" + String(p).replace(/[^\d+]/g, "");
  const painColor = p => p >= 7 ? "hi" : p >= 4 ? "mid" : "lo";

  function form(r) {
    return `<form class="rc-form" data-form="${r.id}">
      <div class="field"><label>${esc(T.rc_pain)}: <b data-pain-v>3</b> / 10</label>
        <input type="range" min="0" max="10" value="3" name="pain" class="rc-range">
        <div class="muted small">${esc(T.rc_pain_hint)}</div></div>
      <div class="field"><label>${esc(T.rc_swelling)}</label>
        <div class="rc-seg">${T.rc_sw.map((x, i) => `<label><input type="radio" name="swelling" value="${i}" ${i === 1 ? "checked" : ""}><span>${esc(x)}</span></label>`).join("")}</div></div>
      <div class="field"><label>${esc(T.rc_temp)}</label><input name="temperature" inputmode="decimal" placeholder="36,6" maxlength="5" style="max-width:140px"></div>
      <div class="field"><label>${esc(T.rc_flags_q)}</label>
        <div class="rc-flags">${FLAGS.map(f => `<label class="check"><input type="checkbox" name="flag" value="${f.code}"> <span>${esc(f.label)}</span></label>`).join("")}</div></div>
      <div class="field"><label>${esc(T.rc_note)}</label><textarea name="note" rows="2" maxlength="2000" placeholder="${esc(T.rc_note_ph)}"></textarea></div>
      <div class="field"><label>${esc(T.rc_photo)}</label><input type="file" name="photos" accept="image/*" multiple></div>
      <div class="error" data-err></div>
      <div><button class="btn btn-primary" type="submit">${esc(T.rc_send)}</button></div>
    </form>`;
  }

  function alertBox(res) {
    return `<div class="rc-alert"><b>${esc(T.rc_alert_title)}</b><p>${esc(T.rc_alert)}
      <a href="${telHref(res.clinic_phone)}">${esc(res.clinic_phone)}</a></p>
      <p class="${res.emergency ? "rc-sos" : "small"}">${esc(T.rc_emergency)}</p></div>`;
  }

  function render(r) {
    const dayText = r.day_n >= 0 ? T.rc_day.replace("{n}", r.day_n) : T.rc_before.replace("{n}", -r.day_n);
    const active = r.status === "active";
    return `<section class="panel rc" data-r="${r.id}">
      <div class="rc-head"><div><div class="eyebrow">${esc(T.rc_title)}${r.unread ? ` · <span class="rc-new">${esc(T.rc_new_reply)}</span>` : ""}</div>
        <h2>${esc(active ? dayText : T.rc_finished)}</h2>
        <div class="muted small">${esc(r.service || "")}${r.doctor ? " · " + esc(r.doctor) : ""} · ${esc(fmtDay(r.surgery_date))}</div></div>
        ${r.clinic_phone ? `<a class="btn btn-ghost btn-sm" href="${telHref(r.clinic_phone)}">${esc(r.clinic_phone)}</a>` : ""}</div>
      <div class="rc-grid">
        <div>
          ${active ? `<div class="rc-today" data-today>${r.today_count
            ? `<div class="rc-ok">✓ ${esc(T.rc_today_done)}</div><button class="btn-link" data-more>${esc(T.rc_add_more)}</button>`
            : `<h3>${esc(T.rc_today_q)}</h3>${form(r)}`}</div>` : ""}
          <h3 class="rc-h">${esc(T.rc_history)}</h3>
          ${r.checkins.length ? r.checkins.map(c => `<div class="rc-entry${c.alert ? " alert" : ""}">
            <div class="rc-entry-head"><b>${esc(fmtDay(c.day))}</b>
              <span class="rc-pill ${painColor(c.pain)}">${esc(T.rc_pain)} ${c.pain}/10</span>
              <span class="rc-pill">${esc(T.rc_swelling)}: ${esc(T.rc_sw[c.swelling])}</span>
              ${c.temperature ? `<span class="rc-pill ${c.temperature >= 38 ? "hi" : ""}">${String(c.temperature).replace(".", ",")} °C</span>` : ""}</div>
            ${c.flag_labels.length ? `<div class="rc-flagged">⚠ ${c.flag_labels.map(esc).join("; ")}</div>` : ""}
            ${c.note ? `<div>${nl2br(c.note)}</div>` : ""}
            ${c.photos.length ? `<div class="pc-gallery">${c.photos.map(p => `<a href="/api/recovery-photos/${p}" target="_blank" rel="noopener"><img loading="lazy" alt="" src="/api/recovery-photos/${p}?thumb=1"></a>`).join("")}</div>` : ""}
            ${c.reply ? `<div class="pc-msg staff"><div class="who">${esc(T.rc_reply)} · ${esc(c.reply_by)}</div>${nl2br(c.reply)}</div>` : ""}
          </div>`).join("") : `<p class="empty">${esc(T.rc_empty)}</p>`}
        </div>
        <aside>
          ${r.instructions ? `<div class="rc-memo"><h3>${esc(T.rc_memo)}</h3><p>${nl2br(r.instructions)}</p></div>` : ""}
          <h3 class="rc-h">${esc(T.rc_plan)}</h3>
          <ol class="rc-plan">${r.milestones.map(m => `<li class="${m.done ? "done" : m.overdue ? "overdue" : ""}">
            <span class="dot"></span><div><b>${esc(fmtDay(m.due_date))}</b> — ${esc(m.title)}
            ${m.done ? `<span class="muted small"> · ${esc(T.rc_done)}</span>` : m.overdue ? `<span class="small rc-od"> · ${esc(T.rc_overdue)}</span>` : ""}</div></li>`).join("")}</ol>
          <a class="btn btn-primary btn-sm" href="/${LANG}/booking">${esc(T.btn_book)}</a>
        </aside>
      </div></section>`;
  }

  function bind(r) {
    const sec = root.querySelector(`[data-r="${r.id}"]`);
    const more = sec.querySelector("[data-more]");
    if (more) more.onclick = () => { sec.querySelector("[data-today]").innerHTML = `<h3>${esc(T.rc_today_q)}</h3>${form(r)}`; bindForm(sec, r); };
    bindForm(sec, r);
  }

  function bindForm(sec, r) {
    const f = sec.querySelector("[data-form]");
    if (!f) return;
    const v = f.querySelector("[data-pain-v]");
    f.pain.oninput = () => { v.textContent = f.pain.value; };
    f.onsubmit = async e => {
      e.preventDefault();
      const err = f.querySelector("[data-err]"), btn = f.querySelector("[type=submit]");
      err.textContent = ""; btn.disabled = true;
      const fd = new FormData();
      fd.append("pain", f.pain.value);
      fd.append("swelling", f.querySelector("[name=swelling]:checked").value);
      fd.append("temperature", f.temperature.value);
      fd.append("flags", [...f.querySelectorAll("[name=flag]:checked")].map(x => x.value).join(","));
      fd.append("note", f.note.value);
      [...f.photos.files].slice(0, 3).forEach(file => fd.append("photos", file));
      try {
        const res = await api(`/api/me/recoveries/${r.id}/checkins`, { method: "POST", form: fd });
        await load();
        const today = root.querySelector(`[data-r="${r.id}"] [data-today]`);
        if (today && res.alert) today.insertAdjacentHTML("afterbegin", alertBox(res));
        if (today) today.scrollIntoView({ behavior: "smooth", block: "start" });
      } catch (ex) { err.textContent = errorText(ex); btn.disabled = false; }
    };
  }

  async function load() {
    let list;
    try { list = await api(`/api/me/recoveries?lang=${LANG}`); } catch (_) { return; }
    if (!list.length) { root.innerHTML = ""; return; }
    root.innerHTML = list.map(render).join("");
    list.forEach(bind);
    list.filter(r => r.unread).forEach(r => api(`/api/me/recoveries/${r.id}/read`, { method: "POST" }).catch(() => {}));
  }

  api(`/api/recovery/flags?lang=${LANG}`).then(f => { FLAGS = f; return load(); }).catch(() => {});
})();
