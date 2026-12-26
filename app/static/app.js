const STORAGE = {
  profile: "aijob.profile.v1",
  shortlist: "aijob.shortlist.v1",
  ui: "aijob.ui.v1",
};

const state = {
  tab: "visible",
  selectedId: null,
  items: [],
  rejected: [],
  stats: null,
  matchMeta: null,
  loading: false,
  error: null,
  shortlist: loadJson(STORAGE.shortlist, {}),
  user: null,
  notifications: [],
};

const els = {
  logoutBtn: document.getElementById("logoutBtn"),
  userLabel: document.getElementById("userLabel"),
  loginGate: document.getElementById("loginGate"),
  loginForm: document.getElementById("loginForm"),
  loginEmail: document.getElementById("loginEmail"),
  loginPassword: document.getElementById("loginPassword"),
  loginError: document.getElementById("loginError"),
  monitorInput: document.getElementById("monitorInput"),
  alertNvInput: document.getElementById("alertNvInput"),
  importLocalBtn: document.getElementById("importLocalBtn"),
  tabInbox: document.getElementById("tabInbox"),
  ingestBtn: document.getElementById("ingestBtn"),
  adminToken: document.getElementById("adminToken"),
  applyProfile: document.getElementById("applyProfile"),
  applyFilters: document.getElementById("applyFilters"),
  resetPrefs: document.getElementById("resetPrefs"),
  searchInput: document.getElementById("searchInput"),
  sourceFilter: document.getElementById("sourceFilter"),
  modeFilter: document.getElementById("modeFilter"),
  sortFilter: document.getElementById("sortFilter"),
  jobList: document.getElementById("jobList"),
  jobDetail: document.getElementById("jobDetail"),
  resultCount: document.getElementById("resultCount"),
  metrics: document.getElementById("metrics"),
  healthLine: document.getElementById("healthLine"),
  statusBanner: document.getElementById("statusBanner"),
  toast: document.getElementById("toast"),
  tabVisible: document.getElementById("tabVisible"),
  tabRejected: document.getElementById("tabRejected"),
  tabShortlist: document.getElementById("tabShortlist"),
};

function loadJson(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch (_err) {
    return fallback;
  }
}

function saveJson(key, value) {
  localStorage.setItem(key, JSON.stringify(value));
}

function shortlistStatus(id) {
  const value = state.shortlist[id];
  if (!value) return null;
  if (typeof value === "string") return value;
  return value.status || "saved";
}

function yen(min, max, period) {
  if (!min && !max) return "Maosh yo‘q";
  const suffix = period === "hour" ? "/soat" : period === "month" ? "/oy" : "";
  const fmt = (value) => (period === "hour" ? `¥${value}` : `¥${Math.round(value / 10000) / 10}M`);
  if (min && max) return `${fmt(min)}–${fmt(max)}${suffix}`;
  return `${fmt(min || max)}${suffix}`;
}

function chip(text, kind) {
  return SafeDom.textEl("span", text, kind ? `chip ${kind}` : "chip");
}

function showToast(message) {
  els.toast.hidden = false;
  els.toast.textContent = message;
  setTimeout(() => {
    els.toast.hidden = true;
  }, 3200);
}

function setBanner(text, kind) {
  if (!text) {
    els.statusBanner.hidden = true;
    SafeDom.clear(els.statusBanner);
    return;
  }
  els.statusBanner.hidden = false;
  els.statusBanner.className = kind === "error" ? "banner error" : "banner";
  els.statusBanner.textContent = text;
}

