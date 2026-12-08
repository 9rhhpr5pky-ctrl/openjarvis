// Веб-демо: вместо сервера запросы /api/* обрабатывает Python в браузере (Pyodide),
// а ИИ — Claude, встроенный в страницу артефакта.
{
  const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
  const SOURCES = JSON.parse(document.getElementById("py-sources").textContent);
  const loader = document.getElementById("pyLoading");
  const loaderText = document.getElementById("pyLoadingText");
  const step = t => { loaderText.textContent = t; };

  const ready = (async () => {
    step("Загружаю Python в браузер… (≈10 МБ, только при первом открытии)");
    const py = await loadPyodide({ indexURL: PYODIDE });
    step("Подключаю базу данных…");
    await py.loadPackage("sqlite3");
    for (const [name, code] of Object.entries(SOURCES)) py.FS.writeFile(name, code);
    step("Запускаю программу и демо-компанию…");
    py.runPython("import sys; sys.path.insert(0, '.')");
    const wd = py.pyimport("webdemo");
    loader.remove();
    return wd;
  })().catch(e => { step("Не удалось загрузить Python: " + e.message + ". Обновите страницу."); throw e; });

  // ИИ страницы
  // Возможности страницы запрашиваем лениво, при первом использовании.
  const cap = name => (window.claude && window.claude.use ? window.claude.use(name) : Promise.resolve(null)).catch(() => null);
  const TIERS = { report: "complex", ask: "default", classify: "quick", test: "quick" };

  async function askClaude(kind, messages) {
    const sample = await cap("sample");
    if (!sample) throw new Error("ИИ недоступен в этом просмотре. Откройте демо на claude.ai.");
    try {
      const r = await sample(messages, { modelTier: TIERS[kind], cache: false });
      return r.text;
    } catch (e) {
      if (e?.code === "not_granted") throw new Error("Доступ к Claude не разрешён для этой страницы");
      if (e?.code === "rate_limited") throw new Error("Слишком много запросов к Claude, подождите минуту");
      throw new Error("Claude: " + (e?.message || e));
    }
  }

  const reply = (status, data) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });

  async function aiRoute(path, body) {
    const wd = await ready;
    if (path === "/api/ai/test") {
      const text = await askClaude("test", [{ role: "user", content: "Ответь одним словом по-русски: готов?" }]);
      return reply(200, { ok: true, provider: "Claude", reply: text.slice(0, 200) });
    }
    const kind = path.split("/").pop();
    const prep = JSON.parse(wd.ai_prepare(kind, JSON.stringify(body)));
    if (prep.status !== 200) return reply(prep.status, prep.data);
    const texts = [];
    for (const msgs of prep.data.batches) texts.push(await askClaude(kind, msgs));
    const done = JSON.parse(wd.ai_finish(prep.data.token, JSON.stringify(texts)));
    return reply(done.status, done.data);
  }

  const realFetch = window.fetch.bind(window);
  window.fetch = async (input, opts = {}) => {
    if (typeof input !== "string" || !(input.startsWith("/api/") || input.startsWith("/report"))) return realFetch(input, opts);
    const url = new URL(input, "https://demo.local");
    const method = (opts.method || "GET").toUpperCase();
    const body = opts.body ? JSON.parse(opts.body) : {};
    try {
      if (url.pathname.startsWith("/api/ai/") && method === "POST") return await aiRoute(url.pathname, body);
      const wd = await ready;
      const q = Object.fromEntries(url.searchParams);
      const res = JSON.parse(wd.handle(method, url.pathname, JSON.stringify(q), JSON.stringify(body)));
      return reply(res.status, res.data);
    } catch (e) {
      return reply(500, { error: e.message || String(e) });
    }
  };

  // В песочнице артефакта confirm() не работает; данные демо временные.
  window.confirm = () => true;

  // Отчёт и CSV: вместо перехода по ссылке — окно поверх страницы и скачивание.
  async function save(filename, data) {
    const dl = await cap("downloads");
    if (!dl) { toast("Скачивание недоступно в этом просмотре"); return; }
    try { await dl.save({ filename, data }); }
    catch (e) { if (e?.code !== "declined") toast("Не удалось сохранить файл: " + (e?.message || e.code)); }
  }
  const modal = document.getElementById("reportModal");
  document.getElementById("reportClose").onclick = () => modal.classList.add("hidden");
  document.addEventListener("click", async e => {
    const a = e.target.closest("a[href]");
    if (!a) return;
    const href = a.getAttribute("href");
    if (!href.startsWith("/report") && !href.startsWith("/api/findings.csv")) return;
    e.preventDefault();
    const data = await (await fetch(href)).json();
    if (data.error) return toast(data.error);
    if (href.startsWith("/api/findings.csv")) return save(data.filename, data.csv);
    document.getElementById("reportCss").textContent = data.css;
    document.getElementById("reportBody").innerHTML = data.html;
    document.getElementById("reportSave").onclick = () => save(data.filename, data.page);
    modal.classList.remove("hidden");
  }, true);

  // Настройки ИИ в демо не нужны: показываем пояснение вместо них.
  const aiCard = document.querySelector("#tab-settings .card");
  aiCard.classList.add("hidden");
  const note = document.createElement("div");
  note.className = "card";
  note.innerHTML = `<h2>ИИ</h2><p>В демо ИИ-аудитор работает через Claude, встроенного в эту страницу. При первом запросе Claude попросит разрешение. Названия контрагентов и БИН/ИИН перед отправкой заменяются на «Контрагент 1», «Контрагент 2»…, а в ответе подставляются обратно.</p>
    <p class="muted">В установленной программе можно выбрать локальную модель (Ollama, OpenJarvis) — тогда данные не покидают компьютер.</p>
    <button id="demoTestAi">Проверить связь с Claude</button>`;
  aiCard.before(note);
  document.getElementById("demoTestAi").onclick = e => busy(e.target, async () => {
    const r = await api("/api/ai/test", { method: "POST" }); toast("Claude: " + r.reply, 5000);
  });
  document.getElementById("logout").classList.add("hidden");
}
