/* FairShare - UI */
"use strict";

const S = { snap: null, view: "overview", block: null, tab: "review", sel: new Set(), edit: null, pdf: null, open: new Set() };
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const gbp = (v) => (v < 0 ? "-£" : "£") + Math.abs(+v || 0).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const ukDate = (iso) => (iso && /^\d{4}-\d\d-\d\d/.test(iso) ? iso.slice(8, 10) + "/" + iso.slice(5, 7) + "/" + iso.slice(0, 4) : iso || "");

function api(name, ...args) { return window.pywebview.api[name](...args); }

function toast(msg, err) {
  const t = $("#toast"); t.textContent = msg; t.className = "toast" + (err ? " err" : ""); t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), err ? 5000 : 2600);
}

function apply(res, okMsg) {
  if (!res) return false;
  if (res.cancelled) return false;
  if (!res.ok) { toast(res.error || "Something went wrong.", true); return false; }
  if (res.snap) S.snap = res.snap;
  render();
  if (okMsg) toast(okMsg);
  return true;
}

/* ---------- lookups ---------- */
const estates = () => S.snap.estates;
const estateName = (id) => (estates().find((e) => e.id === id) || {}).name || "";
const blockName = (id) => { for (const e of estates()) for (const b of e.blocks) if (b.id === id) return b.name; return ""; };
const calcBlock = (id) => S.snap.calc.blocks.find((b) => b.block_id === id);
const billById = (id) => S.snap.bills.find((b) => b.id === id);
const headings = () => S.snap.settings.headings.map((h) => h.name);

/* ---------- theme ---------- */
function setTheme(pref) {
  const dark = pref === "dark" || (pref === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  $("#brand-logo").src = dark ? "logo.png" : "logo-dark.png";
  $$(".theme-btn").forEach((b) => b.classList.toggle("active", b.dataset.themePref === pref));
}

/* ---------- navigation ---------- */
function show(view) {
  S.view = view;
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === "view-" + view));
  $$(".nav-item").forEach((n) => n.classList.toggle("active", n.dataset.view === view || (view === "scheme" && n.dataset.view === "overview")));
  render();
}

/* ---------- render ---------- */
function render() {
  if (!S.snap) return;
  const st = S.snap.settings, c = S.snap.calc;
  const review = S.snap.bills.filter((b) => b.status === "review").length;
  $("#nav-review").textContent = review;
  $("#nav-review").hidden = !review;
  $("#side-year").textContent = st.charge_year;
  $("#side-period").textContent = `Bills ${ukDate(c.period_from)} to ${ukDate(c.period_to)} (${+c.months.toFixed(1)} months)`;
  if (S.view === "overview") renderOverview();
  if (S.view === "scheme") renderScheme();
  if (S.view === "bills") renderBills();
  if (S.view === "settings") renderSettings();
}