function csrfToken() {
  const match = document.cookie.match(/(?:^|; )aijob_csrf=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function fetchJson(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  const method = (options.method || "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD") {
    headers["X-CSRF-Token"] = csrfToken();
  }
  const response = await fetch(url, { ...options, headers, credentials: "same-origin" });
  if (response.status === 401 && !String(url).startsWith("/auth/")) {
    showLogin(true);
    throw new Error("Kirish talab qilinadi");
  }
  if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
  if (response.status === 204) return {};
  return response.json();
}

function showLogin(visible) {
  els.loginGate.hidden = !visible;
  els.loginGate.classList.toggle("is-open", visible);
}

function profileFromForm() {
  const relocate = document.querySelector("input[name=workPref]:checked").value === "relocate";
  const skills = document.getElementById("skillsInput").value.split(",").map((s) => s.trim()).filter(Boolean);
  const salary = Number(document.getElementById("salaryPrefInput").value);
  return {
    graduation_cohort: document.getElementById("cohortInput").value || null,
    current_student: true,
    skills,
    professional_experience_years: Number(document.getElementById("expInput").value) || 0,
    jlpt: document.getElementById("jlptInput").value || null,
    english: document.getElementById("englishInput").value,
    country: document.getElementById("countryInput").value,
    desired_work_mode: "remote",
    desired_employment: document.getElementById("employmentInput").value,
    seniority: "entry-level",
    willing_to_relocate: relocate,
    salary_preference: salary ? { amount: salary, currency: "JPY", period: "year" } : null,
  };
}

function applyProfileToForm(profile) {
  if (!profile) return;
  if (profile.graduation_cohort) document.getElementById("cohortInput").value = profile.graduation_cohort;
  if (profile.jlpt) document.getElementById("jlptInput").value = profile.jlpt;
  if (profile.english) document.getElementById("englishInput").value = profile.english;
  if (profile.country) document.getElementById("countryInput").value = profile.country;
  document.querySelector(`input[name=workPref][value="${profile.willing_to_relocate ? "relocate" : "remote"}"]`).checked = true;
  if (profile.skills) document.getElementById("skillsInput").value = profile.skills.join(", ");
  if (profile.professional_experience_years != null) document.getElementById("expInput").value = profile.professional_experience_years;
  if (profile.salary_preference && profile.salary_preference.amount) {
    document.getElementById("salaryPrefInput").value = profile.salary_preference.amount;
  }
  if (profile.desired_employment) document.getElementById("employmentInput").value = profile.desired_employment;
}

function persistProfile() {
  saveJson(STORAGE.ui, {
    q: els.searchInput.value,
    mode: searchMode(),
    source: els.sourceFilter.value,
    workMode: els.modeFilter.value,
    sort: els.sortFilter.value,
    tab: state.tab,
  });
  if (!state.user) {
    saveJson(STORAGE.profile, profileFromForm());
    return;
  }
  fetchJson("/me/profile", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      payload: profileFromForm(),
      monitoring_enabled: els.monitorInput.checked,
      alert_needs_verification: els.alertNvInput.checked,
    }),
  }).catch((error) => showToast(error.message));
}

function searchMode() {
  const node = document.querySelector("input[name=searchMode]:checked");
  return node ? node.value : "semantic";
}

function eligibilityKind(value) {
  if (value === "eligible" || value === "confirmed_eligible") return "ok";
  if (value === "incompatible") return "bad";
  return "warn";
}

function eligibilityLabel(value) {
  if (value === "eligible" || value === "confirmed_eligible") return "Mos";
  if (value === "incompatible") return "Mos emas";
  return "Tekshirish kerak";
}

function jobPassesFilters(item) {
  const job = item.job;
  if (els.sourceFilter.value && job.source !== els.sourceFilter.value) return false;
  if (els.modeFilter.value && (job.work_mode || "") !== els.modeFilter.value) return false;
  return true;
}

function sortItems(items) {
  const key = els.sortFilter.value;
  return items.slice().sort((a, b) => {
    if (key === "title") return (a.job.title || "").localeCompare(b.job.title || "", "ja");
    if (key === "deadline") return String(b.job.deadline || "").localeCompare(String(a.job.deadline || ""));
    if (key === "updated") return String(b.job.last_seen_at || "").localeCompare(String(a.job.last_seen_at || ""));
    return (b.score || 0) - (a.score || 0);
  });
}

