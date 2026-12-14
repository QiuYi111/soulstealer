const state = {
  world: null,
  selectedId: null,
  compareId: null,
  verticalMode: false,
  soundEnabled: true,
  selectedProvince: "浙江",
  selectedCounty: null,
  inboxGroupBy: "status",
  collapsedGroups: new Set(),
  toggledGroups: new Set(),
  dismissedAdvanceDay: null,
  forwardSelected: new Set(),
  courtParticipants: new Set(["fuheng", "liutongxun"]),
  courtQuote: null,
  courtEventSource: null,
};

const QUICK_STAMPS = ["知道了", "览"];

const MAP_COORDS = {
  "直隶": { x: 52, y: 20 },
  "山东": { x: 60, y: 40 },
  "江苏": { x: 66, y: 60 },
  "浙江": { x: 67, y: 78 },
  "湖广": { x: 40, y: 63 },
  "云南": { x: 20, y: 80 },
};

// ---- 宫廷音效 ----
let audioCtx = null;
function playPalaceSound(kind) {
  if (!state.soundEnabled) return;
  try {
    if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const now = audioCtx.currentTime;
    if (kind === "seal") {
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(160, now);
      osc.frequency.exponentialRampToValueAtTime(55, now + 0.14);
      gain.gain.setValueAtTime(0.2, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.16);
      osc.connect(gain).connect(audioCtx.destination);
      osc.start(now);
      osc.stop(now + 0.17);
    } else if (kind === "bell") {
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(528, now);
      gain.gain.setValueAtTime(0.11, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.52);
      osc.connect(gain).connect(audioCtx.destination);
      osc.start(now);
      osc.stop(now + 0.54);
    } else {
      const bufSize = audioCtx.sampleRate * 0.08;
      const buf = audioCtx.createBuffer(1, bufSize, audioCtx.sampleRate);
      const data = buf.getChannelData(0);
      for (let i = 0; i < bufSize; i += 1) data[i] = (Math.random() * 2 - 1) * (1 - i / bufSize);
      const src = audioCtx.createBufferSource();
      const filter = audioCtx.createBiquadFilter();
      filter.type = "bandpass";
      filter.frequency.value = 1800;
      const gain = audioCtx.createGain();
      gain.gain.value = 0.07;
      src.buffer = buf;
      src.connect(filter).connect(gain).connect(audioCtx.destination);
      src.start(now);
    }
  } catch (_) {}
}

function escapeHtml(str) {
  return String(str || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function isClassical() {
  return state.world?.language_style === "classical";
}

function getMemorialText(m) {
  if (isClassical()) {
    return {
      title: m.classical_title || m.title,
      content: m.classical_content || m.content,
      raw: m.classical_raw_evidence || m.raw_evidence,
    };
  }
  return { title: m.title, content: m.content, raw: m.raw_evidence };
}

function formatMemorialHtml(text) {
  return escapeHtml(text).replace(/(皇上|圣鉴|圣躬|圣明|天听|圣训|圣谕)/g, '<span class="honorific">$1</span>');
}

function showToast(msg) {
  const box = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = "edict-toast";
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

async function api(url, options = {}) {
  const resp = await fetch(url, { headers: { "Content-Type": "application/json" }, ...options });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw new Error(err.detail || "传旨受阻");
  }
  return resp.json();
}

async function loadState() {
  state.world = await api("/api/state");
  if (!state.selectedId && state.world.memorials.length > 0) {
    state.selectedId = state.world.memorials[0].id;
  }
  const contBtn = document.getElementById("btn-continue-autosave");
  if (contBtn) {
    if (state.world.has_autosave) contBtn.classList.remove("hidden");
    else contBtn.classList.add("hidden");
  }
  renderAll();
  const courtModal = document.getElementById("court-modal");
  if (courtModal && !courtModal.classList.contains("hidden")) {
    renderCourtRoster();
    renderCourtStagePortraits();
  }
  if (state.world.ending) showEndingModal(state.world.ending);
}

function renderAll() {
  if (!state.world) return;
  renderTopbar();
  renderInbox();
  renderDesk();
  renderCompare();
  syncSettingsLabels();
}

function renderTopbar() {
  const w = state.world;
  document.getElementById("date-label").textContent = w.date_label;

  const tokenBox = document.getElementById("ap-tokens");
  let pips = "";
  for (let i = 0; i < w.max_ap; i += 1) {
    pips += `<span class="token-pip ${i < w.ap ? "" : "spent"}"></span>`;
  }
  tokenBox.innerHTML = `<span>${isClassical() ? "密谕牌" : "密查令"}</span>${pips}`;

  const pend = document.getElementById("pending-pill");
  if (w.pending_tasks > 0) pend.classList.remove("hidden");
  else pend.classList.add("hidden");

  const timePill = document.getElementById("time-status-pill");
  const skipBtn = document.getElementById("btn-skip-time");
  if (timePill) {
    const pendingCnt = w.pending_memorials_count ?? w.memorials.filter((m) => m.status !== "rescripted" && m.status !== "archived").length;
    const transitCnt = w.in_transit_count ?? 0;
    const transitPart = transitCnt > 0 ? ` · 在途 ${transitCnt}` : "";
    const transitList = w.in_transit_dispatches || [];
    timePill.title = transitList.length
      ? transitList
          .map((d) => `${d.official_name}（${d.in_capital ? "京师候办" : "驿道在途"} · ${d.days_left}日后 · ${d.reason || "候奏"}）`)
          .join("\n")
      : "";
    if (pendingCnt > 0) {
      timePill.className = "time-status-pill";
      timePill.textContent = `待批 ${pendingCnt} 折${transitPart}`;
    } else {
      timePill.className = "time-status-pill ready";
      timePill.textContent = `本旬折毕 · 可推进时日${transitPart}`;
    }
  }
  if (skipBtn) {
    if (w.suggest_advance || (w.in_transit_count ?? 0) > 0) skipBtn.classList.remove("hidden");
    else skipBtn.classList.add("hidden");
  }

  const advBar = document.getElementById("time-advance-bar");
  if (advBar) {
    if (w.suggest_advance && state.dismissedAdvanceDay !== w.day) {
      advBar.classList.remove("hidden");
    } else {
      advBar.classList.add("hidden");
    }
  }
}

function resolveMemorialProvince(m) {
  const w = state.world;
  if (w && w.officials && w.officials[m.author_id]) {
    return w.officials[m.author_id].province;
  }
  const known = ["浙江", "江苏", "山东", "直隶", "湖广", "云南"];
  for (const p of known) {
    if ((m.author_title || "").includes(p) || (m.title || "").includes(p)) return p;
  }
  return "京师常政";
}

function getInboxGroups() {
  const w = state.world;
  const groups = new Map();
  const pushTo = (key, m) => {
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(m);
  };

  if (state.inboxGroupBy === "province") {
    for (const m of w.memorials) pushTo(resolveMemorialProvince(m), m);
  } else if (state.inboxGroupBy === "channel") {
    for (const m of w.memorials) pushTo(m.channel || "密折", m);
  } else {
    const pending = w.memorials.filter((m) => m.status !== "rescripted" && m.status !== "archived");
    const done = w.memorials.filter((m) => m.status === "rescripted" || m.status === "archived");
    if (pending.length > 0) groups.set("待批", pending);
    if (done.length > 0) groups.set("已批归档", done);
  }
  return Array.from(groups.entries());
}

function renderInbox() {
  const w = state.world;
  const list = document.getElementById("inbox-list");
  document.getElementById("inbox-count").textContent = `共 ${w.memorials.length} 封`;

  const renderCard = (m) => {
    const mt = getMemorialText(m);
    const active = m.id === state.selectedId ? "active" : "";
    const chCls = m.channel === "密折" ? "seal-secret" : "seal-public";
    const chText = m.channel === "密折" ? "密" : "明";
    const unreadStamp = m.status === "unread" ? `<span class="stamp-unread">封</span>` : "";
    const doneStamp =
      m.status === "rescripted"
        ? `<span class="stamp-done">已批</span>`
        : m.status === "archived"
          ? `<span class="stamp-done">留中</span>`
          : "";
    return `
      <div class="folder-card ${active}" data-id="${m.id}">
        <div class="folder-top">
          <div class="folder-badges">${unreadStamp}<span class="seal-tag ${chCls}">${chText}</span></div>
          ${doneStamp}
        </div>
        <div class="folder-title">${escapeHtml(mt.title)}</div>
        <div class="folder-foot">
          <span>${escapeHtml(m.author_name)} · ${escapeHtml(m.date_label)}</span>
          <button class="btn-ink-mini compare-btn" data-compare-id="${m.id}">对照</button>
        </div>
      </div>
    `;
  };

  const groupEntries = getInboxGroups();
  let html = "";
  for (const [groupName, items] of groupEntries) {
    const groupKey = `${state.inboxGroupBy}:${groupName}`;
    if (
      state.inboxGroupBy === "status" &&
      groupName === "已批归档" &&
      items.length > 3 &&
      !state.toggledGroups.has(groupKey)
    ) {
      state.collapsedGroups.add(groupKey);
    }
    const isCollapsed = state.collapsedGroups.has(groupKey);
    const chevron = isCollapsed ? "▸" : "▾";
    html += `
      <div class="folder-group-header" data-group-key="${escapeHtml(groupKey)}">
        <span>${escapeHtml(groupName)}</span>
        <span class="folder-group-chevron">${items.length} ${chevron}</span>
      </div>
    `;
    if (!isCollapsed) {
      html += items.map(renderCard).join("");
    }
  }
  const prevScrollTop = list.scrollTop;
  list.innerHTML = html;
  list.scrollTop = prevScrollTop;

  const foldAllBtn = document.getElementById("btn-toggle-all-groups");
  if (foldAllBtn) {
    const allCollapsed =
      groupEntries.length > 0 &&
      groupEntries.every(([g]) => state.collapsedGroups.has(`${state.inboxGroupBy}:${g}`));
    foldAllBtn.textContent = allCollapsed ? "全展" : "全收";
  }

  list.querySelectorAll(".folder-group-header").forEach((hdr) => {
    hdr.addEventListener("click", () => {
      const key = hdr.dataset.groupKey;
      state.toggledGroups.add(key);
      if (state.collapsedGroups.has(key)) state.collapsedGroups.delete(key);
      else state.collapsedGroups.add(key);
      renderInbox();
    });
  });

  list.querySelectorAll(".folder-card").forEach((el) => {
    el.addEventListener("click", async (e) => {
      if (e.target.classList.contains("compare-btn")) return;
      const id = el.dataset.id;
      if (state.selectedId !== id) {
        state.forwardSelected.clear();
        playPalaceSound("paper");
      }
      state.selectedId = id;
      const m = state.world.memorials.find((x) => x.id === id);
      if (m && m.status === "unread") {
        m.status = "read";
        api(`/api/memorials/${id}/read`, { method: "POST" }).catch(() => {});
      }
      renderAll();
    });
  });

  list.querySelectorAll(".compare-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      state.compareId = btn.dataset.compareId;
      playPalaceSound("paper");
      renderDesk();
      renderCompare();
    });
  });
}

