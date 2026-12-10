"use strict";
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
// Minimal, safe Markdown: escape first, then bold/headings/citations only.
function md(text) {
  return esc(text)
    .replace(/^# (.*)$/gm, "<strong>$1</strong>")
    .replace(/^## (.*)$/gm, "<strong>$1</strong>")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\[(KB-[A-Z]+-\d+)\]/g, '<span style="color:var(--accent-ink)">[$1]</span>');
}
async function api(path, options) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `request failed (${res.status})`);
  return data;
}

/* ---------- health ---------- */
async function loadHealth() {
  try {
    const h = await api("/api/health");
    $("#health-pills").innerHTML = [
      `detector <b>${esc(h.detector.mode)}</b>`,
      `retrieval <b>${esc(h.retrieval.mode)}</b>`,
      `assistant <b>${esc(h.assistant.mode)}</b>`,
      `review pending <b>${h.review_queue.pending}</b>`,
    ].map((p) => `<span class="pill">${p}</span>`).join("");
    if (h.detector.mode === "stub-heuristic") {
      const b = $("#mode-banner");
      b.classList.remove("hidden");
      b.textContent = "No trained model is loaded — verdicts come from a labelled stub heuristic and always go to human review. Train the ml/ model for real PyTorch inference with Grad-CAM saliency.";
    }
  } catch (e) {
    $("#health-pills").innerHTML = `<span class="pill">health check failed: ${esc(e.message)}</span>`;
  }
}

/* ---------- inspect ---------- */
let selectedFile = null;
const drop = $("#drop"), fileInput = $("#file");
drop.addEventListener("click", () => fileInput.click());
["dragover", "dragenter"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => setFile(e.dataTransfer.files[0]));
fileInput.addEventListener("change", () => setFile(fileInput.files[0]));
function setFile(file) {
  if (!file) return;
  selectedFile = file;
  const img = $("#preview");
  img.src = URL.createObjectURL(file);
  img.classList.remove("hidden");
  $("#drop-text").classList.add("hidden");
  const meta = $("#file-meta");
  meta.textContent = `${file.name} · ${(file.size / 1024).toFixed(0)} KB — ready`;
  meta.classList.remove("hidden");
}
// One-click sample panels: fetch the bundled synthetic sample, load + run.
document.querySelectorAll(".sample").forEach((btn) =>
  btn.addEventListener("click", async () => {
    document.querySelectorAll(".sample").forEach((b) => b.classList.toggle("active", b === btn));
    try {
      const blob = await (await fetch(btn.dataset.sample)).blob();
      setFile(new File([blob], btn.dataset.name, { type: blob.type || "image/jpeg" }));
      $("#inspect-form").requestSubmit();
    } catch (e) {
      const err = $("#inspect-error");
      err.textContent = `Could not load sample: ${e.message}`;
      err.classList.remove("hidden");
    }
  }));
// Keyboard access for the dropzone.
drop.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); }
});
$("#demo-btn").addEventListener("click", () => {
  // Synthetic dusty panel with a crack line, drawn client-side.
  const c = document.createElement("canvas"); c.width = c.height = 256;
  const x = c.getContext("2d");
  x.fillStyle = "#1b3a6b"; x.fillRect(0, 0, 256, 256);
  x.strokeStyle = "#d7e3f5"; x.lineWidth = 3;
  for (let i = 0; i <= 4; i++) { x.beginPath(); x.moveTo(i * 64, 0); x.lineTo(i * 64, 256); x.stroke(); x.beginPath(); x.moveTo(0, i * 64); x.lineTo(256, i * 64); x.stroke(); }
  x.fillStyle = "rgba(160,130,80,.45)";
  for (let i = 0; i < 900; i++) x.fillRect(Math.random() * 256, Math.random() * 256, 3, 3);
  x.strokeStyle = "#f2f2f2"; x.lineWidth = 2; x.beginPath();
  x.moveTo(40, 200); x.lineTo(110, 130); x.lineTo(150, 150); x.lineTo(215, 60); x.stroke();
  c.toBlob((blob) => setFile(new File([blob], "synthetic-demo-panel.png", { type: "image/png" })), "image/png");
});

$("#inspect-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("#inspect-error"); err.classList.add("hidden");
  if (!selectedFile) { err.textContent = "Choose a panel image first (or use the synthetic demo image)."; err.classList.remove("hidden"); return; }
  const btn = $("#inspect-btn"); btn.disabled = true; btn.textContent = "Agent running…";
  const form = new FormData(e.target);
  form.set("file", selectedFile);
  try {
    const r = await api("/api/inspect", { method: "POST", body: form });
    renderResult(r);
    await Promise.all([loadHealth(), loadQueue()]);
  } catch (ex) {
    err.textContent = ex.message; err.classList.remove("hidden");
  } finally { btn.disabled = false; btn.textContent = "Run inspection agent"; }
});

