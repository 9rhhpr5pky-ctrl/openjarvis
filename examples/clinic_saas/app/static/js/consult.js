/* Форма фото-консультации: выбор фото, сжатие на телефоне, отправка. */
(() => {
  const MAX = 6, SIDE = 2000;
  const form = document.getElementById("pc-form");
  const box = document.getElementById("pc-photos"), add = document.getElementById("pc-add");
  const input = document.getElementById("pc-file"), err = document.getElementById("pc-error");
  const btn = document.getElementById("pc-submit");
  const photos = [];  // {blob, url, angle}

  // Сжимаем на устройстве: быстрее загрузка по мобильному интернету.
  async function shrink(file) {
    try {
      const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
      const k = Math.min(1, SIDE / Math.max(bmp.width, bmp.height));
      const c = document.createElement("canvas");
      c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
      c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
      const blob = await new Promise(r => c.toBlob(r, "image/jpeg", 0.88));
      return blob || file;
    } catch (_) { return file; }  // не смогли — отправим как есть, сервер обработает
  }

  // Проверка качества на сервере: подсказать переснять сразу, а не после ответа хирурга.
  async function check(p) {
    try {
      const fd = new FormData(); fd.append("photo", p.blob, "photo.jpg");
      p.issues = (await api("/api/photo-check", { method: "POST", form: fd })).issues;
    } catch (_) { p.issues = []; }
    render();
  }
  function addPhoto(blob, angle) {
    const p = { blob, url: URL.createObjectURL(blob), angle, issues: null };
    photos.push(p); render(); check(p);
  }

  function render() {
    box.querySelectorAll(".pc-thumb").forEach(el => el.remove());
    photos.forEach((p, i) => {
      const el = document.createElement("div");
      el.className = "pc-thumb";
      el.innerHTML = `<img alt="">${p.angle ? `<span class="pc-angle">${esc(T["cam_" + p.angle])}</span>` : ""}<button type="button" aria-label="×">×</button>
        ${p.issues && p.issues.length ? `<span class="pc-q bad">⚠ ${esc(p.issues.map(q => T["q_" + q]).join(", "))}</span>` : p.issues ? `<span class="pc-q ok">✓</span>` : ""}`;
      el.querySelector("img").src = p.url;
      el.querySelector("button").onclick = () => { URL.revokeObjectURL(p.url); photos.splice(i, 1); render(); };
      box.insertBefore(el, add);
    });
    add.hidden = photos.length >= MAX;
    let hint = document.getElementById("pc-qhint");
    if (!hint) { hint = document.createElement("p"); hint.id = "pc-qhint"; hint.className = "pc-qhint"; box.after(hint); }
    hint.textContent = photos.some(p => p.issues && p.issues.length) ? T.q_hint : "";
  }

  input.onchange = async () => {
    err.textContent = "";
    const files = [...input.files].slice(0, MAX - photos.length);
    input.value = "";
    for (const f of files) {
      addPhoto(await shrink(f), "");
    }
  };

  // Съёмка с контуром: ракурс сохраняется вместе с фото.
  document.getElementById("pc-cam").onclick = async () => {
    if (photos.length >= MAX) return;
    const shot = await GuidedCamera.open({ angle: GuidedCamera.ORDER[photos.length % 4] });
    if (shot === "fallback") return input.click();
    if (!shot) return;
    addPhoto(await shrink(shot.blob), shot.angle);
  };

  form.onsubmit = async e => {
    e.preventDefault();
    err.textContent = "";
    if (!photos.length) { err.textContent = T.pc_need_photo; return; }
    if (!form.consent.checked) { err.textContent = T.pc_need_consent; return; }
    if (!form.reportValidity()) return;
    const fd = new FormData();
    fd.append("description", form.description.value);
    fd.append("consent", "true");
    fd.append("lang", LANG);
    if (form.service_id.value) fd.append("service_id", form.service_id.value);
    if (form.doctor_id.value) fd.append("doctor_id", form.doctor_id.value);
    for (const k of ["name", "phone", "password"]) if (form[k]) fd.append(k, form[k].value);
    photos.forEach((p, i) => fd.append("photos", p.blob, `photo-${i + 1}.jpg`));
    fd.append("angles", photos.map(p => p.angle).join(","));
    btn.disabled = true; btn.textContent = T.pc_sending;
    try {
      await api("/api/consultations", { method: "POST", form: fd });
      document.getElementById("pc-panel").innerHTML = `<div class="success"><div class="check-icon">✓</div>
        <h2>${esc(T.pc_sent_title)}</h2><p class="muted">${esc(T.pc_sent)}</p>
        <a class="btn btn-primary" href="/${LANG}/cabinet">${esc(T.to_cabinet)}</a></div>`;
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (ex) {
      err.textContent = errorText(ex);
      btn.disabled = false; btn.textContent = T.pc_send;
    }
  };

  // Если пришли из «Услуг»: ?service=ID
  const svc = new URLSearchParams(location.search).get("service");
  if (svc) form.service_id.value = svc;
})();