function renderOverview() {
  const c = S.snap.calc, q = $("#ov-search").value.trim().toLowerCase();
  const inPeriod = S.snap.bills.filter((b) => b.status === "include" && (b.cost_type === "fixed_annual" || (b.date >= c.period_from && b.date <= c.period_to)));
  const total = inPeriod.reduce((a, b) => a + (+b.amount || 0), 0);
  const homes = c.blocks.reduce((a, b) => a + b.units, 0);
  const review = S.snap.bills.filter((b) => b.status === "review").length;
  const cur = c.blocks.reduce((a, b) => a + b.current_weekly * b.units, 0), nw = c.blocks.reduce((a, b) => a + b.weekly * b.units, 0);
  $("#kpis").innerHTML = `
    <div class="kpi"><div class="kpi-label">Schemes</div><div class="kpi-val">${new Set(c.blocks.map((b) => b.estate_id)).size}</div><div class="kpi-sub">${homes} homes paying a service charge</div></div>
    <div class="kpi"><div class="kpi-label">Bills included</div><div class="kpi-val">${gbp(total).replace(/\.\d\d$/, "")}</div><div class="kpi-sub">${inPeriod.length} bills in the cost period</div></div>
    <div class="kpi ${review ? "warn" : ""}"><div class="kpi-label">Bills to check</div><div class="kpi-val">${review}</div><div class="kpi-sub">${review ? "left out until you decide" : "all bills decided"}</div></div>
    <div class="kpi"><div class="kpi-label">Service charge income / year</div><div class="kpi-val">${gbp(nw * c.weeks).replace(/\.\d\d$/, "")}</div><div class="kpi-sub">currently ${gbp(cur * c.weeks).replace(/\.\d\d$/, "")}</div></div>`;
  const oi = S.snap.omni_import;
  $("#ov-source").textContent = oi ? `Current charges are from OmniLedger (${oi.file}, imported ${ukDate(oi.date)}).`
    : "Current charges are from the 2026-27 rent schedule; import the Omni charges to update them.";
  const rows = c.blocks.filter((b) => !q || (b.estate + " " + b.block).toLowerCase().includes(q));
  $("#ov-table tbody").innerHTML = rows.map((b) => {
    const ch = b.change, cls = ch > 0.004 ? "up" : ch < -0.004 ? "down" : "muted";
    return `<tr class="click" data-block="${b.block_id}">
      <td class="strong">${esc(b.estate)}</td><td>${esc(b.block)}</td><td class="num">${b.units}</td>
      <td class="num">${gbp(b.current_weekly)}</td><td class="num strong">${gbp(b.weekly)}</td>
      <td class="num ${cls}">${ch > 0 ? "+" : ""}${gbp(ch)}</td><td class="num">${gbp(b.monthly)}</td><td class="num">${gbp(b.annual)}</td>
      <td>${b.review_count ? `<span class="badge amber">${b.review_count} to check</span>` : `<span class="badge green">Done</span>`}</td></tr>`;
  }).join("");
}

function renderScheme() {
  const b = calcBlock(S.block);
  if (!b) return show("overview");
  const c = S.snap.calc;
  $("#sc-title").textContent = b.estate;
  const est = estates().find((e) => e.id === b.estate_id);
  $("#sc-sub").textContent = `${b.block} · ${b.units} homes · ${est ? est.address : ""}`;
  $("#sc-weekly").textContent = gbp(b.weekly);
  $("#sc-change").textContent = `${b.change >= 0 ? "+" : ""}${gbp(b.change)} a week compared with ${gbp(b.current_weekly)} now`;
  $("#sc-monthly").textContent = gbp(b.monthly);
  $("#sc-annual").textContent = gbp(b.annual);
  $("#sc-weeks").textContent = `${c.weeks} charging weeks`;
  if (document.activeElement !== $("#sc-units")) $("#sc-units").value = b.units;
  if (document.activeElement !== $("#sc-current")) $("#sc-current").value = b.current_weekly.toFixed(2);
  const rv = S.snap.bills.filter((x) => x.estate_id === b.estate_id && x.status === "review" && (!x.block_id || x.block_id === b.block_id));
  $("#sc-review").hidden = !rv.length;
  $("#sc-review").innerHTML = `${rv.length} bill${rv.length === 1 ? "" : "s"} for this scheme need checking and are not counted yet. <a id="go-review">Review them</a>`;
  const allUnits = est ? est.blocks.reduce((a, x) => a + x.units, 0) : b.units;
  let html = "";
  for (const ln of b.lines) {
    const open = S.open.has(ln.heading);
    const shared = [...new Set(ln.bills.map((x) => x.shared_by))].join(" / ");
    html += `<tr class="click ${open ? "open" : ""}" data-heading="${esc(ln.heading)}">
      <td><span class="caret">›</span>${esc(ln.heading)} <span class="sub">(${ln.bills.length} bill${ln.bills.length === 1 ? "" : "s"})</span></td>
      <td class="num">${gbp(ln.annual_cost)}</td><td class="num">${shared} homes</td><td class="num">${gbp(ln.per_unit_annual)}</td>
      <td class="num">${(+ln.uplift).toFixed(1)}%</td><td class="num strong">${gbp(ln.weekly)}</td></tr>`;
    if (open) {
      html += `<tr class="detail"><td colspan="6"><table class="mini">${ln.bills.map((r) => {
        const x = billById(r.id) || {};
        return `<tr data-bill="${x.id}"><td>${ukDate(x.date)}</td><td>${esc(x.supplier)}</td><td>${esc(x.description)}</td>
          <td class="num">${gbp(x.amount)}</td><td class="sub">${esc(S.snap.cost_types[x.cost_type] || "")}${x.cost_type === "spread" ? " (" + x.spread_years + " yrs)" : ""}</td>
          <td class="num">${gbp(r.annual)} / yr</td></tr>`;
      }).join("")}</table></td></tr>`;
    }
  }
  if (!b.lines.length) html += `<tr><td colspan="6" class="muted">No included bills for this block in the cost period yet. Add a bill or a yearly cost.</td></tr>`;
  html += `<tr class="mgmt"><td>Management charge (${c.management_pct}% of service costs)</td><td></td><td></td><td></td><td></td><td class="num">${gbp(b.management_weekly)}</td></tr>`;
  html += `<tr class="total"><td>Total weekly service charge per home</td><td></td><td></td><td></td><td></td><td class="num">${gbp(b.weekly)}</td></tr>`;
  $("#sc-lines tbody").innerHTML = html;
  void allUnits;
  const blk = est ? est.blocks.find((x) => x.id === b.block_id) : null;
  const homes = (blk && blk.properties) || [];
  $("#sc-homes tbody").innerHTML = homes.map((p) => {
    const now = p.omni_sc != null ? p.omni_sc : p.current_weekly;
    const odd = Math.abs(now - b.current_weekly) > 0.004;
    const ten = p.ten_key === "EMPTY" ? '<span class="badge grey">Empty</span>' : esc(p.ten_key || "");
    return `<tr><td>${esc(p.prop_key)}</td><td>${esc(p.address)}</td><td>${ten}</td>
      <td class="num">${gbp(now)}${odd ? ' <span class="badge amber">differs</span>' : ""}</td>
      <td class="num strong">${gbp(b.weekly)}</td><td class="num">${esc(p.omni_sc_slot || "-")}</td></tr>`;
  }).join("") || `<tr><td colspan="6" class="muted">No homes listed.</td></tr>`;
}

