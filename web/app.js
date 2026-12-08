const MARINGA_NEIGHBORHOODS = [
  "Zona 01", "Zona 02", "Zona 03", "Zona 04", "Zona 05", "Zona 07", "Zona 08",
  "Novo Centro", "Eurogarden", "Jardim Aclimação", "Jardim Alvorada",
  "Vila Bosque", "Jardim Universitário", "Jardim América", "Parque das Grevíleas"
];

let appConfig = null;
let sourcesCache = [];
let statsCache = null;
let currentView = "matches";

const $ = (id) => document.getElementById(id);

function showToast(msg, isError = false) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.toggle("error", isError);
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 4500);
}

async function api(url, opts = {}) {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `Erro HTTP ${resp.status}`);
  }
  return data;
}

function formatBRL(val, fallback) {
  if (val && val > 0) {
    return val.toLocaleString("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });
  }
  return fallback || "Sob consulta";
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function splitCsv(text) {
  return (text || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

function numOrNull(val) {
  if (val === "" || val === null || val === undefined) return null;
  const n = Number(val);
  return Number.isFinite(n) && n >= 0 ? n : null;
}

// ---------- Tabs ----------
document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

// ---------- View Pills & Filters ----------
document.querySelectorAll(".pill").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".pill").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    currentView = btn.dataset.view;
    loadListings();
  });
});

$("filterSourceSelect").addEventListener("change", loadListings);
$("searchInput").addEventListener("input", () => {
  clearTimeout(window._searchTimer);
  window._searchTimer = setTimeout(loadListings, 250);
});

// ---------- Quick Maringá Neighborhood Chips ----------
function initQuickChips() {
  const wrap = $("maringaQuickChips");
  MARINGA_NEIGHBORHOODS.forEach((b) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "quick-chip";
    chip.textContent = `+ ${b}`;
    chip.addEventListener("click", () => {
      const input = $("neighborhoodsInclude");
      const list = splitCsv(input.value);
      if (!list.some((x) => x.toLowerCase() === b.toLowerCase())) {
        list.push(b);
        input.value = list.join(", ");
      }
    });
    wrap.appendChild(chip);
  });
}

// ---------- Load Status ----------
async function loadStatus() {
  const data = await api("/api/status");
  statsCache = data.stats;
  $("kpiTotal").textContent = data.stats.total;
  $("kpiMatches").textContent = data.stats.matches;
  $("kpiPending").textContent = data.stats.pending;
  $("kpiSent").textContent = data.stats.sent;

  const badge = $("statusBadge");
  const statusText = $("statusText");
  if (data.is_running) {
    badge.classList.add("running");
    statusText.textContent = "Varrendo sites...";
  } else {
    badge.classList.remove("running");
    statusText.textContent = "Pronto";
  }

  $("nextRunInfo").textContent = data.next_run_at
    ? `⏰ Próxima varredura automática: ${new Date(data.next_run_at).toLocaleString("pt-BR")}`
    : "⏸ Agendamento automático desativado.";

  renderLogs(data.logs || []);
  renderSources();
}

function renderLogs(logs) {
  const container = $("logsList");
  if (!logs.length) {
    container.innerHTML = `<p class="muted">Nenhuma varredura executada ainda.</p>`;
    return;
  }
  container.innerHTML = logs
    .map((l) => {
      const dt = new Date(l.started_at).toLocaleString("pt-BR");
      const mode = l.dry_run ? "Teste" : "Automático/Manual";
      const errs = (l.errors || []).length
        ? `<div class="muted" style="color:#fca5a5;margin-top:4px;">Avisos: ${escapeHtml(l.errors.join(" | "))}</div>`
        : "";
      return `
        <div class="log-item">
          <div class="log-top">
            <span>${dt} (${mode})</span>
            <span>${escapeHtml(l.status.toUpperCase())}</span>
          </div>
          <div class="muted">
            Coletados: <strong>${l.total_scraped}</strong> • Novos: <strong>${l.new_listings}</strong> •
            Interessantes: <strong>${l.matched_listings}</strong> • Enviados: <strong>${l.sent_count}</strong>
          </div>
          ${errs}
        </div>`;
    })
    .join("");
}