function renderResult(r) {
  $("#result-empty").classList.add("hidden");
  $("#result").classList.remove("hidden");
  $("#r-label").textContent = r.label;
  $("#r-sub").textContent = `${r.detector_mode} · panel ${r.part_id} · ${r.inspection_id}`;
  $("#r-conf").textContent = `${(r.confidence * 100).toFixed(0)}%`;
  const ring = $("#r-ring");
  ring.style.strokeDashoffset = String(226.2 * (1 - Math.min(1, Math.max(0, r.confidence))));
  ring.style.stroke = r.confidence >= 0.8 ? "var(--green)" : r.confidence >= 0.55 ? "var(--amber)" : "var(--red)";
  const sev = $("#r-severity");
  sev.textContent = `severity: ${r.severity.severity}`;
  sev.className = `badge sev-${r.severity.severity}`;
  $("#r-route").textContent = r.status.replaceAll("_", " ");
  $("#r-bars").innerHTML = Object.entries(r.class_probs)
    .sort((a, b) => b[1] - a[1])
    .map(([k, v], i) => `<div class="bar-row${i === 0 ? " top" : ""}"><span>${esc(k)}</span><div class="bar"><i data-w="${(v * 100).toFixed(1)}"></i></div><span>${(v * 100).toFixed(1)}%</span></div>`)
    .join("");
  const sal = $("#r-saliency"), salWrap = $("#r-saliency-wrap");
  if (r.saliency_png_base64) { sal.src = `data:image/png;base64,${r.saliency_png_base64}`; salWrap.classList.remove("hidden"); }
  else salWrap.classList.add("hidden");
  requestAnimationFrame(() => document.querySelectorAll("#r-bars .bar i").forEach((i) => { i.style.width = `${i.dataset.w}%`; }));
  $("#r-disclaimer").textContent = r.detector_disclaimer || "";
  $("#r-trace").innerHTML = r.trace.map((t, i) =>
    `<li ><span class="dot">${i + 1}</span><div><b>${esc(t.step)}</b><span>${esc(t.detail)}</span></div><time>${t.duration_ms} ms</time></li>`).join("");
  $("#r-report").innerHTML = md(r.report_markdown);
  $("#r-sources").innerHTML = r.retrieved.map((s) =>
    `<li>[${esc(s.doc_id)}] ${esc(s.title)} — ${esc(s.section)} (score ${s.score})</li>`).join("");
}

/* ---------- assistant chat ---------- */
function addMsg(text, who) {
  const div = document.createElement("div");
  div.className = `msg ${who}`;
  div.innerHTML = who === "assistant" ? md(text) : esc(text);
  $("#chat").appendChild(div);
  $("#chat").scrollTop = $("#chat").scrollHeight;
  return div;
}
async function ask(message) {
  addMsg(message, "user");
  const pending = addMsg("Searching the maintenance KB…", "assistant"); pending.classList.add("typing");
  try {
    const r = await api("/api/assistant/chat", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
    });
    pending.classList.remove("typing"); pending.innerHTML = md(r.answer_markdown) +
      `<div class="hint" style="margin-top:8px">${esc(r.assistant_mode)} · retrieval: ${esc(r.retrieval_mode)} · citations: ${r.citations.map(esc).join(", ") || "none"}</div>`;
  } catch (e) { pending.textContent = `Error: ${e.message}`; }
  $("#chat").scrollTop = $("#chat").scrollHeight;
}
$("#chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const v = $("#chat-input").value.trim();
  if (v) { $("#chat-input").value = ""; ask(v); }
});
document.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => ask(c.dataset.q)));

/* ---------- estimator ---------- */
$("#estimate-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  const body = {
    capacity_kwp: Number(f.get("capacity_kwp")),
    peak_sun_hours: Number(f.get("peak_sun_hours")),
    performance_ratio: Number(f.get("performance_ratio")),
    tariff_per_kwh: f.get("tariff_per_kwh") === "" ? null : Number(f.get("tariff_per_kwh")),
  };
  const box = $("#estimate-result");
  try {
    const r = await api("/api/estimate", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    box.classList.remove("hidden");
    box.innerHTML = `
      <div class="stat"><b>${r.daily_kwh}</b><span>kWh / day</span></div>
      <div class="stat"><b>${r.period_kwh}</b><span>kWh / 30 days</span></div>
      <div class="stat"><b>${r.annual_kwh}</b><span>kWh / year</span></div>
      ${r.savings_period !== undefined ? `<div class="stat"><b>₹${r.savings_period}</b><span>savings / 30 days at your tariff</span></div>` : ""}
      <div class="stat"><b>${r.co2_avoided_kg_period} kg</b><span>CO₂ avoided / 30 days (assumed factor)</span></div>
      <div class="stat"><b>${r.specific_yield_kwh_per_kwp_day}</b><span>kWh per kWp per day</span></div>
      <div class="assumptions"><b>${esc(r.formula)}</b><br>${r.assumptions.map(esc).join("<br>")}</div>`;
    drawHourly($("#estimate-chart"), body.capacity_kwp, body.peak_sun_hours);
  } catch (ex) {
    box.classList.remove("hidden");
    box.innerHTML = `<div class="error">${esc(ex.message)}</div>`;
  }
});

