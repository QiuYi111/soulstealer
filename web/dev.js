let selectedOfficialId = "yongde";

function esc(v) {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

async function fetchJson(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

async function refreshAll() {
  const w = await fetchJson("/api/dev/state");
  document.getElementById("llm-mode-select").value = w.llm_mode || "auto";
  document.getElementById("world-summary").textContent =
    `day=${w.day} (${w.date_label}) | lang=${w.language_style} | llm=${w.llm_mode}/${w.last_llm_source} | ap=${w.ap}/${w.max_ap} | pending=${w.pending_tasks} | ledger=${(w.tianyi_ledger || []).length}`;

  const provRows = Object.values(w.tianyi_provinces || {})
    .map((tp) => {
      const emp = (w.emperor_provinces || {})[tp.name] || {};
      return `<tr>
        <td><strong>${esc(tp.name)}</strong><br><span style="color:#eab308">${esc(emp.status_tag || "-")}</span></td>
        <td><span style="color:#38bdf8">${esc(tp.weather)}</span><br>${esc(tp.ground_truth)}<br><span style="color:#f87171">流言: ${esc((tp.active_rumors || []).join("、") || "无")}</span></td>
        <td style="color:#94a3b8">${esc(emp.summary || "-")}</td>
      </tr>`;
    })
    .join("");
  document.getElementById("provinces-table").innerHTML =
    `<thead><tr><th>Province</th><th>Tianyi Weather & Truth (皇帝不可见)</th><th>Emperor Impression (御案风闻)</th></tr></thead><tbody>${provRows}</tbody>`;

  const dispRows = (w.pending_dispatches || [])
    .map(
      (d) =>
        `<tr><td><strong>${esc(d.target_official_id)}</strong></td><td>第 ${d.deliver_day} 日</td><td>${esc(d.category)}</td><td>${esc(d.summary)}</td></tr>`
    )
    .join("");
  document.getElementById("dispatches-table").innerHTML =
    `<thead><tr><th>Target</th><th>Deliver Day</th><th>Category</th><th>Summary</th></tr></thead><tbody>${dispRows || "<tr><td colspan='4' style='color:#94a3b8'>暂无在途驿报</td></tr>"}</tbody>`;

  const ledgerRows = (w.tianyi_ledger || [])
    .slice(0, 20)
    .map(
      (e) => `<tr>
        <td><span class="pill">${esc(e.id)}</span><br><span style="color:#94a3b8">${esc(e.kind)}</span></td>
        <td>${esc(e.date_label)}<br>${esc(e.location)}</td>
        <td>${esc(e.actor)}</td>
        <td>${esc(e.summary)}</td>
        <td style="color:#38bdf8">${esc((e.visible_to || []).join(", "))}</td>
        <td style="color:#eab308">${esc((e.notify_agents || []).join(", ") || "-")}</td>
      </tr>`
    )
    .join("");
  document.getElementById("ledger-table").innerHTML =
    `<thead><tr><th>ID</th><th>Time/Loc</th><th>Actor</th><th>Summary</th><th>Visible To</th><th>Notify</th></tr></thead><tbody>${ledgerRows}</tbody>`;

  const offRows = Object.values(w.officials || {})
    .map(
      (o) => `<tr>
        <td><strong>${esc(o.name)}</strong> (${esc(o.career_status)})<br><span style="color:#94a3b8">${esc(o.id)}</span></td>
        <td>${(o.memory || []).slice(-2).map(esc).join("<br>")}</td>
      </tr>`
    )
    .join("");
  document.getElementById("officials-table").innerHTML =
    `<thead><tr><th>Official</th><th>Recent Private Memory</th></tr></thead><tbody>${offRows}</tbody>`;

  const memRows = (w.memorials || [])
    .map(
      (m) => `<tr>
        <td><span class="pill">${esc(m.id)}</span></td>
        <td>${esc(m.author_name)} (${esc(m.channel)})</td>
        <td>${esc(m.title)}</td>
        <td>${esc(m.status)}</td>
        <td>${(m.forwarded_to || []).map(esc).join(", ") || "-"}</td>
      </tr>`
    )
    .join("");
  document.getElementById("memorials-table").innerHTML =
    `<thead><tr><th>ID</th><th>Author</th><th>Title</th><th>Status</th><th>Forwarded</th></tr></thead><tbody>${memRows}</tbody>`;

  renderContextTabs(Object.values(w.officials || {}));
  await loadContext(selectedOfficialId);
}

function renderContextTabs(officials) {
  const box = document.getElementById("ctx-tabs");
  box.innerHTML = officials
    .map(
      (o) =>
        `<button class="tab-btn ${o.id === selectedOfficialId ? "active" : ""}" data-oid="${esc(o.id)}">${esc(o.name)} (${esc(o.id)})</button>`
    )
    .join("");
  box.querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", async () => {
      selectedOfficialId = btn.dataset.oid;
      renderContextTabs(officials);
      await loadContext(selectedOfficialId);
    });
  });
}

async function loadContext(oid) {
  const data = await fetchJson(`/api/context/${oid}`);
  const layers = data.layers;
  document.getElementById("ctx-meta").textContent =
    `visible_private_memorial_ids = [${(layers.visible_private_memorial_ids || []).join(", ")}]`;
  document.getElementById("ctx-layers").innerHTML = `
    <div class="layer-box"><h3>L0_public (全员公开)</h3><pre>${esc(layers.L0_public)}</pre></div>
    <div class="layer-box"><h3>L1_identity (人设与本省天时实况)</h3><pre>${esc(layers.L1_identity)}</pre></div>
    <div class="layer-box"><h3>L2_private (严格隔离私密)</h3><pre>${esc(layers.L2_private)}</pre></div>
    <div class="layer-box"><h3>L3_trigger (即时触发与SECRET_ACTION契约)</h3><pre>${esc(layers.L3_trigger)}</pre></div>
  `;
}

document.getElementById("llm-mode-select").addEventListener("change", async (e) => {
  await fetchJson("/api/dev/llm_mode", {
    method: "POST",
    body: JSON.stringify({ mode: e.target.value }),
  });
  await refreshAll();
});

document.getElementById("btn-refresh").addEventListener("click", refreshAll);
document.getElementById("btn-conclude").addEventListener("click", async () => {
  await fetchJson("/api/conclude", { method: "POST" });
  await refreshAll();
});
document.getElementById("btn-reset").addEventListener("click", async () => {
  await fetchJson("/api/reset", { method: "POST" });
  await refreshAll();
});

refreshAll();