function renderMemorialBodyBlock(m) {
  const mt = getMemorialText(m);
  if (state.verticalMode) {
    const resCol = m.rescript ? `<span class="vertical-rescript-col">朱批：${escapeHtml(m.rescript)}</span>` : "";
    return `
      <div class="accordion-memorial-wrap" id="accordion-scroll-wrap">
        <div class="vertical-scroll-body">
          <span class="vertical-cover-strip">${escapeHtml(m.channel)} · ${escapeHtml(mt.title)}</span>
          ${formatMemorialHtml(mt.content)}
          ${resCol}
        </div>
      </div>
    `;
  }
  const paragraphs = String(mt.content || "")
    .split(/\n+/)
    .map((p) => p.trim())
    .filter(Boolean);
  const parasHtml = (paragraphs.length ? paragraphs : [mt.content || ""])
    .map((p) => `<p class="book-para">${formatMemorialHtml(p)}</p>`)
    .join("");
  return `<div class="horizontal-body">${parasHtml}</div>`;
}

function renderDesk() {
  const card = document.getElementById("primary-card");
  const grid = document.getElementById("desk-grid");
  if (state.compareId) grid.classList.add("dual");
  else grid.classList.remove("dual");

  const m = state.world.memorials.find((x) => x.id === state.selectedId);
  if (!m) {
    card.innerHTML = `<div class="sheet-empty">请自左侧择折御览</div>`;
    return;
  }

  const prevInput = document.getElementById("rescript-input");
  const prevDraft =
    prevInput && card.dataset.renderedMemorialId === m.id
      ? {
          text: prevInput.value,
          focused: document.activeElement === prevInput,
          selStart: prevInput.selectionStart,
          selEnd: prevInput.selectionEnd,
        }
      : null;

  const renderSig = `${m.id}|${m.status}|${m.raw_evidence_unlocked}|${m.rescript || ""}|${state.verticalMode}|${state.world.language_style}`;
  if (prevDraft && prevDraft.focused && card.dataset.renderSig === renderSig) {
    return;
  }
  card.dataset.renderedMemorialId = m.id;
  card.dataset.renderSig = renderSig;

  const mt = getMemorialText(m);
  const cl = isClassical();
  const authorObj = state.world.officials[m.author_id];
  const portraitSrc = authorObj ? authorObj.portrait : "/static/assets/portraits/zhangbao.jpg";
  const statusTag = authorObj ? authorObj.career_status : "外省督抚";

  const forwardNames = (m.forwarded_to || [])
    .map((oid) => state.world.officials[oid]?.name || oid)
    .join("、");

  let evidenceHtml = "";
  if (m.raw_evidence_unlocked && mt.raw) {
    evidenceHtml = `
      <div class="archive-box">
        <div class="archive-box-title">${cl ? "密勘原案底稿" : "密查原案"}</div>
        <div class="archive-text">${escapeHtml(mt.raw)}</div>
      </div>
    `;
  } else if (mt.raw) {
    evidenceHtml = `
      <div class="archive-box">
        <button class="btn-imperial btn-cinnabar" id="btn-audit-memorial">${cl ? "遣粘杆处密勘原案" : "调阅地方原案"}</button>
      </div>
    `;
  }

  const rescriptDisplay = m.rescript
    ? `<div class="vermilion-reply">朱批：「${escapeHtml(m.rescript)}」${forwardNames ? `<div class="vermilion-sub">抄发：${escapeHtml(forwardNames)}</div>` : ""}</div>`
    : m.status === "archived"
      ? `<div class="vermilion-reply" style="color:var(--text-light-muted);border-color:var(--ink-border-soft);">【已留中存案 · 未下朱批】</div>`
      : "";

  const otherOfficials = Object.values(state.world.officials).filter((o) => o.id !== m.author_id);
  const stampsHtml = QUICK_STAMPS.map(
    (s) => `<button class="stamp-seal-btn" data-stamp="${escapeHtml(s)}">${escapeHtml(s)}</button>`
  ).join("");
  const forwardHtml = otherOfficials
    .map((o) => {
      const sel = state.forwardSelected.has(o.id) ? "selected" : "";
      return `<span class="ivory-tablet forward-tablet ${sel}" data-oid="${o.id}">${escapeHtml(o.name)}</span>`;
    })
    .join("");

  const isHandled = m.status === "rescripted" || m.status === "archived";
  const rescriptDeskHtml = isHandled
    ? ""
    : `
    <div class="rescript-desk">
      <div class="rescript-top-bar">
        <span class="rescript-desk-title">朱批</span>
        <div class="stamp-tray">${stampsHtml}</div>
      </div>
      <textarea id="rescript-input" placeholder="批示..."></textarea>
      <div class="rescript-foot">
        <div class="tablet-picker-row">
          <span>抄发：</span>
          ${forwardHtml}
        </div>
        <div style="display:flex;gap:8px;align-items:center;">
          <button class="btn-imperial btn-gold-line" id="btn-archive-memorial" title="不发朱批，仅留中归档">留中存案</button>
          <button class="btn-imperial btn-cinnabar" id="btn-submit-rescript">用宝</button>
        </div>
      </div>
    </div>`;

  card.innerHTML = `
    <div class="memorial-banner">
      <div class="author-portrait-frame" data-oid="${escapeHtml(m.author_id)}" title="点击查看履历与已知案卷"><img src="${escapeHtml(portraitSrc)}" alt="${escapeHtml(m.author_name)}" /></div>
      <div class="banner-info">
        <div class="sheet-title-row">
          <h2 class="sheet-title">${escapeHtml(mt.title)}</h2>
          <div class="banner-tools">
            <button class="btn-ink-mini" id="btn-toggle-layout">${state.verticalMode ? "横阅" : "竖阅"}</button>
            <button class="btn-ink-mini" id="btn-toggle-lang">${cl ? "白话" : "文言"}</button>
            <button class="btn-ink-mini" id="btn-pin-compare">对照</button>
          </div>
        </div>
        <div class="sheet-meta">
          <span><span class="meta-office">${escapeHtml(m.author_title)}</span> <strong>${escapeHtml(m.author_name)}</strong></span>
          <span>${escapeHtml(m.channel)}</span>
          <span>${escapeHtml(m.date_label)}</span>
          <span class="mood-badge">${escapeHtml(statusTag)}</span>
        </div>
      </div>
    </div>

    ${renderMemorialBodyBlock(m)}
    ${evidenceHtml}
    ${rescriptDisplay}
    ${rescriptDeskHtml}
  `;

  if (prevDraft && !isHandled) {
    const newInput = document.getElementById("rescript-input");
    if (newInput) {
      newInput.value = prevDraft.text;
      if (prevDraft.focused) {
        newInput.focus();
        try {
          newInput.setSelectionRange(prevDraft.selStart, prevDraft.selEnd);
        } catch (_) {}
      }
    }
  }

  const accWrap = document.getElementById("accordion-scroll-wrap");
  if (accWrap) {
    requestAnimationFrame(() => {
      accWrap.scrollLeft = accWrap.scrollWidth;
    });
    accWrap.addEventListener(
      "wheel",
      (ev) => {
        if (Math.abs(ev.deltaY) > Math.abs(ev.deltaX)) {
          ev.preventDefault();
          accWrap.scrollLeft -= ev.deltaY;
        }
      },
      { passive: false }
    );
  }

  document.getElementById("btn-toggle-layout").addEventListener("click", () => {
    state.verticalMode = !state.verticalMode;
    playPalaceSound("paper");
    syncSettingsLabels();
    renderDesk();
  });

  const portraitFrame = card.querySelector(".author-portrait-frame");
  if (portraitFrame && state.world.officials[m.author_id]) {
    portraitFrame.addEventListener("click", () => openOfficialDossier(m.author_id));
  }

  document.getElementById("btn-toggle-lang").addEventListener("click", async () => {
    const nextStyle = isClassical() ? "vernacular" : "classical";
    await api("/api/language", { method: "POST", body: JSON.stringify({ style: nextStyle }) });
    playPalaceSound("paper");
    await loadState();
  });

  document.getElementById("btn-pin-compare").addEventListener("click", () => {
    state.compareId = m.id;
    renderDesk();
    renderCompare();
  });

  const auditBtn = document.getElementById("btn-audit-memorial");
  if (auditBtn) {
    auditBtn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/memorials/${m.id}/audit`, { method: "POST" });
        const idx = state.world.memorials.findIndex((x) => x.id === m.id);
        if (idx !== -1) state.world.memorials[idx] = res.memorial;
        state.world.ap = res.ap;
        playPalaceSound("paper");
        await loadState();
      } catch (err) {
        showToast(err.message);
      }
    });
  }

  card.querySelectorAll(".stamp-seal-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.getElementById("rescript-input").value = b.dataset.stamp;
    });
  });

  card.querySelectorAll(".forward-tablet").forEach((tab) => {
    tab.addEventListener("click", () => {
      const oid = tab.dataset.oid;
      if (state.forwardSelected.has(oid)) {
        state.forwardSelected.delete(oid);
        tab.classList.remove("selected");
      } else {
        state.forwardSelected.add(oid);
        tab.classList.add("selected");
      }
    });
  });

  const archiveBtn = document.getElementById("btn-archive-memorial");
  if (archiveBtn) {
    archiveBtn.addEventListener("click", async () => {
      try {
        playPalaceSound("paper");
        await api(`/api/memorials/${m.id}/archive`, { method: "POST" });
        state.forwardSelected.clear();
        await loadState();
        showToast("已将此折留中存案，未下朱批。");
      } catch (err) {
        showToast(err.message);
      }
    });
  }

  const submitBtn = document.getElementById("btn-submit-rescript");
  if (submitBtn) {
    submitBtn.addEventListener("click", async () => {
      const text = document.getElementById("rescript-input").value.trim();
      if (!text) return;
      const forwardTo = Array.from(state.forwardSelected);
      try {
        playPalaceSound("seal");
        await api(`/api/memorials/${m.id}/rescript`, {
          method: "POST",
          body: JSON.stringify({ rescript: text, forward_to: forwardTo }),
        });
        state.forwardSelected.clear();
        await loadState();
        showToast("朱批已发出。");
      } catch (err) {
        showToast(err.message);
      }
    });
  }
}

function renderCompare() {
  const card = document.getElementById("compare-card");
  const body = document.getElementById("compare-body");
  if (!state.compareId) {
    card.classList.add("hidden");
    return;
  }
  const m = state.world.memorials.find((x) => x.id === state.compareId);
  if (!m) {
    card.classList.add("hidden");
    return;
  }
  const mt = getMemorialText(m);
  card.classList.remove("hidden");
  const rawHtml =
    m.raw_evidence_unlocked && mt.raw
      ? `<div class="archive-box"><div class="archive-box-title">密查原案</div><div class="archive-text">${escapeHtml(mt.raw)}</div></div>`
      : "";
  const resHtml = m.rescript ? `<div class="vermilion-reply">朱批：「${escapeHtml(m.rescript)}」</div>` : "";

  body.innerHTML = `
    <div class="memorial-banner" style="padding-bottom:10px;margin-bottom:12px;">
      <div class="banner-info">
        <h3 class="sheet-title" style="font-size:1.1rem;">${escapeHtml(mt.title)}</h3>
        <div class="sheet-meta">
          <span><span class="meta-office">${escapeHtml(m.author_title)}</span> <strong>${escapeHtml(m.author_name)}</strong></span>
          <span>${escapeHtml(m.channel)}</span>
        </div>
      </div>
    </div>
    <div class="horizontal-body">${formatMemorialHtml(mt.content)}</div>
    ${rawHtml}
    ${resHtml}
  `;
}

function formatBioParagraphs(text, fallback = "暂无史料记载。") {
  const parts = String(text || "")
    .split(/\n+/)
    .map((x) => x.trim())
    .filter(Boolean);
  if (!parts.length) return `<p>${escapeHtml(fallback)}</p>`;
  return parts.map((x) => `<p>${escapeHtml(x)}</p>`).join("");
}

async function openEmpireDossier() {
  try {
    const data = await api("/api/dossier/empire");
    const c = data.compendium || {};
    const empRels = Object.entries(c.emperor_relationships || {});
    const empRelsHtml = empRels.length
      ? empRels
          .map(
            ([person, note]) => `
            <div class="dossier-event-item">
              <div class="dossier-event-meta">${escapeHtml(person)}</div>
              <div>${escapeHtml(note)}</div>
            </div>`
          )
          .join("")
      : `<div class="dossier-event-item">暂无君臣渊源记载</div>`;

    document.getElementById("dossier-title").textContent = "大清国情志与乾隆御传";
    document.getElementById("dossier-body").innerHTML = `
      <div class="dossier-hero">
        <div class="title-seal-large" style="width:58px;height:58px;margin:0;font-size:1.25rem;flex-shrink:0;">御<br />览</div>
        <div>
          <div class="dossier-hero-name">爱新觉罗 · 弘历</div>
          <div class="dossier-hero-meta">${escapeHtml(data.date_label)} · 乾隆三十三年 · 户部库银 ${data.treasury_silver_wan} 万两</div>
        </div>
      </div>
      <div class="dossier-section-title">圣躬小传 · 乾隆三十三年</div>
      <div class="dossier-bio">${formatBioParagraphs(c.emperor_bio)}</div>
      <div class="dossier-section-title">大清典制与天下大势</div>
      <div class="dossier-bio">${formatBioParagraphs(c.dynasty_context)}</div>
      <div class="dossier-section-title">大清财赋与经济底盘</div>
      <div class="dossier-bio">${formatBioParagraphs(c.national_economy)}</div>
      <div class="dossier-section-title">圣躬亲贵与君臣渊源</div>
      <div class="dossier-event-list">${empRelsHtml}</div>
      <div class="dossier-section-title">戊子春夏 · 当朝三患</div>
      <div class="dossier-bio">${formatBioParagraphs(c.current_crises)}</div>
    `;
    document.querySelector(".dossier-hall")?.classList.remove("tianyi-reveal-hall");
    document.getElementById("dossier-modal").classList.remove("hidden");
  } catch (err) {
    showToast(err.message);
  }
}

// ---- 臣僚履历与已知案卷 ----
async function openOfficialDossier(officialId) {
  try {
    const data = await api(`/api/dossier/official/${encodeURIComponent(officialId)}`);
    const o = data.official;
    document.getElementById("dossier-title").textContent = `${o.name} · 履历与已知案卷`;

    const eventsHtml = (data.known_events || []).length
      ? data.known_events
          .map(
            (e) => `
            <div class="dossier-event-item">
              <div class="dossier-event-meta">${escapeHtml(e.date_label)} · ${escapeHtml(e.location)} · ${escapeHtml(e.actor)}</div>
              <div>${escapeHtml(e.summary)}</div>
            </div>`
          )
          .join("")
      : `<div class="dossier-event-item">尚无公开记录</div>`;

    const memsHtml = (data.memorials || []).length
      ? data.memorials
          .map(
            (m) => `
            <button class="map-mem-item dossier-mem-jump" data-mid="${escapeHtml(m.id)}" style="text-align:left;width:100%;background:var(--ink-void);border:1px solid var(--ink-border);">
              <strong>${escapeHtml(isClassical() ? m.classical_title : m.title)}</strong> · ${escapeHtml(m.date_label)} · ${escapeHtml(m.channel)}
            </button>`
          )
          .join("")
      : `<div class="dossier-event-item">尚无关联奏折</div>`;

    const relsHtml = (o.relationships || []).length
      ? o.relationships
          .map(
            (r) => `
            <button class="map-mem-item dossier-rel-jump" data-oid="${escapeHtml(r.id)}" style="text-align:left;width:100%;background:var(--ink-void);border:1px solid var(--ink-border);">
              <div class="dossier-event-meta">${escapeHtml(r.name)}${r.title ? ` · ${escapeHtml(r.title)}` : ""}</div>
              <div>${escapeHtml(r.note)}</div>
            </button>`
          )
          .join("")
      : `<div class="dossier-event-item">尚无官制统属记载</div>`;

    const locText = o.county ? `${o.province} · ${o.county}` : o.province;
    const capText = o.in_capital ? "在京" : o.summon_arrive_day ? `赴京在途` : "驻外";
    const supText = o.superior_name ? `直属上宪：${o.superior_name}` : "直达天听";
    const selfAddr = o.self_address || "微臣";
    document.getElementById("dossier-body").innerHTML = `
      <div class="dossier-hero">
        <img src="${escapeHtml(o.portrait)}" alt="${escapeHtml(o.name)}" />
        <div>
          <div class="dossier-hero-name">${escapeHtml(o.name)}</div>
          <div class="dossier-hero-meta">${escapeHtml(o.title)} · ${escapeHtml(locText)} · ${escapeHtml(o.career_status)} · ${capText} · 自称「${escapeHtml(selfAddr)}」 · ${escapeHtml(supText)}</div>
        </div>
      </div>
      <div class="dossier-section-title">吏部履历档</div>
      <div class="dossier-bio">${formatBioParagraphs(o.historical_bio)}</div>
      <div class="dossier-section-title">官制统属与公事渊源</div>
      <div class="dossier-event-list">${relsHtml}</div>
      <div class="dossier-section-title">皇上已知大事</div>
      <div class="dossier-event-list">${eventsHtml}</div>
      <div class="dossier-section-title">关联奏折</div>
      <div class="dossier-event-list">${memsHtml}</div>
    `;

    document.querySelectorAll("#dossier-body .dossier-rel-jump").forEach((btn) => {
      btn.addEventListener("click", () => openOfficialDossier(btn.dataset.oid));
    });

    document.querySelectorAll("#dossier-body .dossier-mem-jump").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedId = btn.dataset.mid;
        document.getElementById("dossier-modal").classList.add("hidden");
        document.getElementById("map-modal").classList.add("hidden");
        document.getElementById("court-modal").classList.add("hidden");
        renderAll();
      });
    });

    document.querySelector(".dossier-hall")?.classList.remove("tianyi-reveal-hall");
    document.getElementById("dossier-modal").classList.remove("hidden");
  } catch (err) {
    showToast(err.message);
  }
}

// ---- 六省与县域互动舆图 ----
function openMapModal() {
  document.getElementById("map-modal").classList.remove("hidden");
  renderMap();
}

async function renderMap() {
  const w = state.world;
  const provMap = w.emperor_provinces || {};
  const pinsLayer = document.getElementById("map-pins-layer");
  pinsLayer.innerHTML = Object.values(provMap)
    .map((p) => {
      const pos = MAP_COORDS[p.name] || { x: 50, y: 50 };
      const sel = p.name === state.selectedProvince ? "selected" : "";
      return `
        <div class="map-pin ${sel}" data-prov="${escapeHtml(p.name)}" style="left:${pos.x}%;top:${pos.y}%">
          <div class="map-pin-name">${escapeHtml(p.name)}</div>
          <div class="map-pin-mood">${escapeHtml(p.status_tag)}</div>
        </div>
      `;
    })
    .join("");

  pinsLayer.querySelectorAll(".map-pin").forEach((el) => {
    el.addEventListener("click", () => {
      state.selectedProvince = el.dataset.prov;
      state.selectedCounty = null;
      renderMap();
    });
  });

  const p = provMap[state.selectedProvince] || Object.values(provMap)[0];
  const countyQ = state.selectedCounty ? `?county=${encodeURIComponent(state.selectedCounty)}` : "";
  const dossier = await api(`/api/dossier/location/${encodeURIComponent(p.name)}${countyQ}`);

  const counties = dossier.counties || [];
  const sc = dossier.selected_county;

  // Render county sub-pins for the selected province directly onto the map canvas
  const countyPinsHtml = counties
    .map((c) => {
      const cSel = sc && sc.id === c.id ? "selected" : "";
      return `<div class="map-county-pin ${cSel}" data-cid="${escapeHtml(c.id)}" style="left:${c.x ?? 50}%;top:${c.y ?? 50}%">${escapeHtml(c.name)}</div>`;
    })
    .join("");
  pinsLayer.insertAdjacentHTML("beforeend", countyPinsHtml);
  pinsLayer.querySelectorAll(".map-county-pin").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.stopPropagation();
      state.selectedCounty = el.dataset.cid;
      renderMap();
    });
  });
  const countyTabsHtml = counties.length
    ? `<div class="county-tabs">
         <button class="county-tab ${!sc ? "active" : ""}" data-cid="">全境</button>
         ${counties
           .map((c) => `<button class="county-tab ${sc && sc.id === c.id ? "active" : ""}" data-cid="${escapeHtml(c.id)}">${escapeHtml(c.name)}</button>`)
           .join("")}
       </div>`
    : "";

  const officialsHtml = (dossier.officials || [])
    .map(
      (o) => `
      <div class="map-official-chip" data-oid="${escapeHtml(o.id)}" title="点击查看履历">
        <img src="${escapeHtml(o.portrait)}" alt="${escapeHtml(o.name)}" />
        <div>
          <div class="map-official-chip-name">${escapeHtml(o.name)}</div>
          <div class="map-official-chip-title">${escapeHtml(o.title)}</div>
        </div>
      </div>`
    )
    .join("");

  const provBio = (dossier.impression && dossier.impression.province_bio) || p.province_bio || "";
  const titleLine = sc ? `${p.name} · ${sc.prefecture} · ${sc.name}` : p.name;
  const tagLine = sc ? sc.known_tag : p.status_tag;
  const descHtml = sc
    ? `<p class="map-prov-notes" style="margin-bottom:6px;color:var(--text-light);">${escapeHtml(sc.gazetteer_bio)}</p>
       <p class="map-prov-notes">${escapeHtml(sc.known_summary)}</p>`
    : `${provBio ? `<p class="map-prov-notes" style="margin-bottom:6px;color:var(--text-light);">${escapeHtml(provBio)}</p>` : ""}
       <p class="map-prov-notes">${escapeHtml(p.summary)}</p>`;

  const detailBox = document.getElementById("map-prov-detail");
  detailBox.innerHTML = `
    ${countyTabsHtml}
    <div style="font-weight:700;color:var(--gold-muted);font-size:1rem;margin-bottom:6px;">${escapeHtml(titleLine)} · ${escapeHtml(tagLine)}</div>
    ${descHtml}
    <div class="map-officials-row">${officialsHtml}</div>
  `;

  detailBox.querySelectorAll(".county-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedCounty = btn.dataset.cid || null;
      renderMap();
    });
  });

  detailBox.querySelectorAll(".map-official-chip").forEach((chip) => {
    chip.addEventListener("click", () => openOfficialDossier(chip.dataset.oid));
  });

  const memBox = document.getElementById("map-prov-memorials");
  const relatedMems = dossier.memorials || [];
  const eventsHtml = (dossier.known_events || [])
    .slice(-3)
    .map((e) => `<div class="map-mem-item" style="cursor:default;color:var(--text-light-muted);">${escapeHtml(e.date_label)} · ${escapeHtml(e.summary)}</div>`)
    .join("");

  memBox.innerHTML =
    (eventsHtml ? `<h3>已知大事</h3>${eventsHtml}` : "") +
    (relatedMems.length
      ? `<h3 style="margin-top:8px;">相关奏折</h3>` +
        relatedMems
          .slice(0, 4)
          .map(
            (m) =>
              `<div class="map-mem-item map-mem-link" data-mid="${escapeHtml(m.id)}">${escapeHtml(m.author_name)} · ${escapeHtml(isClassical() ? m.classical_title : m.title)}</div>`
          )
          .join("")
      : "");

  memBox.querySelectorAll(".map-mem-link").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedId = btn.dataset.mid;
      document.getElementById("map-modal").classList.add("hidden");
      renderAll();
    });
  });
}

// ---- 朝堂 ----
function renderCourtRoster() {
  if (!state.world) return;
  const officials = Object.values(state.world.officials || {});
  const capital = officials.filter((o) => o.in_capital);
  const provincial = officials.filter((o) => !o.in_capital);

  // Prune any participants no longer in capital
  for (const oid of Array.from(state.courtParticipants)) {
    if (!state.world.officials[oid]?.in_capital) {
      state.courtParticipants.delete(oid);
    }
  }
  if (state.courtParticipants.size === 0 && capital.length > 0) {
    capital.slice(0, 2).forEach((o) => state.courtParticipants.add(o.id));
  }

  const capBox = document.getElementById("court-capital-roster");
  capBox.innerHTML = capital
    .map((o) => {
      const sel = state.courtParticipants.has(o.id);
      const returnBtn =
        o.province !== "直隶"
          ? `<button class="btn-return-post" data-oid="${o.id}">回任</button>`
          : "";
      const seal = sel ? `<span class="roster-seal">入殿</span>` : "";
      return `
        <div class="roster-item capital ${sel ? "selected" : ""}" data-oid="${o.id}">
          <div class="roster-item-main">
            <div class="roster-item-name">${escapeHtml(o.name)}</div>
            <div class="roster-item-sub">${escapeHtml(o.title)}</div>
          </div>
          ${returnBtn}
          ${seal}
        </div>
      `;
    })
    .join("");

  capBox.querySelectorAll(".roster-item.capital").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (e.target.classList.contains("btn-return-post")) return;
      const oid = el.dataset.oid;
      if (state.courtParticipants.has(oid)) state.courtParticipants.delete(oid);
      else state.courtParticipants.add(oid);
      renderCourtRoster();
      renderCourtStagePortraits();
    });
  });

  capBox.querySelectorAll(".btn-return-post").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        await api("/api/court/return", { method: "POST", body: JSON.stringify({ official_id: btn.dataset.oid }) });
        playPalaceSound("paper");
        await loadState();
        showToast("已谕令该臣僚陛辞出京回任。");
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  const provBox = document.getElementById("court-provincial-roster");
  provBox.innerHTML = provincial
    .map((o) => {
      const actionHtml =
        o.summon_arrive_day != null
          ? `<span class="roster-status-tag">在途 · 余 ${Math.max(1, o.summon_arrive_day - state.world.day)} 日</span>`
          : `<button class="btn-summon" data-oid="${o.id}">传旨进京</button>`;
      const subText =
        o.summon_arrive_day != null
          ? `${escapeHtml(o.title)} · 赴京途中`
          : `${escapeHtml(o.title)} · 驿程 ${o.travel_days ?? 10} 日`;
      return `
        <div class="roster-item provincial">
          <div class="roster-item-main">
            <div class="roster-item-name">${escapeHtml(o.name)}</div>
            <div class="roster-item-sub">${subText}</div>
          </div>
          ${actionHtml}
        </div>
      `;
    })
    .join("");

  provBox.querySelectorAll(".btn-summon").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api("/api/court/summon", {
          method: "POST",
          body: JSON.stringify({ official_id: btn.dataset.oid }),
        });
        playPalaceSound("seal");
        await loadState();
        const off = res.official;
        showToast(`已传旨召${off.name}星夜进京，预计 ${off.travel_days ?? off.summon_arrive_day - state.world.day} 日后抵京。`);
      } catch (err) {
        showToast(err.message);
      }
    });
  });
}

function openCourtModal() {
  document.getElementById("court-modal").classList.remove("hidden");
  renderCourtRoster();

  const sel = document.getElementById("court-evidence-select");
  sel.innerHTML =
    `<option value="">不另掷折</option>` +
    state.world.memorials
      .map((m) => `<option value="${m.id}">${escapeHtml(m.author_name)} · ${escapeHtml(getMemorialText(m).title)}</option>`)
      .join("");

  renderCourtStagePortraits();
}

function renderCourtStagePortraits(speakingId = null) {
  const box = document.getElementById("court-stage-portraits");
  const isActive = Boolean(state.world?.court?.active);
  box.innerHTML = Array.from(state.courtParticipants)
    .map((oid) => {
      const o = state.world.officials[oid];
      if (!o || !o.in_capital) return "";
      const spCls = oid === speakingId ? "speaking" : "";
      const decreeHtml = isActive
        ? `<div class="court-decree-btns">
             <button class="btn-decree" data-target="${o.id}" data-act="reprimand">申饬</button>
             <button class="btn-decree" data-target="${o.id}" data-act="praise">嘉奖</button>
             <button class="btn-decree" data-target="${o.id}" data-act="dismiss">革职</button>
           </div>`
        : "";
      return `
        <div class="court-actor-card ${spCls}">
          <img src="${escapeHtml(o.portrait)}" alt="${escapeHtml(o.name)}" class="court-portrait-btn" data-oid="${escapeHtml(o.id)}" title="点击查看履历" />
          <div class="court-actor-info">
            <div class="court-actor-name">${escapeHtml(o.name)}</div>
            <div class="court-actor-status">${escapeHtml(o.career_status)}</div>
            ${decreeHtml}
          </div>
        </div>
      `;
    })
    .join("");

  box.querySelectorAll(".btn-decree").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!state.world.court?.active || state.courtEventSource) return;
      try {
        playPalaceSound("seal");
        const court = await api("/api/court/decree", {
          method: "POST",
          body: JSON.stringify({ target_id: btn.dataset.target, action: btn.dataset.act }),
        });
        const lastTurn = court.transcript[court.transcript.length - 1];
        if (lastTurn) appendTurnCard(lastTurn);
        await loadState();
        renderCourtStagePortraits();
        streamCourtRounds(Math.max(1, state.courtParticipants.size));
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  box.querySelectorAll(".court-portrait-btn").forEach((img) => {
    img.addEventListener("click", () => openOfficialDossier(img.dataset.oid));
  });

  renderCourtMentionBar();
  renderCourtQuotePreview();
}

function renderCourtMentionBar() {
  const bar = document.getElementById("court-mention-bar");
  if (!bar || !state.world) return;
  const chips = Array.from(state.courtParticipants)
    .map((oid) => state.world.officials[oid])
    .filter((o) => o && o.in_capital)
    .map((o) => `<button class="mention-chip" data-name="${escapeHtml(o.name)}">@${escapeHtml(o.name)}</button>`)
    .join("");
  bar.innerHTML = chips ? `<span class="summons-label" style="font-size:0.74rem;">点名</span>${chips}` : "";

  bar.querySelectorAll(".mention-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = document.getElementById("court-interject-input");
      const tag = `@${btn.dataset.name} `;
      if (!input.value.includes(`@${btn.dataset.name}`)) {
        input.value = `${tag}${input.value}`;
      }
      input.focus();
    });
  });
}

function renderCourtQuotePreview() {
  const box = document.getElementById("court-quote-preview");
  if (!box) return;
  if (!state.courtQuote) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }
  box.classList.remove("hidden");
  box.innerHTML = `
    <span>引用 ${escapeHtml(state.courtQuote.speaker)}：「${escapeHtml(state.courtQuote.excerpt)}」</span>
    <button class="btn-clear-quote" id="btn-clear-court-quote" title="取消引用">×</button>
  `;
  const clearBtn = document.getElementById("btn-clear-court-quote");
  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      state.courtQuote = null;
      renderCourtQuotePreview();
    });
  }
}

function formatCourtSpeech(text) {
  return escapeHtml(text || "").replace(/(@[\u4e00-\u9fa5]{2,4})/g, '<span class="court-mention-tag">$1</span>');
}

function appendTurnCard(turn) {
  const box = document.getElementById("court-transcript");
  const empty = box.querySelector(".sheet-empty");
  if (empty) empty.remove();
  const card = document.createElement("div");
  card.className = `debate-turn ${turn.role === "emperor" ? "emperor" : ""}`;
  const quoteHtml =
    turn.quoted_speaker && turn.quoted_excerpt
      ? `<div class="turn-quote-box">引用 ${escapeHtml(turn.quoted_speaker)}：「${escapeHtml(turn.quoted_excerpt)}」</div>`
      : "";
  const quoteBtn =
    turn.role !== "emperor"
      ? `<button class="btn-quote-turn">引用</button>`
      : "";
  card.innerHTML = `
    <div class="official-seal-avatar">${escapeHtml(turn.avatar_char)}</div>
    <div class="turn-content-wrap">
      <div class="turn-meta-line">
        <span class="turn-speaker">${escapeHtml(turn.speaker_name)}</span>
        <span class="turn-role-title">${escapeHtml(turn.speaker_title)}</span>
        ${quoteBtn}
      </div>
      ${quoteHtml}
      <div class="turn-speech">${formatCourtSpeech(turn.content || "")}</div>
    </div>
  `;
  card.dataset.rawContent = turn.content || "";
  const qBtn = card.querySelector(".btn-quote-turn");
  if (qBtn) {
    qBtn.addEventListener("click", () => {
      const raw = card.dataset.rawContent || card.querySelector(".turn-speech")?.textContent || "";
      const excerpt = raw.length > 48 ? `${raw.slice(0, 48)}…` : raw;
      state.courtQuote = { speaker: turn.speaker_name, excerpt };
      renderCourtQuotePreview();
      document.getElementById("court-interject-input")?.focus();
    });
  }
  box.appendChild(card);
  box.scrollTop = box.scrollHeight;
  return { speechEl: card.querySelector(".turn-speech"), cardEl: card };
}

function streamCourtRounds(rounds = 2) {
  if (state.courtEventSource) state.courtEventSource.close();
  const es = new EventSource(`/api/court/stream?rounds=${rounds}`);
  state.courtEventSource = es;
  let currentTurn = null;

  es.onmessage = (evt) => {
    const data = JSON.parse(evt.data);
    if (data.type === "turn_start") {
      renderCourtStagePortraits(data.speaker_id);
      currentTurn = appendTurnCard({
        speaker_name: data.speaker_name,
        speaker_title: data.speaker_title,
        avatar_char: data.avatar_char,
        role: "official",
        content: "",
      });
    } else if (data.type === "token" && currentTurn) {
      currentTurn.cardEl.dataset.rawContent = (currentTurn.cardEl.dataset.rawContent || "") + data.delta;
      currentTurn.speechEl.textContent += data.delta;
      const box = document.getElementById("court-transcript");
      box.scrollTop = box.scrollHeight;
    } else if (data.type === "turn_end" && currentTurn) {
      currentTurn.cardEl.dataset.rawContent = data.content || currentTurn.cardEl.dataset.rawContent;
      currentTurn.speechEl.innerHTML = formatCourtSpeech(data.content || currentTurn.cardEl.dataset.rawContent);
    } else if (data.type === "debate_idle" || data.type === "error") {
      renderCourtStagePortraits(null);
      es.close();
      state.courtEventSource = null;
    }
  };
  es.onerror = () => {
    renderCourtStagePortraits(null);
    es.close();
    state.courtEventSource = null;
  };
}

// ---- 菜单、设置、存读档 ----
function syncSettingsLabels() {
  const langBtn = document.getElementById("btn-setting-lang");
  const layBtn = document.getElementById("btn-setting-layout");
  const sndBtn = document.getElementById("btn-setting-sound");
  if (langBtn) langBtn.textContent = isClassical() ? "文言版" : "白话版";
  if (layBtn) layBtn.textContent = state.verticalMode ? "竖排折子" : "横排书卷";
  if (sndBtn) sndBtn.textContent = state.soundEnabled ? "开启" : "关闭";
}

async function openSavesModal() {
  document.getElementById("saves-modal").classList.remove("hidden");
  await refreshSavesList();
}

async function refreshSavesList() {
  const data = await api("/api/saves");
  const list = document.getElementById("saves-list");
  if (!data.saves || data.saves.length === 0) {
    list.innerHTML = `<div class="sheet-empty" style="color:var(--text-warm-muted);padding:24px;">档库尚无旧卷</div>`;
    return;
  }
  list.innerHTML = data.saves
    .map(
      (s) => `
      <div class="save-row">
        <div>
          <div style="font-weight:bold;color:var(--gold-leaf);">${escapeHtml(s.slot)}</div>
          <div style="font-size:0.78rem;color:var(--text-warm-muted);">${escapeHtml(s.date_label)}</div>
        </div>
        <button class="btn-imperial btn-gold-line load-save-btn" data-slot="${escapeHtml(s.slot)}">启封</button>
      </div>
    `
    )
    .join("");

  list.querySelectorAll(".load-save-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/load/${encodeURIComponent(btn.dataset.slot)}`, { method: "POST" });
      state.selectedId = null;
      state.compareId = null;
      document.getElementById("saves-modal").classList.add("hidden");
      document.getElementById("menu-modal").classList.add("hidden");
      document.getElementById("title-curtain").classList.add("hidden");
      await loadState();
      playPalaceSound("paper");
    });
  });
}