function showNotice(html) {
  const n = $("#ov-notice");
  n.innerHTML = `<button class="x" title="Close">✕</button>${html}`;
  n.hidden = false;
  $(".x", n).addEventListener("click", () => (n.hidden = true));
}

function billMatches(b) {
  const q = $("#bl-search").value.trim().toLowerCase(), es = $("#bl-scheme").value, hd = $("#bl-heading").value;
  if (S.tab && b.status !== S.tab) return false;
  if (es && b.estate_id !== es) return false;
  if (hd && b.heading !== hd) return false;
  if (q && !(b.supplier + " " + b.description + " " + b.address + " " + b.bill_no + " " + b.notes).toLowerCase().includes(q)) return false;
  return true;
}

function fillSelect(sel, items, first) {
  const v = sel.value;
  sel.innerHTML = (first ? `<option value="">${first}</option>` : "") + items.map(([k, t]) => `<option value="${esc(k)}">${esc(t)}</option>`).join("");
  if ([...sel.options].some((o) => o.value === v)) sel.value = v;
}

function renderBills() {
  fillSelect($("#bl-scheme"), estates().map((e) => [e.id, e.name]), "All schemes");
  fillSelect($("#bl-heading"), headings().map((h) => [h, h]), "All headings");
  fillSelect($("#bulk-heading"), headings().map((h) => [h, h]), "Change heading…");
  const all = S.snap.bills;
  for (const k of ["review", "include", "exclude"]) $("#tab-" + k).textContent = all.filter((b) => b.status === k).length;
  $("#tab-all").textContent = all.length;
  $$("#bl-tabs .tab").forEach((t) => t.classList.toggle("active", t.dataset.status === S.tab));
  const rows = all.filter(billMatches).sort((a, b) => (b.date || "").localeCompare(a.date || ""));
  S.sel.forEach((id) => { if (!rows.some((r) => r.id === id)) S.sel.delete(id); });
  $("#bl-table tbody").innerHTML = rows.map((b) => `<tr class="click" data-bill="${b.id}">
      <td class="chk"><input type="checkbox" data-sel="${b.id}" ${S.sel.has(b.id) ? "checked" : ""}></td>
      <td class="num">${ukDate(b.date)}</td><td>${esc(b.supplier)}</td><td>${esc(b.address)}</td>
      <td class="desc">${esc(b.description)}${b.reason && b.status !== "include" ? `<div class="sub">${esc(b.reason)}</div>` : ""}</td>
      <td class="num">${gbp(b.amount)}</td>
      <td>${esc(estateName(b.estate_id)) || '<span class="muted">-</span>'}${b.block_id ? `<div class="sub">${esc(blockName(b.block_id))}</div>` : ""}</td>
      <td>${esc(b.heading) || '<span class="muted">-</span>'}</td>
      <td class="sub">${esc((S.snap.cost_types[b.cost_type] || "").split(" (")[0])}</td></tr>`).join("")
    || `<tr><td colspan="9" class="muted">No bills here.</td></tr>`;
  const sum = rows.reduce((a, b) => a + (+b.amount || 0), 0);
  $("#bl-foot").textContent = `${rows.length} bills shown, totalling ${gbp(sum)}. Tick bills to include, exclude or re-file several at once.`;
  $("#bl-all").checked = rows.length > 0 && rows.every((r) => S.sel.has(r.id));
  $("#bulk").hidden = !S.sel.size;
  $("#bulk-count").textContent = `${S.sel.size} selected`;
}