// ---------- Load & Populate Config ----------
async function loadConfig() {
  appConfig = await api("/api/config");
  const f = appConfig.filters;
  const t = appConfig.telegram;
  const s = appConfig.scheduler;

  document.querySelectorAll('input[name="deal_types"]').forEach((el) => {
    el.checked = f.deal_types.includes(el.value);
  });
  document.querySelectorAll('input[name="property_types"]').forEach((el) => {
    el.checked = f.property_types.includes(el.value);
  });

  $("minPrice").value = f.min_price ?? "";
  $("maxPrice").value = f.max_price ?? "";
  $("minBedrooms").value = f.min_bedrooms ?? "";
  $("minSuites").value = f.min_suites ?? "";
  $("minParking").value = f.min_parking ?? "";
  $("minArea").value = f.min_area_m2 ?? "";
  $("maxArea").value = f.max_area_m2 ?? "";
  $("ignorePriceOnRequest").checked = !!f.ignore_price_on_request;
  $("onlyMaringa").checked = !!f.only_maringa;
  $("neighborhoodsInclude").value = (f.neighborhoods_include || []).join(", ");
  $("neighborhoodsExclude").value = (f.neighborhoods_exclude || []).join(", ");
  $("keywordsInclude").value = (f.keywords_include || []).join(", ");
  $("keywordsExclude").value = (f.keywords_exclude || []).join(", ");

  $("botToken").value = t.bot_token || "";
  $("chatId").value = t.chat_id || "";
  $("telegramEnabled").checked = !!t.enabled;
  $("sendPhotos").checked = !!t.send_photos;
  $("maxPerCycle").value = t.max_per_cycle ?? 10;

  $("schedEnabled").checked = !!s.enabled;
  $("silentFirstRun").checked = !!s.silent_first_run;
  $("intervalMinutes").value = s.interval_minutes ?? 30;
  $("pagesPerSource").value = s.pages_per_source ?? 2;
}

function collectConfigFromForms() {
  const deal_types = Array.from(document.querySelectorAll('input[name="deal_types"]:checked')).map((el) => el.value);
  const property_types = Array.from(document.querySelectorAll('input[name="property_types"]:checked')).map((el) => el.value);

  return {
    filters: {
      deal_types: deal_types.length ? deal_types : ["venda"],
      property_types,
      min_price: numOrNull($("minPrice").value),
      max_price: numOrNull($("maxPrice").value),
      ignore_price_on_request: $("ignorePriceOnRequest").checked,
      min_bedrooms: numOrNull($("minBedrooms").value),
      min_suites: numOrNull($("minSuites").value),
      min_parking: numOrNull($("minParking").value),
      min_area_m2: numOrNull($("minArea").value),
      max_area_m2: numOrNull($("maxArea").value),
      neighborhoods_include: splitCsv($("neighborhoodsInclude").value),
      neighborhoods_exclude: splitCsv($("neighborhoodsExclude").value),
      keywords_include: splitCsv($("keywordsInclude").value),
      keywords_exclude: splitCsv($("keywordsExclude").value),
      only_maringa: $("onlyMaringa").checked,
    },
    telegram: {
      bot_token: $("botToken").value.trim(),
      chat_id: $("chatId").value.trim(),
      enabled: $("telegramEnabled").checked,
      send_photos: $("sendPhotos").checked,
      max_per_cycle: Number($("maxPerCycle").value) || 10,
    },
    scheduler: {
      enabled: $("schedEnabled").checked,
      silent_first_run: $("silentFirstRun").checked,
      interval_minutes: Math.max(5, Number($("intervalMinutes").value) || 30),
      pages_per_source: Math.max(1, Math.min(5, Number($("pagesPerSource").value) || 2)),
    },
  };
}

async function saveConfig(e) {
  e.preventDefault();
  try {
    const payload = collectConfigFromForms();
    const res = await api("/api/config", { method: "PUT", body: JSON.stringify(payload) });
    appConfig = res.config;
    showToast(`Configurações salvas! ${res.reevaluated_matches} de ${res.reevaluated_total} imóveis atendem aos filtros.`);
    await Promise.all([loadStatus(), loadListings()]);
  } catch (err) {
    showToast(err.message, true);
  }
}

$("filtersForm").addEventListener("submit", saveConfig);
$("telegramForm").addEventListener("submit", saveConfig);

// ---------- Sources ----------
async function loadSources() {
  sourcesCache = await api("/api/sources");
  const select = $("filterSourceSelect");
  const current = select.value;
  select.innerHTML = `<option value="">Todas as imobiliárias</option>` +
    sourcesCache.map((s) => `<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)}</option>`).join("");
  select.value = current;
  renderSources();
}