function currentRows() {
  if (state.tab === "rejected") return sortItems(state.rejected.filter(jobPassesFilters));
  if (state.tab === "shortlist") {
    const ids = Object.keys(state.shortlist).map(Number);
    const all = state.items.concat(state.rejected);
    return sortItems(all.filter((item) => ids.includes(item.job.id) && jobPassesFilters(item)));
  }
  if (state.tab === "inbox") return [];
  return sortItems(state.items.filter(jobPassesFilters));
}

function renderMetrics() {
  const stats = state.stats || {};
  const meta = state.matchMeta || {};
  const rows = [
    ["Xom snapshot", stats.raw_snapshots],
    ["Xom fact", stats.raw_facts],
    ["Jami yozuv", stats.jobs_total],
    ["Unique vakansiya", stats.unique_jobs],
    ["Duplicate", stats.duplicate_jobs],
    ["Mos", meta.eligible_total],
    ["Tekshirish", meta.needs_verification_total],
    ["Mos emas", meta.incompatible_total],
    ["Yopilgan", stats.closed_jobs],
  ];
  SafeDom.clear(els.metrics);
  rows.forEach(([label, value]) => {
    const node = document.createElement("div");
    node.className = "metric";
    node.append(SafeDom.textEl("b", value == null ? "—" : String(value)), SafeDom.textEl("span", label));
    els.metrics.append(node);
  });
  const sources = (stats.sources || []).map((src) => `${src.slug}: ${src.unique_jobs} unique / ${src.last_run_status || "run yo‘q"}`).join(" · ");
  els.healthLine.textContent = sources
    ? `Oxirgi yangilanish: ${stats.last_update || "yo‘q"}. ${sources}`
    : "Manba holati yuklanmadi";
}

function renderJobs() {
  const rows = currentRows();
  const meta = state.matchMeta || {};
  els.resultCount.textContent = state.loading
    ? "Yuklanmoqda…"
    : `${rows.length} ta ko‘rsatilmoqda · unique listable ${state.stats ? state.stats.listable_unique_jobs : "—"} · mos ${meta.eligible_total ?? "—"} · tekshirish ${meta.needs_verification_total ?? "—"} · rad ${meta.incompatible_total ?? "—"}`;
  SafeDom.clear(els.jobList);
  if (state.loading) {
    els.jobList.append(SafeDom.textEl("p", "Natijalar yuklanmoqda…", "empty"));
    return;
  }
  if (state.error) {
    els.jobList.append(SafeDom.textEl("p", `Xato: ${state.error}`, "empty"));
    return;
  }
  if (state.tab === "inbox") {
    renderInbox();
    return;
  }
  if (!rows.length) {
    const empty = state.tab === "shortlist"
      ? "Qisqa ro‘yxat bo‘sh."
      : state.tab === "rejected"
        ? "Rad etilgan vakansiya yo‘q."
        : "Mos vakansiya yo‘q. Eligible=0 bo‘lishi mumkin — bu taxmin emas.";
    els.jobList.append(SafeDom.textEl("p", empty, "empty"));
    return;
  }
  rows.forEach((item, index) => {
    const job = item.job;
    const card = document.createElement("article");
    card.className = `job-card${job.id === state.selectedId ? " active" : ""}`;
    card.dataset.id = String(job.id);
    card.tabIndex = 0;
    card.setAttribute("role", "button");
    const title = SafeDom.textEl("h3", job.title);
    title.lang = "ja";
    card.append(
      title,
      SafeDom.textEl("p", `${job.company} · ${job.location || "joy noma’lum"}`, "muted"),
      SafeDom.textEl("p", `Moslik balli ${Number(item.score || 0).toFixed(2)} — ishga olish ehtimoli emas`, "hint")
    );
    const chips = document.createElement("div");
    chips.className = "chips";
    chips.append(
      chip(eligibilityLabel(item.eligibility), eligibilityKind(item.eligibility)),
      chip(job.source),
      chip(yen(job.salary_min, job.salary_max, job.salary_period), "gold"),
      chip(job.work_mode || "ish tartibi noma’lum")
    );
    if (job.live_verified === false || job.verification_status === "imported_unverified" || job.ingest_kind === "manual") {
      chips.append(chip("Manual, tasdiqlanmagan", "warn"));
    }
    const listed = shortlistStatus(job.id);
    if (listed) chips.append(chip(`Ro‘yxat: ${listed}`));
    card.append(chips);
    card.dataset.index = String(index);
    els.jobList.append(card);
  });
}

