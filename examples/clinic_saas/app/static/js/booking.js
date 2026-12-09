/* Мастер онлайн-записи: услуга → хирург → дата и время → контакты. */
(() => {
  const panel = document.getElementById("panel");
  const params = new URLSearchParams(location.search);
  const st = { step: 1, services: [], doctors: [], service: null, doctor: null, date: null, time: null,
               weekStart: null, me: null, presetDoctor: Number(params.get("doctor")) || null };

  function setStep(n) {
    st.step = n;
    document.querySelectorAll("#steps li").forEach(li => {
      const s = Number(li.dataset.step);
      li.className = s === n ? "active" : s < n ? "done" : "";
    });
    updateSummary();
    ({ 1: renderServices, 2: renderDoctors, 3: renderCalendar, 4: renderForm })[n]();
    if (window.innerWidth < 960 && n > 1) panel.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function updateSummary() {
    const set = (k, v) => document.querySelector(`[data-sum="${k}"]`).textContent = v || "—";
    set("service", st.service && st.service.name);
    set("doctor", st.doctor && st.doctor.name);
    set("when", st.date && st.time ? `${humanDate(st.date)}, ${st.time}` : st.date ? humanDate(st.date) : "");
  }

  // --- Шаг 1: услуга
  function renderServices() {
    let html = `<h2>${esc(T.choose_service)}</h2><div class="options">`;
    let cat = null;
    for (const s of st.services) {
      if (s.category !== cat) { cat = s.category; html += `<div class="opt-cat">${esc(cat)}</div>`; }
      html += `<button class="option ${st.service && st.service.id === s.id ? "selected" : ""}" data-id="${s.id}">
        <span><span class="o-title">${esc(s.name)}</span><br><span class="o-sub">${esc(s.duration ? T.duration + ": " + s.duration : "")}</span></span>
        <span class="o-price">${esc(priceText(s))}</span></button>`;
    }
    panel.innerHTML = html + "</div>";
    panel.querySelectorAll(".option").forEach(b => b.onclick = () => pickService(Number(b.dataset.id)));
  }

  async function pickService(id) {
    st.service = st.services.find(s => s.id === id);
    st.doctor = null; st.date = null; st.time = null;
    st.doctors = await api(`/api/doctors?lang=${LANG}&service_id=${id}`);
    const preset = st.doctors.find(d => d.id === st.presetDoctor);
    if (preset) { st.doctor = preset; st.presetDoctor = null; return setStep(3); }
    if (st.doctors.length === 1) { st.doctor = st.doctors[0]; return setStep(3); }
    setStep(2);
  }

  // --- Шаг 2: хирург
  function renderDoctors() {
    let html = `<h2>${esc(T.choose_doctor)}</h2><p class="muted small">${esc(T.any_doctor_note)}</p><div class="options">`;
    for (const d of st.doctors) {
      html += `<button class="option ${st.doctor && st.doctor.id === d.id ? "selected" : ""}" data-id="${d.id}">
        <span class="row"><span class="mini-avatar">${esc(initials(d.name))}</span>
        <span><span class="o-title">${esc(d.name)}</span><br><span class="o-sub">${esc(d.title)} · ${esc(T.experience)} ${d.experience} ${esc(T.years)}</span></span></span>
        <span>→</span></button>`;
    }
    panel.innerHTML = html + `</div><div class="actions"><button class="btn-link" data-back>← ${esc(T.back)}</button></div>`;
    panel.querySelectorAll(".option").forEach(b => b.onclick = () => {
      st.doctor = st.doctors.find(d => d.id === Number(b.dataset.id));
      st.date = null; st.time = null; setStep(3);
    });
    panel.querySelector("[data-back]").onclick = () => setStep(1);
  }

  // --- Шаг 3: календарь и слоты
  function mondayOf(d) { const x = new Date(d); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; }

  async function renderCalendar() {
    if (!st.weekStart) st.weekStart = mondayOf(new Date());
    const start = isoDate(st.weekStart);
    panel.innerHTML = `<h2>${esc(T.choose_date)}</h2><p class="muted">${esc(T.loading)}</p>`;
    const days = await api(`/api/availability?doctor_id=${st.doctor.id}&start=${start}&days=14`);
    const byDate = Object.fromEntries(days.map(d => [d.date, d]));
    const thisMonday = mondayOf(new Date());
    const end = new Date(st.weekStart); end.setDate(end.getDate() + 13);
    const monthTitle = T.months_nom[st.weekStart.getMonth()] + (end.getMonth() !== st.weekStart.getMonth() ? " – " + T.months_nom[end.getMonth()] : "") + " " + end.getFullYear();

    let grid = "";
    for (let i = 0; i < 14; i++) {
      const d = new Date(st.weekStart); d.setDate(d.getDate() + i);
      const iso = isoDate(d), info = byDate[iso];
      if (!info) { grid += `<div class="day closed"><div class="wd">${weekday(d)}</div><div class="dn">${d.getDate()}</div></div>`; continue; }
      const cls = info.status === "free" ? "free" : info.status === "booked" ? "busy" : "closed";
      const label = info.free ? `${info.free} ${T.free_slots}` : info.total ? T.legend_booked : T.day_off;
      grid += `<button class="day ${cls} ${st.date === iso ? "selected" : ""}" data-date="${iso}" ${info.free ? "" : "disabled"}>
        <div class="wd">${weekday(d)}</div><div class="dn">${d.getDate()}</div><div class="fc">${esc(label)}</div></button>`;
    }
    const lastAvailable = days.length && days[days.length - 1].date;
    panel.innerHTML = `
      <h2>${esc(T.choose_date)}</h2>
      <div class="cal-head"><b>${esc(monthTitle)}</b>
        <div class="cal-nav"><button data-nav="-1" ${st.weekStart <= thisMonday ? "disabled" : ""} aria-label="prev">‹</button>
        <button data-nav="1" ${days.length < 14 && lastAvailable ? "disabled" : ""} aria-label="next">›</button></div></div>
      <div class="days">${grid}</div>
      <div class="legend"><span><i class="l-free"></i>${esc(T.legend_free)}</span><span><i class="l-booked"></i>${esc(T.legend_booked)}</span></div>
      <div id="times"></div>
      <p class="wl-hint">${esc(T.wl_hint)} <a href="/${LANG}/cabinet?wait=${st.doctor.id}-${st.service ? st.service.id : ""}#waitlist">${esc(T.wl_join)} →</a></p>
      <div class="actions"><button class="btn-link" data-back>← ${esc(T.back)}</button>
        <button class="btn btn-primary" id="next" ${st.time ? "" : "disabled"}>${esc(T.step_contacts)} →</button></div>`;
    panel.querySelectorAll("[data-nav]").forEach(b => b.onclick = () => {
      st.weekStart.setDate(st.weekStart.getDate() + 14 * Number(b.dataset.nav)); renderCalendar();
    });
    panel.querySelectorAll(".day[data-date]").forEach(b => b.onclick = () => {
      st.date = b.dataset.date; st.time = null;
      panel.querySelectorAll(".day").forEach(x => x.classList.toggle("selected", x === b));
      updateSummary(); loadTimes();
    });
    panel.querySelector("[data-back]").onclick = () => setStep(st.doctors.length > 1 ? 2 : 1);
    panel.querySelector("#next").onclick = () => setStep(4);
    if (st.date && byDate[st.date]) loadTimes();
  }

  async function loadTimes() {
    const box = document.getElementById("times");
    box.innerHTML = `<div class="subhead">${esc(T.choose_time)} · ${esc(humanDate(st.date))}</div><p class="muted">${esc(T.loading)}</p>`;
    const slots = await api(`/api/slots?doctor_id=${st.doctor.id}&date=${st.date}`);
    const free = slots.filter(s => s.status === "free");
    let html = `<div class="subhead">${esc(T.choose_time)} · ${esc(humanDate(st.date))}</div>`;
    if (!free.length) html += `<p class="muted">${esc(T.no_slots)}</p>`;
    html += `<div class="times">` + slots.map(s =>
      `<button class="slot ${s.status} ${st.time === s.time ? "selected" : ""}" data-time="${s.time}" ${s.status === "free" ? "" : "disabled"}
        title="${s.status === "free" ? esc(T.legend_free) : esc(T.legend_booked)}">${s.time}</button>`).join("") + `</div>`;
    box.innerHTML = html;
    box.querySelectorAll(".slot:not([disabled])").forEach(b => b.onclick = () => {
      st.time = b.dataset.time;
      box.querySelectorAll(".slot").forEach(x => x.classList.toggle("selected", x === b));
      document.getElementById("next").disabled = false;
      updateSummary();
    });
  }

  // --- Шаг 4: контакты
  function renderForm() {
    const me = st.me && st.me.role === "client" ? st.me : null;
    panel.innerHTML = `
      <h2>${esc(T.step_contacts)}</h2>
      <form class="form" id="bform" novalidate>
        <div class="field"><label>${esc(T.your_name)}</label><input name="name" autocomplete="name" required minlength="2" maxlength="100" value="${esc(me ? me.name : "")}"></div>
        <div class="field"><label>${esc(T.your_phone)}</label><input name="phone" type="tel" autocomplete="tel" placeholder="+7 7XX XXX XX XX" required value="${esc(me ? me.login : "")}"></div>
        <div class="field"><label>${esc(T.comment)}</label><textarea name="comment" rows="3" maxlength="1000"></textarea></div>
        ${me ? "" : `<label class="check"><input type="checkbox" name="create"> ${esc(T.create_account)}</label>
        <div class="field" id="pw" hidden><label>${esc(T.password)}</label><input name="password" type="password" autocomplete="new-password" minlength="6" placeholder="${esc(T.password_hint)}"></div>`}
        ${/консульт|кеңес/i.test(st.service.name) ? `<label class="check"><input type="checkbox" name="video"> ${esc(T.video_option)}</label>` : ""}
        <label class="check"><input type="checkbox" name="consent" required> ${esc(T.consent)}</label>
        <div class="error" id="err"></div>
        <div class="actions"><button type="button" class="btn-link" data-back>← ${esc(T.back)}</button>
          <button class="btn btn-gold" type="submit">${esc(T.confirm_booking)}</button></div>
      </form>`;
    const f = panel.querySelector("#bform");
    if (f.create) f.create.onchange = () => { panel.querySelector("#pw").hidden = !f.create.checked; };
    panel.querySelector("[data-back]").onclick = () => setStep(3);
    f.onsubmit = async e => {
      e.preventDefault();
      const err = panel.querySelector("#err"); err.textContent = "";
      if (f.name.value.trim().length < 2) { err.textContent = T.your_name; return f.name.focus(); }
      if (f.phone.value.replace(/\D/g, "").length < 10) { err.textContent = T.err_phone; return f.phone.focus(); }
      if (!f.consent.checked) { err.textContent = T.consent; return; }
      if (f.create && f.create.checked && f.password.value.length < 6) { err.textContent = T.err_password; return f.password.focus(); }
      const btn = f.querySelector("[type=submit]"); btn.disabled = true;
      try {
        const res = await api("/api/appointments", { method: "POST", body: {
          service_id: st.service.id, doctor_id: st.doctor.id, date: st.date, time: st.time,
          name: f.name.value, phone: f.phone.value, comment: f.comment.value, consent: true, lang: LANG,
          password: f.create && f.create.checked ? f.password.value : null, video: !!(f.video && f.video.checked) } });
        renderSuccess(!!me || (f.create && f.create.checked), res.video_url);
      } catch (ex) {
        err.textContent = errorText(ex); btn.disabled = false;
        if (ex.code === "slot_taken") { st.time = null; setTimeout(() => setStep(3), 1500); }
      }
    };
  }

  function renderSuccess(hasCabinet, videoUrl) {
    document.querySelectorAll("#steps li").forEach(li => li.className = "done");
    panel.innerHTML = `<div class="success"><div class="check-icon">✓</div><h2>${esc(T.booking_ok_title)}</h2>
      <p><b>${esc(st.service.name)}</b><br>${esc(st.doctor.name)}<br>${esc(humanDate(st.date))}, ${st.time}</p>
      <p class="muted">${esc(T.booking_ok_text)}</p>
      ${videoUrl ? `<p class="video-note">🎥 ${esc(T.video_ok)}<br><a href="${esc(videoUrl)}" target="_blank" rel="noopener">${esc(videoUrl)}</a></p>` : ""}
      <div class="actions" style="justify-content:center">
        ${hasCabinet ? `<a class="btn btn-primary" href="/${LANG}/cabinet">${esc(T.to_cabinet)}</a>` : ""}
        <a class="btn btn-ghost" href="/${LANG}/booking">${esc(T.book_more)}</a></div></div>`;
  }

  (async () => {
    try {
      [st.services, st.me] = await Promise.all([api(`/api/services?lang=${LANG}`), api("/api/me")]);
      const pre = Number(params.get("service"));
      if (pre && st.services.some(s => s.id === pre)) return pickService(pre);
      setStep(1);
    } catch (e) { panel.innerHTML = `<p class="error">${esc(T.err_generic)}</p>`; }
  })();
})();