function renderSettings() {
  const st = S.snap.settings;
  if ($("#st-from").dataset.loaded) return;
  $("#st-from").dataset.loaded = "1";
  $("#st-from").value = st.period_from; $("#st-to").value = st.period_to; $("#st-year").value = st.charge_year;
  $("#st-weeks").value = st.weeks_per_year; $("#st-mgmt").value = st.management_pct;
  $("#st-eff").value = st.effective_date || "";
  $("#st-headings tbody").innerHTML = st.headings.map((h) => headingRow(h.name, h.uplift)).join("");
}
const headingRow = (n, u) => `<tr><td><input type="text" class="h-name" value="${esc(n)}"></td><td class="num"><input type="number" step="0.5" class="h-up" value="${u}"></td></tr>`;

/* ---------- drawer ---------- */
function blockOptions(estateId) {
  const e = estates().find((x) => x.id === estateId);
  const opts = [["", e && e.blocks.length > 1 ? "All blocks (split by homes)" : "Whole scheme"]];
  if (e && e.blocks.length > 1) e.blocks.forEach((b) => opts.push([b.id, b.name + " only"]));
  fillSelect($("#f-block_id"), opts);
}

function openDrawer(bill, title, kicker, msg) {
  S.edit = { ...bill };
  S.pdf = bill.pdf_path || null;
  $("#dr-title").textContent = title || "Edit bill";
  $("#dr-kicker").textContent = kicker || (bill.source || "Bill");
  $("#dr-msg").hidden = !msg; $("#dr-msg").className = "alert info"; $("#dr-msg").textContent = msg || "";
  fillSelect($("#f-estate_id"), estates().map((e) => [e.id, e.name]), "Not a service charge scheme");
  fillSelect($("#f-heading"), headings().map((h) => [h, h]), "Choose…");
  fillSelect($("#f-cost_type"), Object.entries(S.snap.cost_types));
  for (const k of ["date", "amount", "supplier", "bill_no", "description", "address", "estate_id", "heading", "cost_type", "spread_years", "covers_months", "reason", "notes"]) {
    const el = $("#f-" + k); if (el) el.value = bill[k] ?? "";
  }
  if (bill.amount !== "" && bill.amount != null) $("#f-amount").value = (+bill.amount).toFixed(2);
  if (!bill.cost_type) $("#f-cost_type").value = "one_off";
  blockOptions(bill.estate_id); $("#f-block_id").value = bill.block_id || "";
  setStatus(bill.status || "review");
  $("#f-invoice").textContent = bill.invoice_file ? bill.invoice_file : S.pdf ? "Will attach: " + S.pdf.split(/[\\/]/).pop() : "No invoice attached";
  $("#dr-open-inv").hidden = !bill.invoice_file;
  $("#dr-delete").hidden = !bill.id;
  extraFields(); preview();
  $("#scrim").hidden = false; $("#drawer").classList.add("open");
}
function closeDrawer() { $("#drawer").classList.remove("open"); $("#scrim").hidden = true; S.edit = null; S.pdf = null; }
function setStatus(v) { S.edit.status = v; $$("#dr-status button").forEach((b) => b.classList.toggle("on", b.dataset.v === v)); }
function extraFields() {
  const ct = $("#f-cost_type").value;
  $("#lbl-spread").hidden = ct !== "spread"; $("#lbl-covers").hidden = ct !== "period_bill";
  $("#row-extra").hidden = !(ct === "spread" || ct === "period_bill");
}
function preview() {
  const amt = parseFloat(String($("#f-amount").value).replace(/[£,]/g, "")) || 0, ct = $("#f-cost_type").value, m = S.snap.calc.months;
  let yr = amt, how = "";
  if (ct === "recurring") { yr = amt * 12 / m; how = `× 12 ÷ ${+m.toFixed(1)} months in the cost period`; }
  else if (ct === "spread") { const y = +$("#f-spread_years").value || 1; yr = amt / y; how = `÷ ${y} years`; }
  else if (ct === "period_bill") { const cm = +$("#f-covers_months").value || 0; yr = cm ? amt * 12 / cm : amt; how = cm ? `× 12 ÷ ${cm} months it covers (added together with similar bills)` : "enter the months it covers"; }
  else how = ct === "fixed_annual" ? "every year, whatever the date" : "counted once";
  const e = estates().find((x) => x.id === $("#f-estate_id").value);
  let units = 0;
  if (e) { const bid = $("#f-block_id").value; units = bid ? (e.blocks.find((b) => b.id === bid) || {}).units : e.blocks.reduce((a, b) => a + b.units, 0); }
  $("#dr-preview").innerHTML = amt ? `Counts as <b>${gbp(yr)}</b> a year (${how})${units ? `, about <b>${gbp(yr / units / S.snap.calc.weeks)}</b> a week per home before uplift, shared by ${units} homes` : ""}.` : "";
}
async function saveDrawer() {
  const d = { ...S.edit };
  for (const k of ["date", "amount", "supplier", "bill_no", "description", "address", "estate_id", "block_id", "heading", "cost_type", "spread_years", "covers_months", "reason", "notes"]) d[k] = $("#f-" + k).value;
  d.amount = String(d.amount).replace(/[£,\s]/g, "");
  if (d.status === "include" && !d.estate_id) return toast("Choose a scheme before including this bill.", true);
  if (d.status === "include" && !d.heading) return toast("Choose a cost heading before including this bill.", true);
  if (S.pdf) d.pdf_path = S.pdf;
  if (apply(await api("save_bill", d), "Saved")) closeDrawer();
}

