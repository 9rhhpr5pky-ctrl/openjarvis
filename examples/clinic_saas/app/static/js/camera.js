/* Съёмка с подсказкой: контур-силуэт для одинакового ракурса и «призрак» прошлого фото.
   GuidedCamera.open({ angle, ghosts: {angle: url} }) → Promise<{ blob, angle } | "fallback" | null> */
(() => {
  const GUIDES = {
    front: `<ellipse cx="150" cy="175" rx="82" ry="112"/><line x1="150" y1="55" x2="150" y2="300"/><line x1="88" y1="160" x2="212" y2="160"/>
      <path d="M40 400 Q60 320 115 300 M260 400 Q240 320 185 300"/>`,
    three_quarter: `<ellipse cx="160" cy="175" rx="74" ry="112"/><path d="M132 62 Q118 175 136 290"/><line x1="96" y1="160" x2="218" y2="160"/>
      <path d="M50 400 Q70 320 125 300 M262 400 Q245 320 192 300"/>`,
    profile_left: `<path d="M205 65 C130 55 95 115 98 158 L82 196 L99 206 L95 232 Q103 262 132 276 L172 282 C218 272 238 222 232 160 C230 108 226 78 205 65 Z"/>
      <path d="M150 282 L150 400"/>`,
    body: `<path d="M118 40 Q150 28 182 40 L190 82 Q246 96 252 150 L242 258 Q232 300 214 330 L210 398 M90 398 L86 330 Q68 300 58 258 L48 150 Q54 96 110 82 Z"/>`,
  };
  GUIDES.profile_right = `<g transform="translate(300 0) scale(-1 1)">${GUIDES.profile_left}</g>`;
  const ORDER = ["front", "three_quarter", "profile_left", "profile_right", "body"];

  function open({ angle = "front", ghosts = {} } = {}) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return Promise.resolve("fallback");
    return new Promise(resolve => {
      let stream = null, facing = "user", ghostOn = true, current = ORDER.includes(angle) ? angle : "front";
      const el = document.createElement("div");
      el.className = "cam";
      el.innerHTML = `<div class="cam-stage"><video playsinline autoplay muted></video><img class="cam-ghost" alt="">
          <svg viewBox="0 0 300 400" preserveAspectRatio="xMidYMid meet" class="cam-guide"></svg></div>
        <div class="cam-top"><button type="button" class="cam-x" aria-label="×">×</button><span class="cam-hint"></span></div>
        <div class="cam-bottom">
          <div class="cam-angles">${ORDER.map(a => `<button type="button" data-a="${a}">${esc(T["cam_" + a])}</button>`).join("")}</div>
          <div class="cam-controls"><button type="button" class="cam-flip" aria-label="flip">⟲</button>
            <button type="button" class="cam-shot" aria-label="photo"></button>
            <button type="button" class="cam-ghost-btn" aria-label="ghost">◐</button></div></div>`;
      document.body.appendChild(el);
      document.body.style.overflow = "hidden";
      const video = el.querySelector("video"), ghost = el.querySelector(".cam-ghost"), svg = el.querySelector("svg");
      const hint = el.querySelector(".cam-hint");

      function paint() {
        svg.innerHTML = GUIDES[current];
        el.querySelectorAll("[data-a]").forEach(b => b.classList.toggle("on", b.dataset.a === current));
        const g = ghosts[current];
        ghost.hidden = !(g && ghostOn);
        if (g) ghost.src = g;
        el.querySelector(".cam-ghost-btn").hidden = !g;
        hint.textContent = g && ghostOn ? T.cam_hint_ghost : T.cam_hint;
        el.classList.toggle("mirror", facing === "user");
      }
      async function start() {
        if (stream) stream.getTracks().forEach(t => t.stop());
        try {
          stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: facing, width: { ideal: 1920 }, height: { ideal: 1920 } }, audio: false });
          video.srcObject = stream; paint();
        } catch (_) { done("fallback"); }
      }
      function done(result) {
        if (stream) stream.getTracks().forEach(t => t.stop());
        el.remove(); document.body.style.overflow = "";
        resolve(result);
      }
      el.querySelector(".cam-x").onclick = () => done(null);
      el.querySelectorAll("[data-a]").forEach(b => b.onclick = () => { current = b.dataset.a; paint(); });
      el.querySelector(".cam-flip").onclick = () => { facing = facing === "user" ? "environment" : "user"; start(); };
      el.querySelector(".cam-ghost-btn").onclick = () => { ghostOn = !ghostOn; paint(); };
      el.querySelector(".cam-shot").onclick = () => {
        if (!video.videoWidth) return;
        const c = document.createElement("canvas");
        c.width = video.videoWidth; c.height = video.videoHeight;
        c.getContext("2d").drawImage(video, 0, 0);  // сохраняем без зеркала — как видят другие
        c.toBlob(blob => done(blob ? { blob, angle: current } : null), "image/jpeg", 0.9);
      };
      start();
    });
  }

  window.GuidedCamera = { open, ORDER };
})();