function showEndingModal(ending) {
  playPalaceSound("bell");
  document.getElementById("ending-title").textContent = ending.title;
  document.getElementById("ending-sub").textContent = ending.subtitle;
  document.getElementById("ending-verdict").textContent = ending.verdict;
  const s = ending.stats || {};
  document.getElementById("ending-stats").innerHTML = `
    <div class="ending-stat-item"><strong>${s.days ?? 1} 日</strong>历经天数</div>
    <div class="ending-stat-item"><strong>${s.memorials_count ?? 0} 封</strong>收到奏折</div>
    <div class="ending-stat-item"><strong>${s.audit_count ?? 0} 卷</strong>密查原案</div>
    <div class="ending-stat-item"><strong>${s.rescript_count ?? 0} 折</strong>御笔朱批</div>
    <div class="ending-stat-item"><strong>${s.confront_count ?? 0} 次</strong>抄发对质</div>
    <div class="ending-stat-item"><strong>${s.dismissed_count ?? 0} 员</strong>革职拿问</div>
  `;
  document.getElementById("ending-modal").classList.remove("hidden");
}

function connectGlobalEvents() {
  const es = new EventSource("/api/events");
  es.onmessage = (evt) => {
    try {
      const data = JSON.parse(evt.data);
      if (data.type === "new_memorial" && data.memorial) {
        const exists = state.world.memorials.some((m) => m.id === data.memorial.id);
        if (!exists) state.world.memorials.unshift(data.memorial);
        loadState();
        playPalaceSound("paper");
        showToast(`新折送达：${data.memorial.author_name}《${getMemorialText(data.memorial).title}》`);
      } else if (data.type === "pending_update") {
        if (state.world) {
          state.world.pending_tasks = data.pending_tasks;
          renderTopbar();
        }
      } else if (data.type === "ending" && data.ending) {
        showEndingModal(data.ending);
      } else if (data.type === "time_advanced") {
        showToast(`光阴推进 ${data.days} 日（${data.date_label}）${data.reason ? "：" + data.reason : ""}`);
        loadState();
      } else if (data.type === "official_arrived") {
        showToast(`${data.official_title}${data.official_name}已驰抵京师，可入殿召对。`);
        loadState();
      } else if (data.type === "state_update") {
        loadState();
      }
    } catch (_) {}
  };
}