function factBlock(fact) {
  const block = document.createElement("div");
  const conflict = fact.status === "conflicting" || fact.value === "conflicting" || fact.value === "unknown";
  block.className = conflict ? "fact conflict" : "fact";
  block.append(
    SafeDom.textEl("strong", `${fact.field}: ${fact.value}${fact.is_current === false ? " (eski)" : ""}`),
    SafeDom.textEl("blockquote", fact.quote || "")
  );
  if (fact.observed_at) block.append(SafeDom.textEl("p", `Kuzatilgan: ${fact.observed_at}`, "hint"));
  if (fact.extraction_method) block.append(SafeDom.textEl("p", `Usul: ${fact.extraction_method}`, "hint"));
  return block;
}

function renderDetail(job, item) {
  SafeDom.clear(els.jobDetail);
  const title = SafeDom.textEl("h3", job.title);
  title.lang = "ja";
  els.jobDetail.append(
    SafeDom.textEl("p", job.source, "eyebrow"),
    title,
    SafeDom.textEl("p", `${job.company} · ${job.location || "joy noma’lum"}`, "muted")
  );
  if (item) {
    els.jobDetail.append(
      chip(eligibilityLabel(item.eligibility), eligibilityKind(item.eligibility)),
      SafeDom.textEl("p", `Moslik balli ${Number(item.score).toFixed(2)} — ishga olish ehtimoli emas`, "hint")
    );
  }
  const chips = document.createElement("div");
  chips.className = "chips";
  chips.append(
    chip(yen(job.salary_min, job.salary_max, job.salary_period), "gold"),
    chip(`Ish tartibi: ${job.work_mode || "noma’lum"}`),
    chip(`Ariza (overseas application): ${job.overseas_application}`),
    chip(`Ish (overseas employment): ${job.overseas_employment}`),
    chip(`UZ shartnoma/to‘lov: ${job.uzbekistan_eligibility}/${job.payment_contract_eligibility}`),
    chip(`Deadline: ${job.deadline || "yo‘q"}`)
  );
  if (job.live_verified === false || job.ingest_kind === "manual") chips.append(chip("Manual import, live tekshirilmagan", "warn"));
  els.jobDetail.append(chips);

  const linkWrap = document.createElement("p");
  const safeUrl = SafeDom.safeHttpUrl(job.url);
  if (safeUrl) {
    const link = document.createElement("a");
    link.href = safeUrl;
    link.target = "_blank";
    link.rel = "noreferrer noopener";
    link.textContent = "Manba URL";
    linkWrap.append(link);
  } else {
    linkWrap.append(SafeDom.textEl("span", "Manba havolasi yaroqsiz", "muted"));
  }
  els.jobDetail.append(linkWrap);
  els.jobDetail.append(SafeDom.textEl("p", `Kuzatilgan: ${job.last_seen_at || job.first_seen_at || "noma’lum"}`, "hint"));
  els.jobDetail.append(SafeDom.textEl("p", `O‘zgargan: ${job.last_changed_at || "noma’lum"}`, "hint"));

  const stack = document.createElement("div");
  stack.className = "chips";
  (job.stack || []).forEach((itemName) => stack.append(chip(itemName)));
  els.jobDetail.append(stack);

  if (item && item.requirements) {
    els.jobDetail.append(SafeDom.textEl("h2", "Eligibility sabablari"));
    item.requirements.forEach((req) => {
      const block = document.createElement("div");
      block.className = "fact";
      block.append(
        SafeDom.textEl("strong", `${req.name}: ${req.state}`),
        SafeDom.textEl("p", req.reason || "")
      );
      (req.evidence || []).slice(0, 3).forEach((ev) => {
        block.append(SafeDom.textEl("blockquote", `${ev.field || ""}: ${ev.quote || ""}`));
      });
      els.jobDetail.append(block);
    });
  }

  const current = (job.facts || []).filter((fact) => fact.is_current !== false);
  const history = (job.facts || []).filter((fact) => fact.is_current === false);
  els.jobDetail.append(SafeDom.textEl("h2", "Joriy dalillar"));
  current.forEach((fact) => els.jobDetail.append(factBlock(fact)));
  if (history.length) {
    els.jobDetail.append(SafeDom.textEl("h2", "O‘zgarish tarixi"));
    history.slice(0, 20).forEach((fact) => els.jobDetail.append(factBlock(fact)));
  }

  const tracker = document.createElement("div");
  tracker.className = "tracker";
  ["saved", "applied", "interview", "offer", "rejected", "delete"].forEach((status) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = status === "delete" ? "ghost" : "";
    btn.textContent = {
      saved: "Saqlash",
      applied: "Ariza",
      interview: "Suhbat",
      offer: "Taklif",
      rejected: "Rad",
      delete: "Ro‘yxatdan olib tashlash",
    }[status];
    btn.addEventListener("click", () => {
      if (status === "delete") delete state.shortlist[job.id];
      else {
        state.shortlist[job.id] = {
          status,
          note: (state.shortlist[job.id] && state.shortlist[job.id].note) || "",
          updated_at: new Date().toISOString(),
        };
      }
      saveJson(STORAGE.shortlist, state.shortlist);
      if (state.user) {
        if (status === "delete") {
          fetchJson(`/me/applications/${job.id}`, { method: "DELETE" }).catch((error) => showToast(error.message));
        } else {
          fetchJson("/me/applications", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ job_id: job.id, status, note: "" }),
          }).catch((error) => showToast(error.message));
        }
      }
      renderJobs();
      showToast(status === "delete" ? "Qisqa ro‘yxatdan olib tashlandi" : `Holat: ${status}`);
    });
    tracker.append(btn);
  });
  els.jobDetail.append(tracker);
}