/* ---------- events ---------- */
function wire() {
  $$(".nav-item").forEach((n) => n.addEventListener("click", () => show(n.dataset.view)));
  $$(".theme-btn").forEach((b) => b.addEventListener("click", async () => {
    setTheme(b.dataset.themePref); await api("save_settings", { theme: b.dataset.themePref });
  }));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => S.snap && setTheme(S.snap.settings.theme));

  $("#ov-search").addEventListener("input", renderOverview);
  $("#ov-table tbody").addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-block]"); if (!tr) return;
    S.block = tr.dataset.block; S.open.clear(); show("scheme");
  });
  $("#btn-back").addEventListener("click", () => show("overview"));
  $("#sc-lines tbody").addEventListener("click", (e) => {
    const bt = e.target.closest("tr[data-bill]");
    if (bt) { const b = billById(bt.dataset.bill); if (b) openDrawer(b); return; }
    const tr = e.target.closest("tr[data-heading]"); if (!tr) return;
    const h = tr.dataset.heading; S.open.has(h) ? S.open.delete(h) : S.open.add(h); renderScheme();
  });
  $("#sc-review").addEventListener("click", (e) => {
    if (e.target.id !== "go-review") return;
    const b = calcBlock(S.block); S.tab = "review"; show("bills"); $("#bl-scheme").value = b.estate_id; renderBills();
  });
  const saveBlock = async () => {
    const r = await api("update_block", S.block, { units: $("#sc-units").value, current_weekly: $("#sc-current").value });
    apply(r, "Updated");
  };
  $("#sc-units").addEventListener("change", saveBlock);
  $("#sc-current").addEventListener("change", saveBlock);
  const newFor = (fixed) => {
    const b = calcBlock(S.block), est = estates().find((e) => e.id === b.estate_id);
    openDrawer({ date: S.snap.settings.period_from, amount: "", estate_id: b.estate_id, block_id: est.blocks.length > 1 ? b.block_id : "",
      status: "include", cost_type: fixed ? "fixed_annual" : "one_off", heading: "", source: "Added in app" },
    fixed ? "Add a yearly cost" : "Add a bill", b.estate,
    fixed ? "Use this for costs with no bill in the period, such as a yearly contract, a fire risk assessment or depreciation." : "");
  };
  $("#sc-add-fixed").addEventListener("click", () => newFor(true));
  $("#sc-add-bill").addEventListener("click", () => newFor(false));

  $$("#bl-tabs .tab").forEach((t) => t.addEventListener("click", () => { S.tab = t.dataset.status; S.sel.clear(); renderBills(); }));
  ["#bl-search", "#bl-scheme", "#bl-heading"].forEach((s) => $(s).addEventListener("input", renderBills));
  $("#bl-table tbody").addEventListener("click", (e) => {
    const cb = e.target.closest("input[data-sel]");
    if (cb) { cb.checked ? S.sel.add(cb.dataset.sel) : S.sel.delete(cb.dataset.sel); renderBills(); return; }
    const tr = e.target.closest("tr[data-bill]"); if (tr) openDrawer(billById(tr.dataset.bill));
  });
  $("#bl-all").addEventListener("change", (e) => {
    const rows = S.snap.bills.filter(billMatches);
    rows.forEach((r) => (e.target.checked ? S.sel.add(r.id) : S.sel.delete(r.id))); renderBills();
  });
  $$("[data-bulk]").forEach((b) => b.addEventListener("click", async () => {
    const ids = [...S.sel], st = b.dataset.bulk;
    const missing = st === "include" && ids.map(billById).some((x) => !x.estate_id || !x.heading);
    if (missing) return toast("Some selected bills have no scheme or heading. Open them to set one first.", true);
    if (apply(await api("bulk_update", ids, { status: st }), `${ids.length} bill${ids.length === 1 ? "" : "s"} ${st === "include" ? "included" : "excluded"}`)) { S.sel.clear(); renderBills(); }
  }));
  $("#bulk-heading").addEventListener("change", async (e) => {
    const h = e.target.value; if (!h) return;
    if (apply(await api("bulk_update", [...S.sel], { heading: h }), `Heading changed to ${h}`)) { S.sel.clear(); renderBills(); }
    e.target.value = "";
  });

  $("#dr-close").addEventListener("click", closeDrawer);
  $("#dr-cancel").addEventListener("click", closeDrawer);
  $("#scrim").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && S.edit) closeDrawer(); });
  $$("#dr-status button").forEach((b) => b.addEventListener("click", () => setStatus(b.dataset.v)));
  $("#f-estate_id").addEventListener("change", (e) => { blockOptions(e.target.value); preview(); });
  $("#f-block_id").addEventListener("change", preview);
  $("#f-cost_type").addEventListener("change", () => { extraFields(); preview(); });
  ["#f-amount", "#f-spread_years", "#f-covers_months"].forEach((s) => $(s).addEventListener("input", preview));
  $("#dr-save").addEventListener("click", saveDrawer);
  $("#dr-delete").addEventListener("click", async () => {
    if (!S.edit || !S.edit.id) return;
    const btn = $("#dr-delete");
    if (btn.dataset.confirm !== "1") { btn.dataset.confirm = "1"; btn.textContent = "Click again to delete"; setTimeout(() => { btn.dataset.confirm = ""; btn.textContent = "Delete"; }, 3000); return; }
    btn.dataset.confirm = ""; btn.textContent = "Delete";
    if (apply(await api("delete_bill", S.edit.id), "Bill deleted")) closeDrawer();
  });
  $("#dr-open-inv").addEventListener("click", async () => { const r = await api("open_invoice", S.edit.invoice_file); if (!r.ok) toast(r.error, true); });
  $("#dr-attach").addEventListener("click", async () => {
    const r = await api("pick_invoice"); if (!r || r.cancelled) return;
    S.pdf = r.pdf_path; $("#f-invoice").textContent = "Will attach: " + S.pdf.split(/[\\/]/).pop();
  });

  $("#btn-add-invoice").addEventListener("click", async () => {
    const r = await api("pick_invoice");
    if (!r || r.cancelled) {
      openDrawer({ date: "", amount: "", status: "review", cost_type: "one_off", source: "Added in app" }, "Add a bill", "New bill", "No PDF chosen. Type the bill details instead.");
      return;
    }
    const bill = { ...(r.bill || { status: "review", cost_type: "one_off" }), source: "PDF invoice", pdf_path: r.pdf_path };
    openDrawer(bill, "Add invoice", r.pdf_path.split(/[\\/]/).pop(), r.message);
  });
  $("#btn-import").addEventListener("click", async () => {
    toast("Choose the accountants' service charge report (.xlsx)…");
    const r = await api("import_report");
    if (apply(r)) { toast(`${r.added} new bills imported${r.skipped ? `, ${r.skipped} already in the app` : ""}.`); S.tab = "review"; show("bills"); }
  });
  $("#btn-export").addEventListener("click", async () => {
    const r = await api("export_excel"); if (r && r.ok) toast("Exported to " + r.path.split(/[\\/]/).pop()); else if (r && !r.cancelled) toast(r.error, true);
  });
  $("#btn-folder").addEventListener("click", () => api("open_folder"));
  $("#btn-omni-in").addEventListener("click", async () => {
    toast("Choose the OmniLedger charges export (.csv or .xlsx)…");
    const r = await api("import_omni");
    if (!apply(r)) return;
    show("overview");
    const li = (a) => a.map((x) => `<li>${esc(x)}</li>`).join("");
    let html = `<b>Omni charges imported:</b> ${r.matched} homes matched. Current charges now come from OmniLedger.`;
    if (r.differs.length) html += `<div class="mt"><b>Changed or different charges (${r.differs.length}):</b><ul>${li(r.differs)}</ul></div>`;
    if (r.missing.length) html += `<div class="mt"><b>Homes in the app but not in the Omni file:</b> ${esc(r.missing.join(", "))}</div>`;
    if (r.sc_not_in_app.length) html += `<div class="mt"><b>Homes with a service charge in Omni that are not in any scheme here:</b> ${esc(r.sc_not_in_app.join(", "))}</div>`;
    if (r.other_charges.length) html += `<div class="mt"><b>Other charge types on homes not in the app</b> (check whether any are service charges):<ul>${li(r.other_charges.slice(0, 80))}</ul></div>`;
    showNotice(html);
  });
  $("#btn-omni-out").addEventListener("click", async () => {
    if (S.snap.bills.some((b) => b.status === "review")) toast("Note: bills still need checking, so some charges may be incomplete.");
    const r = await api("export_omni");
    if (!r || r.cancelled) return;
    if (!r.ok) return toast(r.error, true);
    toast("Omni upload file saved: " + r.path.split(/[\\/]/).pop());
    if (r.warnings && r.warnings.length) { show("overview"); showNotice(`<b>Upload file saved, with ${r.warnings.length} warnings:</b><ul>${r.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>`); }
  });

  $("#st-add-heading").addEventListener("click", () => $("#st-headings tbody").insertAdjacentHTML("beforeend", headingRow("", 7)));
  $("#st-save").addEventListener("click", async () => {
    const hs = $$("#st-headings tbody tr").map((tr) => ({ name: $(".h-name", tr).value.trim(), uplift: +$(".h-up", tr).value || 0 })).filter((h) => h.name);
    if ($("#st-from").value > $("#st-to").value) return toast("The cost period must start before it ends.", true);
    const r = await api("save_settings", { period_from: $("#st-from").value, period_to: $("#st-to").value, charge_year: $("#st-year").value.trim(),
      weeks_per_year: +$("#st-weeks").value || 52, management_pct: +$("#st-mgmt").value || 0, headings: hs,
      effective_date: $("#st-eff").value });
    $("#st-from").dataset.loaded = ""; apply(r, "Settings saved. All charges recalculated.");
  });
}

window.addEventListener("pywebviewready", async () => {
  wire();
  S.snap = await api("bootstrap");
  setTheme(S.snap.settings.theme || "system");
  render();
});
