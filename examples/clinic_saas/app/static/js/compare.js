/* Сравнение двух фото шторкой: openCompare(items, labels).
   items: [{ url, label, angle }], labels: { title, before, after, close } */
(() => {
  const css = `.cmp-bg{position:fixed;inset:0;background:rgba(15,13,11,.92);z-index:1000;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:14px;gap:12px}
.cmp-head{display:flex;gap:10px;align-items:center;width:min(560px,100%);color:#fff;font:600 14px Montserrat,sans-serif}
.cmp-head b{flex:1}.cmp-head button{background:none;border:1px solid #fff6;color:#fff;border-radius:999px;width:36px;height:36px;font-size:20px;cursor:pointer}
.cmp-sel{display:grid;grid-template-columns:1fr 1fr;gap:8px;width:min(560px,100%)}
.cmp-sel select{width:100%;padding:9px 10px;border-radius:10px;border:0;font:13px Montserrat,sans-serif}
.cmp-box{position:relative;width:min(560px,100%);aspect-ratio:3/4;max-height:68vh;border-radius:14px;overflow:hidden;background:#222;user-select:none;touch-action:none}
.cmp-box img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;pointer-events:none}
.cmp-line{position:absolute;top:0;bottom:0;width:2px;background:#fff;box-shadow:0 0 6px #0008;pointer-events:none}
.cmp-line:after{content:"⇆";position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:34px;height:34px;border-radius:50%;background:#fff;color:#222;display:grid;place-items:center;font-size:16px}
.cmp-tag{position:absolute;top:10px;padding:3px 10px;border-radius:999px;background:#000a;color:#fff;font:600 11px Montserrat,sans-serif}`;
  let injected = false;
  const e = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  window.openCompare = function (items, L) {
    if (!items || items.length < 2) return;
    if (!injected) { const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st); injected = true; }
    // По умолчанию: самое раннее и самое позднее фото одного ракурса.
    const last = items[items.length - 1];
    let a = items.findIndex(x => x.angle === last.angle), b = items.length - 1;
    if (a === b) a = 0;
    const opts = sel => items.map((x, i) => `<option value="${i}" ${i === sel ? "selected" : ""}>${e(x.label)}</option>`).join("");
    const bg = document.createElement("div");
    bg.className = "cmp-bg";
    bg.innerHTML = `<div class="cmp-head"><b>${e(L.title)}</b><button type="button" data-x>×</button></div>
      <div class="cmp-sel"><select data-a>${opts(a)}</select><select data-b>${opts(b)}</select></div>
      <div class="cmp-box"><img data-ib alt=""><img data-ia alt=""><div class="cmp-line"></div>
        <span class="cmp-tag" style="left:10px">${e(L.before)}</span><span class="cmp-tag" style="right:10px">${e(L.after)}</span></div>`;
    document.body.appendChild(bg);
    const box = bg.querySelector(".cmp-box"), ia = bg.querySelector("[data-ia]"), ib = bg.querySelector("[data-ib]"), line = bg.querySelector(".cmp-line");
    let pos = 50;
    const set = p => { pos = Math.max(0, Math.min(100, p)); ia.style.clipPath = `inset(0 ${100 - pos}% 0 0)`; line.style.left = pos + "%"; };
    const load = () => { ia.src = items[bg.querySelector("[data-a]").value].url; ib.src = items[bg.querySelector("[data-b]").value].url; };
    bg.querySelector("[data-a]").onchange = load; bg.querySelector("[data-b]").onchange = load;
    const move = e => { const r = box.getBoundingClientRect(); set(((e.clientX - r.left) / r.width) * 100); };
    box.addEventListener("pointerdown", e => { box.setPointerCapture(e.pointerId); move(e); });
    box.addEventListener("pointermove", e => { if (e.buttons || e.pointerType === "touch") move(e); });
    const close = () => { bg.remove(); document.removeEventListener("keydown", onKey); };
    const onKey = e => { if (e.key === "Escape") close(); if (e.key === "ArrowLeft") set(pos - 5); if (e.key === "ArrowRight") set(pos + 5); };
    document.addEventListener("keydown", onKey);
    bg.querySelector("[data-x]").onclick = close;
    load(); set(50);
  };
})();