function renderInbox() {
  const notes = state.notifications || [];
  els.resultCount.textContent = `${notes.length} ta bildirishnoma`;
  if (!notes.length) {
    els.jobList.append(SafeDom.textEl("p", "Bildirishnoma yo‘q. Monitoring opt-in. Mos emas (incompatible) uchun alert yo‘q.", "empty"));
    return;
  }
  notes.forEach((note) => {
    const card = document.createElement("article");
    card.className = "job-card";
    card.tabIndex = 0;
    if (note.job_id) card.dataset.id = String(note.job_id);
    card.append(
      SafeDom.textEl("h3", note.event_type),
      SafeDom.textEl("p", note.reason),
      chip(note.outbox_status || "pending"),
      note.evidence && note.evidence.uncertain ? chip("Noaniq", "warn") : document.createTextNode(""),
    );
    card.addEventListener("click", () => {
      if (note.job_id) openJob(note.job_id).catch((error) => showToast(error.message));
      fetchJson(`/me/notifications/${note.id}/read`, { method: "POST" }).catch(() => {});
    });
    els.jobList.append(card);
  });
}

function setTab(tab) {
  state.tab = tab;
  els.tabVisible.setAttribute("aria-selected", tab === "visible" ? "true" : "false");
  els.tabRejected.setAttribute("aria-selected", tab === "rejected" ? "true" : "false");
  els.tabShortlist.setAttribute("aria-selected", tab === "shortlist" ? "true" : "false");
  if (els.tabInbox) els.tabInbox.setAttribute("aria-selected", tab === "inbox" ? "true" : "false");
  persistProfile();
  renderJobs();
}