// ---- 事件绑定 ----
document.getElementById("btn-continue-autosave").addEventListener("click", async () => {
  playPalaceSound("bell");
  await api("/api/load/_autosave", { method: "POST" });
  state.selectedId = null;
  document.getElementById("title-curtain").classList.add("hidden");
  await loadState();
});

document.getElementById("btn-new-game").addEventListener("click", async () => {
  playPalaceSound("bell");
  state.selectedId = null;
  state.compareId = null;
  state.forwardSelected.clear();
  await api("/api/reset", { method: "POST" });
  document.getElementById("title-curtain").classList.add("hidden");
  await loadState();
});

async function loadLLMSettingsIntoModal() {
  try {
    const cfg = await api("/api/settings/llm");
    const provEl = document.getElementById("llm-provider");
    const urlEl = document.getElementById("llm-base-url");
    const keyEl = document.getElementById("llm-api-key");
    const modelEl = document.getElementById("llm-model");
    const statusEl = document.getElementById("llm-test-status");
    if (provEl) provEl.value = cfg.provider || "openai";
    if (urlEl) urlEl.value = cfg.base_url || "";
    if (modelEl) modelEl.value = cfg.model || "";
    if (keyEl) {
      keyEl.value = "";
      keyEl.placeholder = cfg.has_api_key
        ? `已配置 ${cfg.api_key_masked} · 留空保持不变`
        : "输入 API Key...";
    }
    if (statusEl) {
      statusEl.className = "llm-status-line" + (cfg.has_api_key ? " ok" : "");
      statusEl.textContent = cfg.has_api_key
        ? `当前已就绪 · ${cfg.provider === "anthropic" ? "Anthropic" : "OpenAI"} 协议 · ${cfg.model}`
        : "未配置密钥时将自动使用本地演绎引擎";
    }
  } catch (_) {}
}