async function drawHourly(canvas, capacity_kwp, peak_sun_hours) {
  try {
    const r = await api("/api/estimate/hourly", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ capacity_kwp, peak_sun_hours }),
    });
    canvas.classList.remove("hidden");
    const x = canvas.getContext("2d"), W = canvas.width, H = canvas.height;
    x.clearRect(0, 0, W, H);
    const max = Math.max(...r.series.map((p) => p.kwh), 0.001), bw = W / 24;
    x.fillStyle = "#d97706";
    r.series.forEach((p, i) => {
      const h = (p.kwh / max) * (H - 34);
      x.beginPath();
      x.roundRect(i * bw + 2, H - 22 - h, bw - 4, h, 3);
      x.fill();
    });
    x.fillStyle = "#64748b"; x.font = "11px sans-serif";
    [0, 6, 12, 18, 23].forEach((h) => x.fillText(`${h}:00`, h * bw + 2, H - 6));
    return r;
  } catch { return null; }
}

/* ---------- review queue ---------- */
async function loadQueue() {
  try {
    const q = await api("/api/review?status=pending_review");
    $("#queue-empty").classList.toggle("hidden", q.count > 0);
    $("#queue-table").classList.toggle("hidden", q.count === 0);
    $("#queue-body").innerHTML = q.items.map((i) => `
      <tr>
        <td>${esc(i.inspection_id)}<br><small>${esc((i.created_at || "").slice(0, 19).replace("T", " "))}</small></td>
        <td>${esc(i.part_id)}<br><small>${esc(i.line_id)}</small></td>
        <td><b style="text-transform:capitalize">${esc(i.label)}</b> ${(i.confidence * 100).toFixed(0)}%<br><small>${esc(i.detector_mode)}</small></td>
        <td><span class="badge sev-${esc(i.severity.severity)}">${esc(i.severity.severity)}</span></td>
        <td>${i.gate_reasons.map(esc).join("; ")}</td>
        <td><div class="decide">
          <button class="approve" data-id="${esc(i.inspection_id)}" data-d="approve">Approve</button>
          <button class="reject" data-id="${esc(i.inspection_id)}" data-d="reject">Reject</button>
        </div></td>
      </tr>`).join("");
    document.querySelectorAll(".decide button").forEach((b) =>
      b.addEventListener("click", () => decide(b.dataset.id, b.dataset.d)));
  } catch (e) {
    $("#queue-empty").textContent = `Could not load queue: ${e.message}`;
    $("#queue-empty").classList.remove("hidden");
  }
}
async function decide(id, decision) {
  const reviewer = prompt("Reviewer name:", "operator");
  if (!reviewer) return;
  const note = prompt(`${decision === "approve" ? "Approve" : "Reject"} note (optional):`, "") || "";
  try {
    await api(`/api/review/${id}/${decision}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reviewer, note }),
    });
    await Promise.all([loadQueue(), loadHealth()]);
  } catch (e) { alert(e.message); }
}
$("#refresh-queue").addEventListener("click", loadQueue);

/* ---------- rooftop / weather / hourly (ported original features) ---------- */
$("#rooftop-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const box = $("#rooftop-result");
  try {
    const r = await api("/api/rooftop/analyze", { method: "POST", body: new FormData(e.target) });
    box.innerHTML = r.sizing
      ? `<b>${r.sizing.recommended_panels} panels · ${r.sizing.capacity_kwp} kWp</b> on ${r.sizing.usable_area_sqm} m² usable<br>≈ ${r.generation_estimate.daily_kwh} kWh/day, ${r.generation_estimate.annual_kwh} kWh/year<br>${esc(r.image.panel_like_note)}`
      : esc(r.sizing_note);
  } catch (ex) { box.textContent = ex.message; }
});
$("#weather-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const box = $("#weather-result");
  const city = new FormData(e.target).get("city");
  try {
    const r = await api(`/api/weather?city=${encodeURIComponent(city)}`);
    box.innerHTML = `<b>${esc(r.place.name)}</b>: ${r.temperature_c}°C, ${esc(r.condition)}, cloud ${r.cloud_cover_percent}%, humidity ${r.humidity_percent}%<br>Forecast peak sun hours today: <b>${r.forecast_peak_sun_hours_today}</b> — ${esc(r.solar_outlook)}<br>${esc(r.source)}`;
  } catch (ex) { box.textContent = ex.message; }
});
$("#hourly-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target), box = $("#hourly-result");
  try {
    const r = await api("/api/estimate/hourly", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ capacity_kwp: Number(f.get("capacity_kwp")), peak_sun_hours: Number(f.get("peak_sun_hours")) }),
    });
    await drawHourly($("#hourly-chart"), Number(f.get("capacity_kwp")), Number(f.get("peak_sun_hours")));
    box.innerHTML = `<b>${r.daily_kwh} kWh/day</b>, peak ${r.peak_avg_kw} kW avg at ${r.peak_hour}:00<br>${esc(r.assumptions[0])}`;
  } catch (ex) { box.textContent = ex.message; }
});

loadHealth();
loadQueue();