async function openJob(id) {
  state.selectedId = id;
  const item = state.items.concat(state.rejected).find((row) => row.job.id === id);
  const job = await fetchJson(`/jobs/${id}`);
  renderDetail(job, item);
  document.querySelectorAll(".job-card").forEach((card) => {
    card.classList.toggle("active", Number(card.dataset.id) === id);
  });
}

async function loadStats() {
  state.stats = await fetchJson("/stats");
  renderMetrics();
}

async function loadMatch() {
  persistProfile();
  state.loading = true;
  state.error = null;
  setBanner("Moslik hisoblanmoqda…");
  renderJobs();
  try {
    const profile = profileFromForm();
    const params = new URLSearchParams({ limit: "100", mode: searchMode() });
    const q = els.searchInput.value.trim();
    if (q) params.set("q", q);
    const data = await fetchJson(`/match?${params.toString()}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(profile),
    });
    state.items = data.items || [];
    state.rejected = data.rejected || [];
    state.matchMeta = data;
    const ids = state.items.map((item) => item.job.id);
    if (new Set(ids).size !== ids.length) throw new Error("Default natijada duplicate bor");
    setBanner(
      `Mos ${data.eligible_total}, tekshirish ${data.needs_verification_total}, rad ${data.incompatible_total}. ${data.score_disclaimer || ""}`
    );
  } catch (error) {
    state.error = error.message;
    setBanner(error.message, "error");
  } finally {
    state.loading = false;
    renderMetrics();
    renderJobs();
  }
}

els.jobList.addEventListener("click", (event) => {
  const card = event.target.closest(".job-card");
  if (card) openJob(Number(card.dataset.id)).catch((error) => showToast(error.message));
});

els.jobList.addEventListener("keydown", (event) => {
  const cards = [...els.jobList.querySelectorAll(".job-card")];
  if (!cards.length) return;
  const active = document.activeElement;
  const index = cards.indexOf(active);
  if (event.key === "ArrowDown" && index >= 0 && index < cards.length - 1) {
    event.preventDefault();
    cards[index + 1].focus();
  }
  if (event.key === "ArrowUp" && index > 0) {
    event.preventDefault();
    cards[index - 1].focus();
  }
  if (event.key === "Enter" && index >= 0) {
    openJob(Number(cards[index].dataset.id)).catch((error) => showToast(error.message));
  }
});

els.tabVisible.addEventListener("click", () => setTab("visible"));
els.tabRejected.addEventListener("click", () => setTab("rejected"));
els.tabShortlist.addEventListener("click", () => setTab("shortlist"));
if (els.tabInbox) els.tabInbox.addEventListener("click", () => {
  loadNotifications().then(() => setTab("inbox")).catch((error) => showToast(error.message));
});
els.applyProfile.addEventListener("click", () => loadMatch().catch((error) => showToast(error.message)));
els.applyFilters.addEventListener("click", () => loadMatch().catch((error) => showToast(error.message)));
els.searchInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") loadMatch().catch((error) => showToast(error.message));
});
els.sortFilter.addEventListener("change", renderJobs);
els.sourceFilter.addEventListener("change", renderJobs);
els.modeFilter.addEventListener("change", renderJobs);

els.resetPrefs.addEventListener("click", () => {
  localStorage.removeItem(STORAGE.profile);
  localStorage.removeItem(STORAGE.shortlist);
  localStorage.removeItem(STORAGE.ui);
  state.shortlist = {};
  showToast("Mahalliy sozlamalar o‘chirildi. Admin token saqlanmagan.");
  if (state.user) persistProfile();
  loadMatch().catch((error) => showToast(error.message));
});

els.ingestBtn.addEventListener("click", async () => {
  const token = (els.adminToken.value || "").trim();
  if (!token) {
    showToast("Yig‘ish uchun admin token kiriting");
    return;
  }
  els.ingestBtn.disabled = true;
  try {
    const run = await fetchJson("/ingest/run?max_jobs=12", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    showToast(`Yig‘ish navbatda: run #${run.id}`);
    await Promise.all([loadStats(), loadMatch()]);
  } catch (error) {
    showToast(error.message);
  } finally {
    els.adminToken.value = "";
    els.ingestBtn.disabled = false;
  }
});