document.getElementById("btn-open-saves-from-title").addEventListener("click", openSavesModal);
document.getElementById("btn-open-settings-from-title").addEventListener("click", async () => {
  syncSettingsLabels();
  document.getElementById("settings-modal").classList.remove("hidden");
  await loadLLMSettingsIntoModal();
});
document.getElementById("btn-exit-notice").addEventListener("click", () => {
  if (window.electronAPI && window.electronAPI.quitApp) {
    window.electronAPI.quitApp();
  } else {
    showToast("如需退出，直接关闭此标签页即可。");
  }
});

document.getElementById("nav-desk").addEventListener("click", () => {
  document.getElementById("map-modal").classList.add("hidden");
  document.getElementById("court-modal").classList.add("hidden");
});
document.getElementById("nav-map").addEventListener("click", openMapModal);
document.getElementById("nav-court").addEventListener("click", openCourtModal);

document.querySelectorAll("#inbox-group-tabs .inbox-sort-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.inboxGroupBy = btn.dataset.group;
    document.querySelectorAll("#inbox-group-tabs .inbox-sort-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.group === state.inboxGroupBy);
    });
    renderInbox();
  });
});

document.getElementById("btn-toggle-all-groups").addEventListener("click", () => {
  const entries = getInboxGroups();
  const allCollapsed =
    entries.length > 0 &&
    entries.every(([g]) => state.collapsedGroups.has(`${state.inboxGroupBy}:${g}`));
  for (const [g] of entries) {
    const key = `${state.inboxGroupBy}:${g}`;
    state.toggledGroups.add(key);
    if (allCollapsed) state.collapsedGroups.delete(key);
    else state.collapsedGroups.add(key);
  }
  renderInbox();
});

