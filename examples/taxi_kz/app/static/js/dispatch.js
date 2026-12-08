/* Диспетчерская таксопарка: KPI, карта машин и заказов, назначение, заказ по телефону. */
(() => {
  const $ = (id) => document.getElementById(id);
  let map, cityId = null, cities = [], layers = null, data = null;
  let poFrom = null, poTo = null, mPoFrom = null, mPoTo = null;

  async function init() {
    cities = await api("/api/cities");
    const sel = $("city-select");
    if (sel) {
      sel.innerHTML = cities.map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
      sel.onchange = () => { if (!map) return; cityId = +sel.value; const c = cities.find(x => x.id === cityId); map.setView([c.lat, c.lng], 12); refresh(); };
    }
    await refresh();
    const c = cities.find(x => x.id === data.city_id) || cities[0];
    cityId = c.id; if (sel) sel.value = c.id;
    map = createMap("map", [c.lat, c.lng], 12);
    layers = L.layerGroup().addTo(map);
    map.on("click", (e) => {
      const f = $("phone-order");
      const field = (!poFrom || poTo) ? f.from_addr : f.to_addr;
      if (!poFrom || poTo) { poFrom = [e.latlng.lat, e.latlng.lng]; poTo = null; f.to_addr.value = ""; }
      else poTo = [e.latlng.lat, e.latlng.lng];
      markPo();
      reverseAddress(e.latlng.lat, e.latlng.lng).then((a) => { if (a) field.value = a; });
    });
    drawMap();
    const f = $("phone-order");
    attachSuggest(f.from_addr, { cityId: () => cityId, onPick: (p) => { poFrom = [p.lat, p.lng]; poTo = null; markPo(); map.panTo(poFrom); } });
    attachSuggest(f.to_addr, { cityId: () => cityId, onPick: (p) => { if (poFrom) { poTo = [p.lat, p.lng]; markPo(); } } });
    setInterval(refresh, 4000);
  }

  function markPo() {
    mPoFrom = setMarker(map, mPoFrom, poFrom, ICONS.from());
    mPoTo = setMarker(map, mPoTo, poTo, ICONS.to());
    $("po-points").textContent = (poFrom ? "✓ " + T.where_from : "") + (poTo ? " ✓ " + T.where_to : "");
  }

  async function refresh() {
    try { data = await api("/api/dispatch/overview" + (cityId ? `?city_id=${cityId}` : "")); }
    catch (ex) { if (ex.status === 401) location.href = `/${LANG}/staff`; return; }
    renderKpis(); renderOrders(); renderDrivers(); fillTariffs(); if (map) drawMap();
  }

  function renderKpis() {
    const s = data.stats;
    const k = [[s.drivers_free, T.disp_free], [s.drivers_busy, T.disp_busy], [s.searching, T.disp_searching],
               [s.active, T.disp_active], [s.completed_today, T.disp_done], [money(s.revenue_today), T.disp_revenue]];
    if (window.USER_ROLE === "admin") k.push([money(s.commission_today), T.disp_commission]);
    $("kpis").innerHTML = k.map(([v, l]) => `<div class="kpi"><b>${v}</b><small>${l}</small></div>`).join("");
  }

  function renderOrders() {
    const ae = document.activeElement;  // не мешаем, пока диспетчер выбирает водителя
    if (ae && ae.tagName === "SELECT" && $("orders-body").contains(ae)) return;
    const drivers = data.drivers;
    const free = drivers.filter(d => d.state === "free");
    $("orders-body").innerHTML = data.orders.map(o => {
      let actions = "";
      if (o.status === "searching" && free.length) {
        actions += `<select data-assign="${o.id}"><option value="">${T.disp_choose_driver}</option>
          ${free.map(d => `<option value="${d.id}">${esc(d.name)} · ${esc(d.plate || "")}</option>`).join("")}</select>`;
      }
      if (["searching", "accepted", "arrived", "in_trip"].includes(o.status))
        actions += `<button class="btn btn-danger btn-sm" data-cancel="${o.id}">${T.cancel}</button>`;
      return `<tr>
        <td>${o.id}</td>
        <td>${hhmm(o.created_at)}<br><small class="muted">${o.source === "dispatch" ? T.disp_src_dispatch : T.disp_src_app}</small></td>
        <td>${esc(o.from_addr)}${o.to_addr ? "<br>→ " + esc(o.to_addr) : ""}</td>
        <td>${esc(o.name || "")}<br><small class="muted">${esc(o.phone)}</small></td>
        <td>${o.driver ? esc(o.driver.name) + "<br><small class='muted'>" + esc(o.driver.car ? o.driver.car.plate : "") + "</small>" : "—"}</td>
        <td>${money(o.final_price || o.price)}<br><small class="muted">${esc(o.tariff_name)} · ${payName(o.payment)}</small></td>
        <td><span class="st st-${o.status}">${statusName(o.status)}</span>${o.rating ? `<br><small>★ ${o.rating}</small>` : ""}</td>
        <td>${actions}</td></tr>`;
    }).join("");
    document.querySelectorAll("[data-assign]").forEach(s => s.onchange = async () => {
      if (!s.value) return;
      try { await api(`/api/dispatch/orders/${s.dataset.assign}/assign`, { method: "POST", body: { driver_id: +s.value } }); }
      catch (ex) { toast(errorText(ex)); }
      refresh();
    });
    document.querySelectorAll("[data-cancel]").forEach(b => b.onclick = async () => {
      try { await api(`/api/dispatch/orders/${b.dataset.cancel}/cancel`, { method: "POST" }); }
      catch (ex) { toast(errorText(ex)); }
      refresh();
    });
  }

  function renderDrivers() {
    $("drivers").innerHTML = data.drivers.map(d => `
      <li><span><span class="state-dot state-${d.state}"></span><b>${esc(d.name)}</b>
        ${d.bot ? `<small class="badge">${T.disp_bot}</small>` : ""}<br>
        <small class="muted">${esc(d.make || "")} ${esc(d.model || "")} · ${esc(d.plate || "")} · ${esc(d.park)}</small></span>
        <span style="text-align:right"><small>${T["disp_state_" + d.state]}</small>${d.rating ? `<br><small>★ ${d.rating}</small>` : ""}</span></li>`).join("");
  }

  function fillTariffs() {
    const sel = $("po-tariff");
    const val = sel.value;
    sel.innerHTML = data.tariffs.map(t => `<option value="${t.code}">${esc(t.name)}</option>`).join("");
    if (val) sel.value = val;
  }

  function drawMap() {
    layers.clearLayers();
    data.drivers.filter(d => d.lat != null && d.state !== "offline").forEach(d =>
      L.marker([d.lat, d.lng], { icon: ICONS.car(d.state === "busy" ? ".55" : "") })
        .bindTooltip(`${esc(d.name)} · ${T["disp_state_" + d.state]}`).addTo(layers));
    data.orders.filter(o => o.status === "searching").forEach(o =>
      L.marker([o.from_lat, o.from_lng], { icon: ICONS.from() }).bindTooltip(`№${o.id} · ${esc(o.from_addr)}`).addTo(layers));
  }

  $("phone-order").onsubmit = async (e) => {
    e.preventDefault();
    const f = e.target, err = $("po-error");
    err.hidden = true;
    if (!poFrom) { err.textContent = T.disp_pick_hint; err.hidden = false; return; }
    const body = { city_id: cityId, phone: f.phone.value, name: f.name.value, tariff: f.tariff.value,
      payment: f.payment.value, from_addr: f.from_addr.value, from_lat: poFrom[0], from_lng: poFrom[1], to_addr: f.to_addr.value };
    if (poTo) Object.assign(body, { to_lat: poTo[0], to_lng: poTo[1] });
    try {
      const o = await api("/api/dispatch/orders", { method: "POST", body });
      toast(`№${o.id} · ${money(o.price)}`);
      f.reset(); poFrom = poTo = null;
      mPoFrom = setMarker(map, mPoFrom, null); mPoTo = setMarker(map, mPoTo, null);
      $("po-points").textContent = "";
      refresh();
    } catch (ex) { err.textContent = errorText(ex); err.hidden = false; }
  };

  init().catch((e) => toast(errorText(e)));
})();
