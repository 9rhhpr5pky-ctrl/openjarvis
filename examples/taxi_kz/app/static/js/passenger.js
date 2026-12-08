/* Приложение пассажира: вход по SMS → маршрут и тариф → отслеживание заказа. */
(() => {
  const $ = (id) => document.getElementById(id);
  const state = {
    user: null, cities: [], city: null,
    from: null, to: null,          // {lat, lng, addr}
    target: "from",                // какую точку ставим кликом по карте
    quote: null, tariff: "econom",
    order: null, poll: null, ratedStars: 0,
  };
  let map, mFrom, mTo, mCar, routeLine;

  function show(view) {
    for (const v of ["login", "order", "active", "history"]) $("v-" + v).hidden = v !== view;
  }

  // --- Город и карта -------------------------------------------------------
  async function init() {
    state.cities = await api("/api/cities");
    const saved = localStorage.getItem("city");
    state.city = state.cities.find(c => c.slug === saved) || state.cities[0];
    const sel = $("city-select");
    sel.innerHTML = state.cities.map(c => `<option value="${c.slug}">${esc(c.name)}</option>`).join("");
    sel.value = state.city.slug;
    sel.onchange = () => {
      state.city = state.cities.find(c => c.slug === sel.value);
      localStorage.setItem("city", state.city.slug);
      state.from = state.to = null;
      $("from-input").value = $("to-input").value = "";
      map.setView([state.city.lat, state.city.lng], 13);
      redrawPoints(); loadPlaces(); requote();
    };
    map = createMap("map", [state.city.lat, state.city.lng]);
    map.on("click", (e) => setPoint(state.target, e.latlng.lat, e.latlng.lng, null, true));
    bindOrderForm();
    bindLogin();
    const me = await api("/api/me");
    state.user = me.user && me.user.role === "passenger" ? me.user : null;
    if (!state.user) { show("login"); return; }
    await loadCurrent();
  }

  // --- Вход ----------------------------------------------------------------
  function bindLogin() {
    let phone = "";
    $("otp-form").onsubmit = async (e) => {
      e.preventDefault();
      $("login-error").hidden = true;
      try {
        const r = await api("/api/auth/otp", { method: "POST", body: { phone: e.target.phone.value } });
        phone = r.phone;
        $("otp-form").hidden = true; $("code-form").hidden = false;
        if (r.demo_code) { $("demo-code").textContent = fmt(T.demo_code, { code: r.demo_code }); $("demo-code").hidden = false; }
        $("code-form").code.focus();
      } catch (ex) { $("login-error").textContent = errorText(ex); $("login-error").hidden = false; }
    };
    $("code-form").onsubmit = async (e) => {
      e.preventDefault();
      $("login-error").hidden = true;
      try {
        const r = await api("/api/auth/verify", { method: "POST",
          body: { phone, code: e.target.code.value, name: $("otp-form").name.value } });
        state.user = r.user;
        location.reload();
      } catch (ex) { $("login-error").textContent = errorText(ex); $("login-error").hidden = false; }
    };
    $("change-phone").onclick = () => { $("otp-form").hidden = false; $("code-form").hidden = true; $("demo-code").hidden = true; };
  }

  // --- Форма заказа --------------------------------------------------------
  function bindOrderForm() {
    for (const which of ["from", "to"]) {
      attachSuggest($(which + "-input"), {
        cityId: () => state.city.id,
        onPick: (p) => { setPoint(which, p.lat, p.lng, $(which + "-input").value); map.panTo([p.lat, p.lng]); },
      });
    }
    document.querySelectorAll(".route-row").forEach(row => {
      row.querySelector("input").addEventListener("focus", () => setTarget(row.dataset.target));
    });
    $("from-input").addEventListener("input", (e) => { if (state.from) state.from.addr = e.target.value; });
    $("to-input").addEventListener("input", (e) => { if (state.to) state.to.addr = e.target.value; });
    $("clear-to").onclick = () => { state.to = null; $("to-input").value = ""; redrawPoints(); requote(); };
    $("locate-btn").onclick = () => {
      if (!navigator.geolocation) return;
      navigator.geolocation.getCurrentPosition(
        (p) => { setPoint("from", p.coords.latitude, p.coords.longitude, null, true); map.setView([p.coords.latitude, p.coords.longitude], 15); },
        () => toast(T.drv_geo_hint), { enableHighAccuracy: true, timeout: 8000 });
    };
    $("order-btn").onclick = createOrder;
    $("history-btn").onclick = openHistory;
    $("history-close").onclick = () => show("order");
    setTarget("from");
  }

  function setTarget(t) {
    state.target = t;
    document.querySelectorAll(".route-row").forEach(r => r.classList.toggle("picking", r.dataset.target === t));
    $("pick-target").textContent = t === "from" ? T.where_from : T.where_to;
  }

  async function loadPlaces() {
    const places = await api(`/api/places?city_id=${state.city.id}`);
    $("places").innerHTML = places.map((p, i) => `<button type="button" data-i="${i}">${esc(p.name)}</button>`).join("");
    $("places").querySelectorAll("button").forEach(b => b.onclick = () => {
      const p = places[+b.dataset.i];
      setPoint(state.target, p.lat, p.lng, p.name);
      map.panTo([p.lat, p.lng]);
    });
  }

  // lookup=true: точка поставлена на карте — спрашиваем адрес у геокодера.
  function setPoint(which, lat, lng, addr, lookup = false) {
    const input = $(which + "-input");
    const name = addr || `${T.point_on_map} ${lat.toFixed(4)}, ${lng.toFixed(4)}`;
    const point = { lat, lng, addr: name };
    state[which] = point;
    input.value = name;
    redrawPoints();
    if (which === "from") setTarget("to");
    requote();
    if (lookup) reverseAddress(lat, lng).then((a) => {
      if (a && state[which] === point) { point.addr = a; input.value = a; }  // точку не успели сменить
    });
  }

  function redrawPoints() {
    mFrom = setMarker(map, mFrom, state.from && [state.from.lat, state.from.lng], ICONS.from());
    mTo = setMarker(map, mTo, state.to && [state.to.lat, state.to.lng], ICONS.to());
    if (!(state.from && state.to)) routeLine = drawRoute(map, routeLine, null);
  }

  function showRoute(path, source, fit) {
    routeLine = drawRoute(map, routeLine, path, source);
    if (routeLine && fit) map.fitBounds(routeLine.getBounds(), { padding: [50, 50], maxZoom: 15 });
  }

  let quoteSeq = 0;
  async function requote() {
    const seq = ++quoteSeq;
    if (!state.from) { renderTariffs(null); return; }
    const body = { city_id: state.city.id, from_lat: state.from.lat, from_lng: state.from.lng };
    if (state.to) Object.assign(body, { to_lat: state.to.lat, to_lng: state.to.lng });
    try {
      const q = await api("/api/quote", { method: "POST", body });
      if (seq !== quoteSeq) return;
      renderTariffs(q);
      if (state.to) showRoute(q.route.path, q.route.source, true);
    } catch (ex) { toast(errorText(ex)); }
  }

  function renderTariffs(q) {
    state.quote = q;
    const meta = [];
    if (q && q.distance_km) meta.push(`<span class="badge">${fmt(T.trip_estimate, { km: q.distance_km, min: q.duration_min })}</span>`);
    if (q && q.surge > 1) meta.push(`<span class="badge badge-surge">${fmt(T.surge, { k: q.surge })}</span>`);
    if (q && q.night) meta.push(`<span class="badge">${T.night}</span>`);
    $("trip-meta").innerHTML = meta.join("");
    if (!q) { $("tariffs").innerHTML = `<p class="hint">${T.err_from}</p>`; $("order-btn").disabled = true; return; }
    if (!q.tariffs.some(t => t.code === state.tariff)) state.tariff = q.tariffs[0].code;
    $("tariffs").innerHTML = q.tariffs.map(t => `
      <button type="button" class="tariff ${t.eta_min ? "" : "unavailable"}" role="radio" aria-checked="${t.code === state.tariff}" data-code="${t.code}">
        <b>${esc(t.name)}</b>
        <div class="price">${state.to ? money(t.price) : (LANG === "kk" ? money(t.price) + " " + T.price_from : T.price_from + " " + money(t.price))}</div>
        <small class="eta">${t.eta_min ? fmt(T.eta, { n: t.eta_min }) : T.no_cars}</small>
        <small>${fmt(T.seats, { n: t.seats })}</small>
      </button>`).join("");
    $("tariffs").querySelectorAll(".tariff").forEach(b => b.onclick = () => { state.tariff = b.dataset.code; renderTariffs(state.quote); });
    $("order-btn").disabled = false;
    const sel = q.tariffs.find(t => t.code === state.tariff);
    $("order-btn").textContent = `${T.btn_order} · ${money(sel.price)}`;
  }

  async function createOrder() {
    $("order-error").hidden = true;
    if (!state.from) { $("order-error").textContent = T.err_from; $("order-error").hidden = false; return; }
    const body = {
      city_id: state.city.id, tariff: state.tariff,
      from_addr: $("from-input").value.trim() || state.from.addr, from_lat: state.from.lat, from_lng: state.from.lng,
      payment: $("payment").value, comment: $("comment").value,
    };
    if (state.to) Object.assign(body, { to_addr: $("to-input").value.trim() || state.to.addr, to_lat: state.to.lat, to_lng: state.to.lng });
    $("order-btn").disabled = true;
    try {
      state.order = await api("/api/orders", { method: "POST", body });
      renderActive(); startPolling();
    } catch (ex) {
      $("order-error").textContent = errorText(ex); $("order-error").hidden = false;
      if (ex.code === "has_active") loadCurrent();
    } finally { $("order-btn").disabled = false; }
  }

  // --- Активный заказ ------------------------------------------------------
  async function loadCurrent() {
    const r = await api("/api/orders/current");
    if (r.order) { state.order = r.order; renderActive(); startPolling(); }
    else { show("order"); loadPlaces(); requote(); }
  }

  function startPolling() {
    clearInterval(state.poll);
    state.poll = setInterval(async () => {
      try {
        state.order = await api(`/api/orders/${state.order.id}`);
        renderActive();
        if (["completed", "cancelled"].includes(state.order.status)) clearInterval(state.poll);
      } catch (_) {}
    }, 3000);
  }

  function renderActive() {
    const o = state.order;
    show("active");
    $("status-title").textContent = statusName(o.status);
    $("status-pulse").className = "pulse" + (o.status === "completed" ? " done" : o.status === "cancelled" ? " cancelled" : "");
    let sub = "";
    if (o.status === "accepted" && o.eta_min) sub = fmt(T.arrives_in, { n: o.eta_min });
    if (o.status === "arrived") sub = fmt(T.free_wait, { n: o.free_wait_min });
    if (o.status === "cancelled") sub = o.cancelled_by === "system" ? T.cancelled_system : o.cancelled_by === "dispatch" ? T.cancelled_dispatch : "";
    if (o.status === "searching") sub = `${esc(o.tariff_name)} · ${money(o.price)}`;
    $("status-sub").textContent = sub;

    const d = o.driver;
    $("driver-card").hidden = !d;
    if (d) {
      $("driver-card").innerHTML = `
        <div class="avatar">${esc(initials(d.name))}</div>
        <div style="flex:1">
          <b>${esc(d.name)}</b> ${d.rating ? `<span class="badge">★ ${d.rating}</span>` : ""}<br>
          ${d.car ? `<span class="muted">${esc(d.car.color)} ${esc(d.car.make)} ${esc(d.car.model)}</span><br><span class="plate">${esc(d.car.plate)}</span>` : ""}
        </div>
        ${["accepted", "arrived", "in_trip"].includes(o.status) ? `<a class="btn btn-ghost btn-sm" href="tel:${esc(d.phone)}">${T.btn_call}</a>` : ""}`;
    }

    const lines = [
      `<div class="line"><span><span class="dot dot-from" style="display:inline-block"></span> ${esc(o.from_addr)}</span></div>`,
    ];
    if (o.to_addr) lines.push(`<div class="line"><span><span class="dot dot-to" style="display:inline-block"></span> ${esc(o.to_addr)}</span></div>`);
    lines.push(`<div class="line"><span>${esc(o.tariff_name)} · ${payName(o.payment)}</span><span>${money(o.price)}</span></div>`);
    if (o.wait_fee) lines.push(`<div class="line"><span>${T.wait_fee}</span><span>${money(o.wait_fee)}</span></div>`);
    lines.push(`<div class="line"><span>${o.status === "completed" ? T.total : T.price_fixed}</span><span>${money(o.final_price || o.price + o.wait_fee)}</span></div>`);
    $("trip-summary").innerHTML = lines.join("");

    const acts = $("active-actions");
    if (["searching", "accepted", "arrived"].includes(o.status)) {
      acts.innerHTML = `<button class="btn btn-danger btn-block" id="cancel-btn">${T.btn_cancel_order}</button>`;
      $("cancel-btn").onclick = async () => {
        try { state.order = await api(`/api/orders/${o.id}/cancel`, { method: "POST" }); renderActive(); }
        catch (ex) { toast(errorText(ex)); }
      };
    } else if (o.status === "completed") {
      acts.innerHTML = o.rating ? `<p class="badge badge-ok" style="text-align:center">${T.rate_thanks}</p>`
        : `<p style="text-align:center;margin:0">${T.rate_trip}</p><div class="stars" id="stars">${[1, 2, 3, 4, 5].map(i => `<button type="button" data-s="${i}" aria-label="${i}">★</button>`).join("")}</div>`;
      acts.innerHTML += `<button class="btn btn-primary btn-block" id="again-btn">${T.new_order}</button>`;
      document.querySelectorAll("#stars button").forEach(b => b.onclick = async () => {
        try { state.order = await api(`/api/orders/${o.id}/rate`, { method: "POST", body: { stars: +b.dataset.s } }); renderActive(); }
        catch (ex) { toast(errorText(ex)); }
      });
      $("again-btn").onclick = resetOrder;
    } else if (o.status === "cancelled") {
      acts.innerHTML = `<button class="btn btn-primary btn-block" id="again-btn">${T.new_order}</button>`;
      $("again-btn").onclick = resetOrder;
    } else acts.innerHTML = "";

    // карта
    state.from = { lat: o.from_lat, lng: o.from_lng, addr: o.from_addr };
    state.to = o.to_lat != null ? { lat: o.to_lat, lng: o.to_lng, addr: o.to_addr } : null;
    mFrom = setMarker(map, mFrom, [o.from_lat, o.from_lng], ICONS.from());
    mTo = setMarker(map, mTo, state.to && [o.to_lat, o.to_lng], ICONS.to());
    if (state.routeFor !== o.id) { state.routeFor = o.id; showRoute(o.route_path, o.route_source, !o.driver); }
    // после посадки показываем весь маршрут целиком
    if (o.status === "in_trip" && routeLine && state.tripFitFor !== o.id) {
      state.tripFitFor = o.id;
      map.fitBounds(routeLine.getBounds(), { padding: [60, 60], maxZoom: 16 });
    }
    const showCar = d && d.lat != null && ["accepted", "arrived", "in_trip"].includes(o.status);
    mCar = setMarker(map, mCar, showCar ? [d.lat, d.lng] : null, ICONS.car());
    // один раз показать на карте и машину, и точку подачи
    if (showCar && state.fittedFor !== o.id) {
      state.fittedFor = o.id;
      map.fitBounds(L.latLngBounds([[d.lat, d.lng], [o.from_lat, o.from_lng]]), { padding: [60, 60], maxZoom: 16 });
    }
  }

  function resetOrder() {
    clearInterval(state.poll);
    state.order = null; state.routeFor = null;
    mCar = setMarker(map, mCar, null);
    $("from-input").value = state.from ? state.from.addr : "";
    $("to-input").value = state.to ? state.to.addr : "";
    show("order"); redrawPoints(); loadPlaces(); requote();
  }

  async function openHistory() {
    const rows = await api("/api/orders/history");
    $("history-list").innerHTML = rows.length ? rows.map(o => `
      <div class="history-item">
        <div style="display:flex;justify-content:space-between"><b>${new Date(o.created_at).toLocaleDateString(LANG === "kk" ? "kk-KZ" : "ru-RU")} ${hhmm(o.created_at)}</b>
          <span class="st st-${o.status}">${statusName(o.status)}</span></div>
        <div>${esc(o.from_addr)}${o.to_addr ? " → " + esc(o.to_addr) : ""}</div>
        <div class="muted">${esc(o.tariff_name)} · ${money(o.final_price || o.price)}${o.rating ? " · ★" + o.rating : ""}</div>
      </div>`).join("") : `<p class="muted">${T.no_trips}</p>`;
    show("history");
  }

  init().catch((e) => toast(errorText(e)));
})();