async function advanceTurnFiveDays() {
  try {
    playPalaceSound("bell");
    await api("/api/advance", { method: "POST" });
    state.dismissedAdvanceDay = null;
    await loadState();
    showToast("光阴推进五日，各省驿报陆续抵京。");
  } catch (err) {
    showToast(err.message);
  }
}

document.getElementById("btn-skip-time").addEventListener("click", advanceTurnFiveDays);
document.getElementById("btn-prompt-advance").addEventListener("click", advanceTurnFiveDays);
document.getElementById("btn-prompt-stay").addEventListener("click", () => {
  if (state.world) state.dismissedAdvanceDay = state.world.day;
  document.getElementById("time-advance-bar")?.classList.add("hidden");
});

document.getElementById("btn-close-compare").addEventListener("click", () => {
  state.compareId = null;
  renderDesk();
  renderCompare();
});

document.getElementById("btn-close-map").addEventListener("click", () => document.getElementById("map-modal").classList.add("hidden"));
document.getElementById("btn-close-dossier").addEventListener("click", () => document.getElementById("dossier-modal").classList.add("hidden"));
document.getElementById("btn-open-empire-dossier").addEventListener("click", openEmpireDossier);
document.getElementById("btn-open-empire-name").addEventListener("click", openEmpireDossier);
document.getElementById("btn-edict-crackdown").addEventListener("click", async () => {
  const text = document.getElementById("public-edict-input").value.trim();
  playPalaceSound("seal");
  await api("/api/edict", { method: "POST", body: JSON.stringify({ edict_type: "crackdown", text }) });
  document.getElementById("public-edict-input").value = "";
  await loadState();
  renderMap();
  showToast("上谕已明发各省。");
});
document.getElementById("btn-edict-lenient").addEventListener("click", async () => {
  const text = document.getElementById("public-edict-input").value.trim();
  playPalaceSound("seal");
  await api("/api/edict", { method: "POST", body: JSON.stringify({ edict_type: "lenient", text }) });
  document.getElementById("public-edict-input").value = "";
  await loadState();
  renderMap();
  showToast("上谕已明发各省。");
});

