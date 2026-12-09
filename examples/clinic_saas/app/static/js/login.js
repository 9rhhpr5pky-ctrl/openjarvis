(() => {
  const forms = { login: document.getElementById("login-form"), register: document.getElementById("register-form") };
  document.querySelectorAll(".tabs button").forEach(b => b.onclick = () => {
    document.querySelectorAll(".tabs button").forEach(x => x.classList.toggle("active", x === b));
    for (const [k, f] of Object.entries(forms)) f.hidden = k !== b.dataset.tab;
  });
  async function submit(form, path, body) {
    const err = form.querySelector("[data-error]"); err.textContent = "";
    const btn = form.querySelector("[type=submit]"); btn.disabled = true;
    try { await api(path, { method: "POST", body }); const next = new URLSearchParams(location.search).get("next");
      location.href = `/${LANG}/${next && /^(consultation|cabinet)(\?[\w=&-]*)?$/.test(next) ? next : "cabinet"}`; }
    catch (e) { err.textContent = errorText(e); btn.disabled = false; }
  }
  forms.login.onsubmit = e => { e.preventDefault(); const f = e.target;
    submit(f, "/api/auth/login", { login: f.login.value, password: f.password.value }); };
  forms.register.onsubmit = e => { e.preventDefault(); const f = e.target;
    submit(f, "/api/auth/register", { name: f.name.value, phone: f.phone.value, password: f.password.value, lang: LANG }); };
})();