function renderSources() {
  const wrap = $("sourcesList");
  if (!sourcesCache.length) return;
  const countsMap = {};
  (statsCache?.by_source || []).forEach((row) => {
    countsMap[row.source_id] = row;
  });

  wrap.innerHTML = sourcesCache
    .map((s) => {
      const c = countsMap[s.id] || { total: 0, matches: 0, sent: 0 };
      const delBtn = s.is_custom
        ? `<button class="btn btn-danger btn-sm" onclick="removeSource('${escapeHtml(s.id)}')">Remover</button>`
        : "";
      return `
        <div class="source-row">
          <div class="source-meta">
            <span class="source-title">${escapeHtml(s.name)}</span>
            <a class="source-url" href="${escapeHtml(s.base_url)}" target="_blank" rel="noopener">${escapeHtml(s.base_url)}</a>
            <span class="muted">${escapeHtml(s.notes)}</span>
          </div>
          <div class="source-controls">
            <span class="source-counts">${c.total} coletados • ${c.matches} matches</span>
            <label class="toggle-line">
              <input type="checkbox" ${s.enabled ? "checked" : ""} onchange="toggleSource('${escapeHtml(s.id)}', this.checked)" />
              <span>${s.enabled ? "Ativo" : "Pausado"}</span>
            </label>
            ${delBtn}
          </div>
        </div>`;
    })
    .join("");
}

window.toggleSource = async (id, enabled) => {
  try {
    await api(`/api/sources/${encodeURIComponent(id)}?enabled=${enabled}`, { method: "PATCH" });
    showToast(enabled ? "Imobiliária ativada." : "Imobiliária pausada.");
    await loadSources();
  } catch (err) {
    showToast(err.message, true);
  }
};

window.removeSource = async (id) => {
  if (!confirm("Remover esta imobiliária personalizada?")) return;
  try {
    await api(`/api/sources/${encodeURIComponent(id)}`, { method: "DELETE" });
    showToast("Fonte removida.");
    await loadSources();
  } catch (err) {
    showToast(err.message, true);
  }
};

$("addSourceForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/sources", {
      method: "POST",
      body: JSON.stringify({
        name: $("customName").value.trim(),
        scraper_type: $("customType").value,
        base_url: $("customUrl").value.trim(),
      }),
    });
    $("customName").value = "";
    $("customUrl").value = "";
    showToast("Imobiliária adicionada com sucesso!");
    await loadSources();
  } catch (err) {
    showToast(err.message, true);
  }
});

// ---------- Listings ----------
async function loadListings() {
  const params = new URLSearchParams({ view: currentView, limit: "120" });
  const src = $("filterSourceSelect").value;
  const q = $("searchInput").value.trim();
  if (src) params.set("source_id", src);
  if (q) params.set("search", q);

  const items = await api(`/api/listings?${params.toString()}`);
  const grid = $("listingsGrid");
  const empty = $("emptyListings");

  if (!items.length) {
    grid.innerHTML = "";
    empty.classList.remove("hidden");
    return;
  }

  empty.classList.add("hidden");
  grid.innerHTML = items
    .map((it) => {
      const specs = [];
      if (it.bedrooms) specs.push(`🛏 ${it.bedrooms} qto${it.bedrooms > 1 ? "s" : ""}`);
      if (it.suites) specs.push(`🚿 ${it.suites} suíte${it.suites > 1 ? "s" : ""}`);
      if (it.parking) specs.push(`🚗 ${it.parking} vaga${it.parking > 1 ? "s" : ""}`);
      if (it.area_m2) specs.push(`📏 ${Math.round(it.area_m2)} m²`);

      const imgHtml = it.image_url
        ? `<img src="${escapeHtml(it.image_url)}" loading="lazy" alt="${escapeHtml(it.title)}" onerror="this.remove()" />`
        : `<div class="listing-img-placeholder">🏠</div>`;

      const sentBadge = it.sent_to_telegram ? `<span class="badge-sent">✓ Enviado</span>` : "";
      const loc = [it.neighborhood, `${it.city || "Maringá"}/PR`].filter(Boolean).join(" • ");

      return `
        <article class="listing-card">
          <div class="listing-img-wrap">
            ${imgHtml}
            <span class="badge-overlay">${escapeHtml(it.source_name)}</span>
            ${sentBadge}
          </div>
          <div class="listing-body">
            <div class="listing-price">${escapeHtml(formatBRL(it.price, it.price_text))}</div>
            <div class="listing-title">${escapeHtml(it.title)}</div>
            <div class="listing-loc">📍 ${escapeHtml(loc)}</div>
            ${specs.length ? `<div class="listing-specs">${specs.map((s) => `<span>${s}</span>`).join("")}</div>` : ""}
            <span class="match-tag ${it.is_match ? "yes" : "no"}">${escapeHtml(it.match_reason || (it.is_match ? "Interessante" : "Filtrado"))}</span>
            <div class="listing-footer">
              <a class="btn btn-secondary btn-sm" href="${escapeHtml(it.url)}" target="_blank" rel="noopener">🔗 Ver anúncio</a>
              <button class="btn btn-primary btn-sm" onclick="sendOne('${escapeHtml(it.uid)}', this)">✈️ Enviar no Telegram</button>
            </div>
          </div>
        </article>`;
    })
    .join("");
}