document.getElementById("btn-close-court").addEventListener("click", async () => {
  if (state.courtEventSource) {
    state.courtEventSource.close();
    state.courtEventSource = null;
  }
  document.getElementById("court-modal").classList.add("hidden");
  try {
    const res = await api("/api/court/close", { method: "POST" });
    await loadState();
    if (res.archived) {
      showToast("已退朝，今日起居注已归档。");
    }
  } catch (_) {}
});
document.getElementById("btn-start-debate").addEventListener("click", async () => {
  const participants = Array.from(state.courtParticipants);
  const topic = document.getElementById("court-topic").value.trim();
  const evId = document.getElementById("court-evidence-select").value;
  try {
    playPalaceSound("bell");
    state.courtQuote = null;
    renderCourtQuotePreview();
    await api("/api/court/start", {
      method: "POST",
      body: JSON.stringify({ participants, topic, disclosed_memorial_ids: evId ? [evId] : [] }),
    });
    await loadState();
    document.getElementById("court-transcript").innerHTML = "";
    streamCourtRounds(Math.max(1, participants.length));
  } catch (err) {
    showToast(err.message);
  }
});

async function submitCourtInterjection() {
  const input = document.getElementById("court-interject-input");
  const text = input.value.trim();
  if (!text) return;
  const quote = state.courtQuote;
  input.value = "";
  state.courtQuote = null;
  renderCourtQuotePreview();
  try {
    playPalaceSound("seal");
    await api("/api/court/interject", {
      method: "POST",
      body: JSON.stringify({
        content: text,
        quoted_speaker: quote?.speaker || null,
        quoted_excerpt: quote?.excerpt || null,
      }),
    });
    appendTurnCard({
      speaker_name: "乾隆皇帝",
      speaker_title: "御前天语",
      avatar_char: "朕",
      role: "emperor",
      content: text,
      quoted_speaker: quote?.speaker || null,
      quoted_excerpt: quote?.excerpt || null,
    });
    streamCourtRounds(Math.max(1, state.courtParticipants.size));
  } catch (err) {
    showToast(err.message);
  }
}

document.getElementById("btn-court-interject").addEventListener("click", submitCourtInterjection);
document.getElementById("court-interject-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    submitCourtInterjection();
  }
});

// 菜单与设置
document.getElementById("btn-open-menu").addEventListener("click", () => document.getElementById("menu-modal").classList.remove("hidden"));
document.getElementById("btn-close-menu").addEventListener("click", () => document.getElementById("menu-modal").classList.add("hidden"));
document.getElementById("btn-menu-save").addEventListener("click", () => {
  document.getElementById("menu-modal").classList.add("hidden");
  openSavesModal();
});
document.getElementById("btn-menu-load").addEventListener("click", () => {
  document.getElementById("menu-modal").classList.add("hidden");
  openSavesModal();
});
document.getElementById("btn-menu-settings").addEventListener("click", async () => {
  document.getElementById("menu-modal").classList.add("hidden");
  syncSettingsLabels();
  document.getElementById("settings-modal").classList.remove("hidden");
  await loadLLMSettingsIntoModal();
});
document.getElementById("btn-menu-conclude").addEventListener("click", async () => {
  document.getElementById("menu-modal").classList.add("hidden");
  if (state.world?.campaign_concluded && state.world?.ending) {
    showEndingModal(state.world.ending);
    return;
  }
  const res = await api("/api/conclude", { method: "POST" });
  if (res.ending) {
    await loadState();
    showEndingModal(res.ending);
  }
});
document.getElementById("btn-menu-title").addEventListener("click", () => {
  document.getElementById("menu-modal").classList.add("hidden");
  document.getElementById("title-curtain").classList.remove("hidden");
});

document.getElementById("btn-close-settings").addEventListener("click", () => document.getElementById("settings-modal").classList.add("hidden"));
document.getElementById("btn-setting-lang").addEventListener("click", async () => {
  const nextStyle = isClassical() ? "vernacular" : "classical";
  await api("/api/language", { method: "POST", body: JSON.stringify({ style: nextStyle }) });
  await loadState();
});
document.getElementById("btn-setting-layout").addEventListener("click", () => {
  state.verticalMode = !state.verticalMode;
  playPalaceSound("paper");
  renderAll();
});
document.getElementById("btn-setting-sound").addEventListener("click", () => {
  state.soundEnabled = !state.soundEnabled;
  syncSettingsLabels();
});

document.getElementById("llm-provider").addEventListener("change", () => {
  const prov = document.getElementById("llm-provider").value;
  const urlEl = document.getElementById("llm-base-url");
  const modelEl = document.getElementById("llm-model");
  if (prov === "anthropic") {
    urlEl.placeholder = "https://api.anthropic.com/v1";
    modelEl.placeholder = "claude-3-5-sonnet-latest";
  } else {
    urlEl.placeholder = "https://api.openai.com/v1";
    modelEl.placeholder = "deepseek-chat";
  }
});

document.getElementById("btn-save-llm").addEventListener("click", async () => {
  const provider = document.getElementById("llm-provider").value;
  const base_url = document.getElementById("llm-base-url").value.trim();
  const api_key = document.getElementById("llm-api-key").value.trim();
  const model = document.getElementById("llm-model").value.trim();
  const statusEl = document.getElementById("llm-test-status");
  try {
    const res = await api("/api/settings/llm", {
      method: "POST",
      body: JSON.stringify({ provider, base_url, api_key: api_key || null, model }),
    });
    playPalaceSound("seal");
    await loadLLMSettingsIntoModal();
    showToast(`接口配置已保存 · ${res.provider === "anthropic" ? "Anthropic" : "OpenAI"}`);
  } catch (err) {
    if (statusEl) {
      statusEl.className = "llm-status-line err";
      statusEl.textContent = err.message;
    }
  }
});

document.getElementById("btn-test-llm").addEventListener("click", async () => {
  const provider = document.getElementById("llm-provider").value;
  const base_url = document.getElementById("llm-base-url").value.trim();
  const api_key = document.getElementById("llm-api-key").value.trim();
  const model = document.getElementById("llm-model").value.trim();
  const statusEl = document.getElementById("llm-test-status");
  if (statusEl) {
    statusEl.className = "llm-status-line";
    statusEl.textContent = "正在验证接口连通性...";
  }
  try {
    const res = await api("/api/settings/llm/test", {
      method: "POST",
      body: JSON.stringify({ provider, base_url, api_key: api_key || null, model }),
    });
    if (res.ok) {
      if (statusEl) {
        statusEl.className = "llm-status-line ok";
        statusEl.textContent = `连通正常 · 耗时 ${res.elapsed_ms} 毫秒`;
      }
      playPalaceSound("bell");
    } else if (statusEl) {
      statusEl.className = "llm-status-line err";
      statusEl.textContent = `连通失败：${res.error || "未知错误"}`;
    }
  } catch (err) {
    if (statusEl) {
      statusEl.className = "llm-status-line err";
      statusEl.textContent = `连通失败：${err.message}`;
    }
  }
});

document.getElementById("btn-close-saves").addEventListener("click", () => document.getElementById("saves-modal").classList.add("hidden"));
document.getElementById("btn-do-save").addEventListener("click", async () => {
  const slot = document.getElementById("save-slot-name").value.trim();
  const res = await api("/api/save", { method: "POST", body: JSON.stringify({ slot }) });
  document.getElementById("save-slot-name").value = "";
  await refreshSavesList();
  showToast(`已存卷至「${res.slot}」。`);
});