async function loadNotifications() {
  if (!state.user) return;
  state.notifications = await fetchJson("/me/notifications");
}

async function loadServerState() {
  const profile = await fetchJson("/me/profile");
  if (profile.payload && Object.keys(profile.payload).length) applyProfileToForm(profile.payload);
  els.monitorInput.checked = Boolean(profile.monitoring_enabled);
  els.alertNvInput.checked = Boolean(profile.alert_needs_verification);
  const apps = await fetchJson("/me/applications");
  state.shortlist = {};
  apps.forEach((row) => {
    state.shortlist[row.job_id] = { status: row.status, note: row.note || "", updated_at: row.updated_at };
  });
  await loadNotifications();
}

async function boot() {
  applyProfileToForm(loadJson(STORAGE.profile, null));
  const params = new URLSearchParams(location.search);
  if (params.get("relocate") === "1") {
    const relocate = document.querySelector("input[name=workPref][value=relocate]");
    if (relocate) relocate.checked = true;
  }
  if (params.get("tab")) state.tab = params.get("tab");
  if (params.get("job")) state.selectedId = Number(params.get("job"));
  const ui = loadJson(STORAGE.ui, null);
  if (ui) {
    if (ui.q) els.searchInput.value = ui.q;
    if (ui.mode) {
      const modeNode = document.querySelector(`input[name=searchMode][value="${ui.mode}"]`);
      if (modeNode) modeNode.checked = true;
    }
    if (ui.source) els.sourceFilter.value = ui.source;
    if (ui.workMode) els.modeFilter.value = ui.workMode;
    if (ui.sort) els.sortFilter.value = ui.sort;
    if (ui.tab && !params.get("tab")) state.tab = ui.tab;
  }
  if (params.get("tab")) state.tab = params.get("tab");
  try {
    state.user = await fetchJson("/auth/me");
    els.userLabel.textContent = state.user.email;
    els.logoutBtn.hidden = false;
    showLogin(false);
    await loadServerState();
  } catch (_err) {
    state.user = null;
    showLogin(true);
  }
  setTab(state.tab);
  await Promise.all([loadStats(), loadMatch()]);
  if (state.selectedId) await openJob(state.selectedId);
}

els.loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  els.loginError.hidden = true;
  try {
    state.user = await fetchJson("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: els.loginEmail.value, password: els.loginPassword.value }),
    });
    els.loginPassword.value = "";
    els.userLabel.textContent = state.user.email;
    els.logoutBtn.hidden = false;
    showLogin(false);
    await loadServerState();
    await loadMatch();
  } catch (error) {
    els.loginError.hidden = false;
    els.loginError.textContent = error.message;
  }
});

els.logoutBtn.addEventListener("click", async () => {
  try {
    await fetchJson("/auth/logout", { method: "POST" });
  } catch (_err) {
    /* still clear local session view */
  }
  state.user = null;
  els.userLabel.textContent = "";
  els.logoutBtn.hidden = true;
  showLogin(true);
});

els.importLocalBtn.addEventListener("click", async () => {
  if (!state.user) return;
  try {
    await fetchJson("/me/import-local", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        profile: loadJson(STORAGE.profile, profileFromForm()),
        shortlist: loadJson(STORAGE.shortlist, state.shortlist),
      }),
    });
    await loadServerState();
    showToast("Mahalliy ma’lumot import qilindi (bir marta).");
  } catch (error) {
    showToast(error.message);
  }
});

boot().catch((error) => showToast(error.message));