window.sendOne = async (uid, btn) => {
  btn.disabled = true;
  const orig = btn.textContent;
  btn.textContent = "Enviando...";
  try {
    await api(`/api/listings/${encodeURIComponent(uid)}/send`, { method: "POST" });
    showToast("Anúncio enviado ao grupo do Telegram!");
    await Promise.all([loadStatus(), loadListings()]);
  } catch (err) {
    showToast(err.message, true);
    btn.disabled = false;
    btn.textContent = orig;
  }
};

// ---------- Scan & Actions ----------
async function triggerScan(dryRun) {
  const b1 = $("btnDryRun");
  const b2 = $("btnRunNow");
  b1.disabled = true;
  b2.disabled = true;
  $("statusBadge").classList.add("running");
  $("statusText").textContent = dryRun ? "Testando busca..." : "Buscando e enviando...";

  try {
    const log = await api(`/api/scan?dry_run=${dryRun}`, { method: "POST" });
    showToast(
      `Varredura concluída! ${log.total_scraped} imóveis coletados, ${log.matched_listings} interessantes` +
        (dryRun ? " (modo teste)." : `, ${log.sent_count} enviados no Telegram.`)
    );
    await Promise.all([loadStatus(), loadListings()]);
  } catch (err) {
    showToast(err.message, true);
    await loadStatus();
  } finally {
    b1.disabled = false;
    b2.disabled = false;
  }
}

$("btnDryRun").addEventListener("click", () => triggerScan(true));
$("btnRunNow").addEventListener("click", () => triggerScan(false));

$("btnMarkAllSeen").addEventListener("click", async () => {
  if (!confirm("Marcar todos os imóveis já coletados como vistos/enviados? Assim apenas anúncios realmente novos serão enviados nos próximos ciclos.")) return;
  try {
    const res = await api("/api/listings/mark-all-seen", { method: "POST" });
    showToast(`${res.updated} anúncios marcados como vistos.`);
    await Promise.all([loadStatus(), loadListings()]);
  } catch (err) {
    showToast(err.message, true);
  }
});

// ---------- Telegram Helpers ----------
$("btnTestTelegram").addEventListener("click", async () => {
  try {
    // Save current token/chat_id before testing
    await api("/api/config", { method: "PUT", body: JSON.stringify(collectConfigFromForms()) });
    const res = await api("/api/telegram/test", { method: "POST" });
    showToast(res.message);
  } catch (err) {
    showToast(err.message, true);
  }
});

$("btnDetectChat").addEventListener("click", async () => {
  const token = $("botToken").value.trim();
  if (!token) {
    showToast("Cole primeiro o Bot Token acima.", true);
    return;
  }
  try {
    const res = await api(`/api/telegram/detect-chats?bot_token=${encodeURIComponent(token)}`, { method: "POST" });
    const box = $("detectedChats");
    if (!res.chats.length) {
      box.classList.add("hidden");
      showToast(res.message, true);
      return;
    }
    box.classList.remove("hidden");
    box.innerHTML = res.chats
      .map(
        (c) => `
        <div class="chat-option" onclick="selectChat('${escapeHtml(c.id)}')">
          <span><strong>${escapeHtml(c.title)}</strong> (${escapeHtml(c.type)})</span>
          <code>${escapeHtml(c.id)}</code>
        </div>`
      )
      .join("");
    showToast(res.message);
  } catch (err) {
    showToast(err.message, true);
  }
});

window.selectChat = (id) => {
  $("chatId").value = id;
  $("detectedChats").classList.add("hidden");
  showToast(`Chat ID ${id} preenchido! Clique em Salvar e depois em Testar.`);
};

// ---------- Boot ----------
(async function init() {
  initQuickChips();
  await Promise.all([loadConfig(), loadSources(), loadStatus()]);
  await loadListings();
  setInterval(loadStatus, 15000);
})();