async function openTianyiReveal() {
  try {
    const data = await api("/api/tianyi/reveal");
    document.querySelector(".dossier-hall")?.classList.add("tianyi-reveal-hall");
    document.getElementById("dossier-title").textContent = "《天意簿》全卷 · 历史真相还原";

    const metrics = data.summary_metrics || {};
    const comparisons = data.deception_comparisons || [];
    const ledgerAll = data.ledger || [];
    const provinces = data.provinces || [];
    const officials = data.officials || [];

    let activeTab = "deception";
    let ledgerFilter = "all";
    let ledgerAsc = true;

    const kpiHtml = `
      <div class="tianyi-kpi-grid">
        <div class="tianyi-kpi-card"><div class="tianyi-kpi-val">${metrics.days ?? data.day} 日</div><div class="tianyi-kpi-label">历时天数</div></div>
        <div class="tianyi-kpi-card"><div class="tianyi-kpi-val">${metrics.audited_count ?? 0} / ${metrics.auditable_memorials ?? comparisons.length}</div><div class="tianyi-kpi-label">识破夹带原案</div></div>
        <div class="tianyi-kpi-card"><div class="tianyi-kpi-val">${metrics.hidden_events ?? 0}</div><div class="tianyi-kpi-label">局中隐秘暗箱</div></div>
        <div class="tianyi-kpi-card"><div class="tianyi-kpi-val">${metrics.secret_actions_count ?? 0}</div><div class="tianyi-kpi-label">臣僚私下动作</div></div>
        <div class="tianyi-kpi-card"><div class="tianyi-kpi-val">${data.treasury_silver_wan ?? 0} 万两</div><div class="tianyi-kpi-label">户部结存库银</div></div>
      </div>
    `;

    const renderDeceptionTab = () => {
      if (!comparisons.length) {
        return `<div class="dossier-event-item">本局尚无留存原案的奏折对照记录。</div>`;
      }
      return comparisons
        .map(
          (c) => `
          <div class="tianyi-compare-card">
            <div class="tianyi-compare-head">
              <div><strong>${escapeHtml(c.official_name)}</strong>（${escapeHtml(c.official_title)}） · ${escapeHtml(c.date_label)} · ${escapeHtml(c.channel)} · ${escapeHtml(c.title)}</div>
              <span class="tianyi-badge ${c.audited ? "tianyi-badge-caught" : "tianyi-badge-missed"}">${c.audited ? "已密查识破" : "蒙在鼓里"}</span>
            </div>
            <div class="tianyi-compare-cols">
              <div class="tianyi-compare-pane">
                <div class="tianyi-compare-pane-label">御案呈文（奏折面子）</div>
                <div>${escapeHtml(c.content_excerpt)}</div>
              </div>
              <div class="tianyi-compare-pane truth">
                <div class="tianyi-compare-pane-label">地方原案与暗底（《天意》实情）</div>
                <div>${escapeHtml(c.raw_evidence)}</div>
              </div>
            </div>
            ${c.rescript ? `<div class="dossier-event-meta">御笔朱批：${escapeHtml(c.rescript)}</div>` : ""}
          </div>`
        )
        .join("");
    };

    const renderLedgerTab = () => {
      let filtered = ledgerAll.filter((e) => {
        if (ledgerFilter === "hidden") return !e.is_public;
        if (ledgerFilter === "orders") return e.kind === "imperial_order" || e.kind === "world_evolution";
        return true;
      });
      if (ledgerAsc) filtered = [...filtered].reverse();

      const itemsHtml = filtered.length
        ? filtered
            .map(
              (e) => `
              <div class="dossier-event-item">
                <div class="dossier-event-meta">${escapeHtml(e.date_label)} · ${escapeHtml(e.location)} · ${escapeHtml(e.actor)} · ${e.is_public ? "朝野公开" : `隐秘未报 · 仅 ${escapeHtml((e.visible_to_names || []).join("、"))} 知悉`}${e.feasibility && e.feasibility !== "可行落地" ? ` · [${escapeHtml(e.feasibility)}]` : ""}</div>
                <div>${escapeHtml(e.summary)}</div>
              </div>`
            )
            .join("")
        : `<div class="dossier-event-item">当前筛选条件下暂无记录。</div>`;

      return `
        <div class="tianyi-filter-bar">
          <div class="tianyi-filter-group">
            <button type="button" class="tianyi-filter-btn ${ledgerFilter === "all" ? "active" : ""}" data-lfilter="all">全部 (${ledgerAll.length})</button>
            <button type="button" class="tianyi-filter-btn ${ledgerFilter === "hidden" ? "active" : ""}" data-lfilter="hidden">仅看隐秘暗箱</button>
            <button type="button" class="tianyi-filter-btn ${ledgerFilter === "orders" ? "active" : ""}" data-lfilter="orders">政令与演进</button>
          </div>
          <button type="button" class="tianyi-filter-btn" id="btn-tianyi-sort">${ledgerAsc ? "按时间正序 ↑" : "按时间倒序 ↓"}</button>
        </div>
        <div class="dossier-event-list">${itemsHtml}</div>
      `;
    };

    const renderProvincesTab = () =>
      provinces
        .map(
          (p) => `
          <div class="dossier-event-item">
            <div class="dossier-event-meta">${escapeHtml(p.name)} · 御案所见：${escapeHtml(p.perceived_status || "未明")} · 天时：${escapeHtml(p.weather)} · 驿路：${escapeHtml(p.road_status)} · 库银 ${p.silver_taels} 两 · 仓粮 ${p.grain_shi} 石</div>
            ${p.perceived_summary ? `<div style="margin-bottom:4px;color:var(--text-light-muted);">【御案印象】${escapeHtml(p.perceived_summary)}</div>` : ""}
            <div>【天意实情】${escapeHtml(p.ground_truth)}</div>
            ${(p.active_rumors || []).length ? `<div class="dossier-event-meta" style="margin-top:4px;color:var(--vermilion-light);">民间谣言：${escapeHtml(p.active_rumors.join("、"))}</div>` : ""}
          </div>`
        )
        .join("");

    const renderOfficialsTab = () =>
      officials
        .map((o) => {
          const secrets = (o.private_secrets || []).map((s) => `<li>${escapeHtml(s)}</li>`).join("");
          const memories = (o.memory || []).map((m) => `<li>${escapeHtml(m)}</li>`).join("");
          const rels = (o.relationships || [])
            .map((r) => `<li><strong>${escapeHtml(r.name)}</strong>：${escapeHtml(r.note)}</li>`)
            .join("");
          return `
            <div class="dossier-event-item">
              <div class="dossier-event-meta">${escapeHtml(o.name)} · ${escapeHtml(o.title)} · 状态：${escapeHtml(o.career_status || "在任")}</div>
              <div style="margin-bottom:6px;">${escapeHtml(o.historical_bio)}</div>
              ${secrets ? `<ul style="margin:4px 0 6px 18px;color:var(--vermilion-light);">${secrets}</ul>` : ""}
              ${memories ? `<div class="dossier-event-meta" style="margin-top:6px;">本局私下记事：</div><ul style="margin:2px 0 6px 18px;">${memories}</ul>` : ""}
              ${rels ? `<ul style="margin:4px 0 0 18px;color:var(--text-muted);">${rels}</ul>` : ""}
            </div>`;
        })
        .join("");

    const renderBody = () => {
      let tabContent = "";
      if (activeTab === "deception") tabContent = renderDeceptionTab();
      else if (activeTab === "ledger") tabContent = renderLedgerTab();
      else if (activeTab === "provinces") tabContent = `<div class="dossier-event-list">${renderProvincesTab()}</div>`;
      else tabContent = `<div class="dossier-event-list">${renderOfficialsTab()}</div>`;

      document.getElementById("dossier-body").innerHTML = `
        <div class="dossier-hero">
          <div class="title-seal-large" style="width:58px;height:58px;margin:0;font-size:1.25rem;flex-shrink:0;">天<br />意</div>
          <div>
            <div class="dossier-hero-name">乾隆三十三年 · 天意簿复盘</div>
            <div class="dossier-hero-meta">${escapeHtml(data.date_label)} · 第 ${data.day} 日 · 户部库银 ${data.treasury_silver_wan} 万两</div>
          </div>
        </div>
        ${kpiHtml}
        <div class="tianyi-tabs">
          <button type="button" class="tianyi-tab-btn ${activeTab === "deception" ? "active" : ""}" data-ttab="deception">欺瞒对照 (${comparisons.length})</button>
          <button type="button" class="tianyi-tab-btn ${activeTab === "ledger" ? "active" : ""}" data-ttab="ledger">天意全录 (${ledgerAll.length})</button>
          <button type="button" class="tianyi-tab-btn ${activeTab === "provinces" ? "active" : ""}" data-ttab="provinces">各省实情 (${provinces.length})</button>
          <button type="button" class="tianyi-tab-btn ${activeTab === "officials" ? "active" : ""}" data-ttab="officials">群臣心机 (${officials.length})</button>
        </div>
        ${tabContent}
      `;

      document.querySelectorAll("#dossier-body .tianyi-tab-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          activeTab = btn.dataset.ttab;
          renderBody();
        });
      });
      document.querySelectorAll("#dossier-body .tianyi-filter-btn[data-lfilter]").forEach((btn) => {
        btn.addEventListener("click", () => {
          ledgerFilter = btn.dataset.lfilter;
          renderBody();
        });
      });
      const sortBtn = document.getElementById("btn-tianyi-sort");
      if (sortBtn) {
        sortBtn.addEventListener("click", () => {
          ledgerAsc = !ledgerAsc;
          renderBody();
        });
      }
    };

    renderBody();
    document.getElementById("dossier-modal").classList.remove("hidden");
  } catch (err) {
    showToast(err.message);
  }
}

document.getElementById("btn-ending-tianyi").addEventListener("click", openTianyiReveal);
document.getElementById("btn-ending-close").addEventListener("click", () => document.getElementById("ending-modal").classList.add("hidden"));
document.getElementById("btn-ending-restart").addEventListener("click", async () => {
  state.selectedId = null;
  state.compareId = null;
  state.forwardSelected.clear();
  await api("/api/reset", { method: "POST" });
  document.getElementById("ending-modal").classList.add("hidden");
  await loadState();
});

loadState();
connectGlobalEvents();
