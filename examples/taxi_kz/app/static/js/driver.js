/* Приложение водителя: линия, геопозиция, предложения заказов, этапы поездки. */
(() => {
  const $ = (id) => document.getElementById(id);
  let map, mMe, mFrom, mTo, routeLine = null, routeFor = null, offerMarkers = [], last = null, geoOk = false, centered = false;

  async function refresh() {
    try { last = await api("/api/driver/state"); render(last); }
    catch (ex) { if (ex.status === 401) location.href = `/${LANG}/staff`; }
  }

  function render(s) {
    if (!map) {
      const c = s.lat != null ? [s.lat, s.lng] : [43.2389, 76.8897];
      map = createMap("map", c, 14);
      map.on("click", (e) => sendLocation(e.latlng.lat, e.latlng.lng));  // ручная установка позиции (демо, плохой GPS)
    }
    const tg = $("online-toggle");
    tg.setAttribute("aria-pressed", s.online);
    $("online-label").textContent = s.online ? T.drv_online : T.drv_offline;

    $("driver-head").innerHTML = `
      <div class="avatar">${esc(initials(s.driver.name))}</div>
      <div><b>${esc(s.driver.name)}</b> ${s.driver.rating ? `<span class="badge">★ ${s.driver.rating}</span>` : ""}<br>
      ${s.car ? `<span class="muted">${esc(s.car.make)} ${esc(s.car.model)}, ${esc(s.car.color)}</span> <span class="plate">${esc(s.car.plate)}</span><br>
      <small class="muted">${esc(s.car.classes.join(", "))} · ${esc(s.park ? s.park.name : "")}</small>` : ""}</div>`;
    $("today").innerHTML = `
      <div><b>${s.today.trips}</b><small>${T.drv_trips}</small></div>
      <div><b>${money(s.today.gross)}</b><small>${T.drv_gross}</small></div>
      <div><b>${money(s.today.net)}</b><small>${T.drv_net}</small></div>`;
    $("geo-hint").hidden = geoOk || !s.online;

    mMe = setMarker(map, mMe, s.lat != null ? [s.lat, s.lng] : null, ICONS.car());
    if (!centered && s.lat != null) { map.setView([s.lat, s.lng], 14); centered = true; }

    const o = s.order;
    mFrom = setMarker(map, mFrom, o ? [o.from_lat, o.from_lng] : null, ICONS.from());
    mTo = setMarker(map, mTo, o && o.to_lat != null ? [o.to_lat, o.to_lng] : null, ICONS.to());
    if ((o && o.id) !== routeFor) { routeFor = o && o.id; routeLine = drawRoute(map, routeLine, o && o.route_path, o && o.route_source); }
    $("current").innerHTML = o ? currentHtml(o) : "";
    if (o) bindCurrent(o);

    $("offers-wrap").hidden = !!o;
    offerMarkers.forEach(m => map.removeLayer(m)); offerMarkers = [];
    if (!o) {
      if (!s.online) $("offers").innerHTML = `<p class="muted">${T.drv_offline_hint}</p>`;
      else if (!s.offers.length) $("offers").innerHTML = `<p class="muted">${T.drv_no_offers}</p>`;
      else {
        $("offers").innerHTML = s.offers.map(x => `
          <div class="offer">
            <div class="offer-top"><span class="price">${money(x.price)}</span>
              <span class="badge">${esc(x.tariff_name)}${x.surge > 1 ? " ×" + x.surge : ""}</span></div>
            <div class="muted">${fmt(T.drv_to_pickup, { km: x.pickup_km })} · ${fmt(T.eta, { n: x.eta_min })}${x.distance_km ? ` · ${T.where_to}: ${x.distance_km} ${T.km}` : ""}</div>
            <div class="addr"><span><span class="dot dot-from"></span>${esc(x.from_addr)}</span>
              ${x.to_addr ? `<span><span class="dot dot-to"></span>${esc(x.to_addr)}</span>` : ""}</div>
            <div class="muted small">${payName(x.payment)}${x.comment ? " · " + esc(x.comment) : ""}</div>
            <button class="btn btn-ok btn-block" data-accept="${x.id}" style="margin-top:8px">${T.drv_accept}</button>
          </div>`).join("");
        s.offers.forEach(x => offerMarkers.push(L.marker([x.from_lat, x.from_lng], { icon: ICONS.from() }).addTo(map)));
        document.querySelectorAll("[data-accept]").forEach(b => b.onclick = () => act(b.dataset.accept, "accept"));
      }
    }
  }

  function currentHtml(o) {
    const next = { accepted: ["arrived", T.drv_arrived], arrived: ["start", T.drv_start], in_trip: ["finish", T.drv_finish] }[o.status];
    const total = o.price + (o.wait_fee || 0);
    return `<div class="current">
      <div class="offer-top"><b>${statusName(o.status)}</b><span class="price" style="font-size:20px;font-weight:800">${money(total)}</span></div>
      <div class="addr" style="margin:8px 0"><div><span class="dot dot-from" style="display:inline-block"></span> ${esc(o.from_addr)}</div>
        ${o.to_addr ? `<div><span class="dot dot-to" style="display:inline-block"></span> ${esc(o.to_addr)}</div>` : ""}</div>
      <div class="muted">${esc(o.name || "")} · ${payName(o.payment)}${o.comment ? " · " + esc(o.comment) : ""}</div>
      ${o.payment === "cash" && o.status === "in_trip" ? `<p><b>${T.drv_take_cash}: ${money(total)}</b></p>` : ""}
      <div class="actions">
        ${next ? `<button class="btn btn-primary btn-block btn-big" id="next-btn">${next[1]}</button>` : ""}
        <a class="btn btn-ghost btn-block" href="tel:${esc(o.phone)}">${T.btn_call}</a>
        ${["accepted", "arrived"].includes(o.status) ? `<button class="btn btn-danger btn-block" id="decline-btn">${T.drv_decline}</button>` : ""}
      </div></div>`;
  }

  function bindCurrent(o) {
    const next = { accepted: "arrived", arrived: "start", in_trip: "finish" }[o.status];
    if ($("next-btn")) $("next-btn").onclick = () => act(o.id, next);
    if ($("decline-btn")) $("decline-btn").onclick = () => act(o.id, "cancel");
  }

  async function act(id, action) {
    try { await api(`/api/driver/orders/${id}/${action}`, { method: "POST" }); }
    catch (ex) { toast(errorText(ex)); }
    refresh();
  }

  let lastSent = 0;
  async function sendLocation(lat, lng) {
    lastSent = Date.now();
    await api("/api/driver/location", { method: "POST", body: { lat, lng } }).catch(() => {});
    refresh();
  }

  $("online-toggle").onclick = async () => {
    const want = !(last && last.online);
    try { await api("/api/driver/online", { method: "POST", body: { online: want } }); }
    catch (ex) { toast(errorText(ex)); }
    if (want && last && last.lat != null) sendLocation(last.lat, last.lng);  // освежить координаты
    refresh();
  };

  if (navigator.geolocation) {
    navigator.geolocation.watchPosition((p) => {
      geoOk = true;
      if (Date.now() - lastSent > 5000) sendLocation(p.coords.latitude, p.coords.longitude);
    }, () => { geoOk = false; }, { enableHighAccuracy: true, maximumAge: 5000 });
  }
  // Сервер считает водителя на линии, только если координаты свежие (5 мин) — шлём «пульс».
  setInterval(() => { if (last && last.online && last.lat != null && Date.now() - lastSent > 60000) sendLocation(last.lat, last.lng); }, 15000);
  setInterval(refresh, 3000);
  refresh();
})();
