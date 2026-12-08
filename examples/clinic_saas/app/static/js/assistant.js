/* Чат с AI-ассистентом клиники. */
(() => {
  const KEY = "clinic_chat_session";
  let session = localStorage.getItem(KEY), open = false, busy = false, loaded = false;

  const fab = document.createElement("button");
  fab.className = "chat-fab"; fab.type = "button";
  fab.innerHTML = `<span class="dot"></span>${esc(T.chat_open)}`;
  const box = document.createElement("section");
  box.className = "chat"; box.hidden = true; box.setAttribute("aria-label", T.chat_title);
  box.innerHTML = `
    <div class="chat-head"><div class="av">M</div><div><b>${esc(T.chat_title)}</b><span>${esc(T.chat_status)}</span></div>
      <button type="button" data-close aria-label="close">×</button></div>
    <div class="chat-body" data-body></div>
    <div class="chat-chips" data-chips>${T.chat_chips.map(c => `<button type="button">${esc(c)}</button>`).join("")}</div>
    <form class="chat-form" data-form><textarea rows="1" maxlength="1000" placeholder="${esc(T.chat_placeholder)}"></textarea>
      <button type="submit" aria-label="${esc(T.chat_send)}">➤</button></form>
    <div class="chat-foot">${esc(T.chat_disclaimer)}</div>`;
  document.body.append(fab, box);
  const body = box.querySelector("[data-body]"), form = box.querySelector("[data-form]"), input = form.querySelector("textarea");

  // Ответ ассистента: текст безопасно экранируем, затем делаем ссылки и **жирный**.
  function format(text) {
    return esc(text)
      .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
      .replace(/(^|\s)(\/(?:ru|kk)\/[\w\-/?=&]*)/g, (m, sp, url) => `${sp}<a href="${url}">${location.host}${url}</a>`)
      .replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
  }
  function add(role, text, cls = "") {
    const el = document.createElement("div");
    el.className = `msg ${role === "user" ? "me" : "bot"} ${cls}`;
    if (role === "user") el.textContent = text; else el.innerHTML = format(text);
    body.appendChild(el); body.scrollTop = body.scrollHeight;
    return el;
  }
  async function load() {
    loaded = true;
    add("assistant", T.chat_hello);
    if (!session) return;
    try {
      const h = await api(`/api/assistant/history?session=${encodeURIComponent(session)}`);
      if (h.messages.length) box.querySelector("[data-chips]").hidden = true;
      h.messages.forEach(m => add(m.role, m.text));
    } catch (_) {}
  }
  async function send(text) {
    text = text.trim();
    if (!text || busy) return;
    busy = true; form.querySelector("button").disabled = true;
    box.querySelector("[data-chips]").hidden = true;
    add("user", text); input.value = ""; input.style.height = "";
    const typing = add("assistant", T.chat_typing, "typing");
    try {
      const r = await api("/api/assistant/chat", { method: "POST", body: { session, message: text, lang: LANG } });
      session = r.session; localStorage.setItem(KEY, session);
      typing.remove(); add("assistant", r.reply);
      if (r.booked) add("assistant", "✓ " + T.chat_booked, "note");
    } catch (e) {
      typing.remove(); add("assistant", e.status === 429 ? T.chat_limit : T.chat_error, "note");
    } finally { busy = false; form.querySelector("button").disabled = false; input.focus(); }
  }
  function toggle(v) {
    open = v; box.hidden = !v; fab.hidden = v;
    if (v && !loaded) load();
    if (v && window.innerWidth > 600) input.focus();
  }
  fab.onclick = () => toggle(true);
  box.querySelector("[data-close]").onclick = () => toggle(false);
  box.querySelectorAll("[data-chips] button").forEach(b => b.onclick = () => send(b.textContent));
  form.onsubmit = e => { e.preventDefault(); send(input.value); };
  input.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input.value); } });
  input.addEventListener("input", () => { input.style.height = ""; input.style.height = Math.min(input.scrollHeight, 120) + "px"; });
})();
