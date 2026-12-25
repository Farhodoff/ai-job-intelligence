const state = {
  jobs: [],
  selectedId: null,
};

const els = {
  ingestBtn: document.getElementById("ingestBtn"),
  adminToken: document.getElementById("adminToken"),
  applyFilters: document.getElementById("applyFilters"),
  searchInput: document.getElementById("searchInput"),
  sourceFilter: document.getElementById("sourceFilter"),
  stackFilter: document.getElementById("stackFilter"),
  salaryFilter: document.getElementById("salaryFilter"),
  japaneseFilter: document.getElementById("japaneseFilter"),
  remoteFilter: document.getElementById("remoteFilter"),
  overseasFilter: document.getElementById("overseasFilter"),
  statusFilter: document.getElementById("statusFilter"),
  jobList: document.getElementById("jobList"),
  jobDetail: document.getElementById("jobDetail"),
  resultCount: document.getElementById("resultCount"),
  demoList: document.getElementById("demoList"),
  toast: document.getElementById("toast"),
};

function yen(min, max) {
  if (!min && !max) return "Maosh ko‘rsatilmagan";
  const fmt = (value) => `¥${(value / 1_000_000).toFixed(value % 1_000_000 ? 1 : 0)}M`;
  if (min && max) return `${fmt(min)} ~ ${fmt(max)}`;
  if (min) return `${fmt(min)}+`;
  return `${fmt(max)} gacha`;
}

function chip(text, kind = "") {
  return SafeDom.textEl("span", text, kind ? `chip ${kind}` : "chip");
}

function jobChips(job) {
  const wrap = document.createElement("div");
  wrap.className = "chips";
  wrap.append(
    chip(job.source === "japan_dev" ? "Japan Dev" : "TokyoDev"),
    chip(yen(job.salary_min, job.salary_max), "gold"),
    chip(job.remote_level ? `Remote: ${job.remote_level}` : "Remote noma’lum"),
    chip(
      job.overseas_ok === "yes" ? "Xorijdan mumkin" : job.overseas_ok === "no" ? "Xorijdan mumkin emas" : "Xorij noma’lum",
      job.overseas_ok === "yes" ? "ok" : job.overseas_ok === "no" ? "warn" : ""
    )
  );
  if (job.overseas_conflict) wrap.append(chip("Remote ≠ overseas", "warn"));
  if (job.japanese_level) wrap.append(chip(`JP: ${job.japanese_level}`));
  if (job.status === "closed") wrap.append(chip("Yopilgan", "warn"));
  return wrap;
}

function showToast(message) {
  els.toast.hidden = false;
  els.toast.textContent = message;
  setTimeout(() => {
    els.toast.hidden = true;
  }, 3200);
}

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    throw new Error(`${response.status} ${response.statusText}`);
  }
  return response.json();
}

function emptyMessage(text) {
  return SafeDom.textEl("p", text, "empty");
}

function renderJobs(jobs, total) {
  state.jobs = jobs;
  els.resultCount.textContent = `${total} ta vakansiya`;
  SafeDom.clear(els.jobList);
  if (!jobs.length) {
    els.jobList.append(emptyMessage("Mos vakansiya topilmadi. Avval yig‘ishni boshlang."));
    return;
  }
  jobs.forEach((job) => {
    const card = document.createElement("article");
    card.className = `job-card${job.id === state.selectedId ? " active" : ""}`;
    card.dataset.id = String(job.id);
    card.append(
      SafeDom.textEl("h3", job.title),
      SafeDom.textEl("p", `${job.company} · ${job.location || "Joylashuv noma’lum"}`, "muted"),
      jobChips(job)
    );
    els.jobList.append(card);
  });
}

function renderDetail(job) {
  SafeDom.clear(els.jobDetail);
  els.jobDetail.append(
    SafeDom.textEl("p", job.source, "eyebrow"),
    SafeDom.textEl("h3", job.title),
    SafeDom.textEl("p", `${job.company} · ${job.location || "Joylashuv noma’lum"}`, "muted"),
    jobChips(job)
  );

  const linkWrap = document.createElement("p");
  const safeUrl = SafeDom.safeHttpUrl(job.url);
  if (safeUrl) {
    const link = document.createElement("a");
    link.href = safeUrl;
    link.target = "_blank";
    link.rel = "noreferrer noopener";
    link.textContent = "Manba sahifasi";
    linkWrap.append(link);
  } else {
    linkWrap.append(SafeDom.textEl("span", "Manba havolasi yaroqsiz", "muted"));
  }
  els.jobDetail.append(linkWrap);

  const stackWrap = document.createElement("div");
  stackWrap.className = "chips";
  (job.stack || []).forEach((item) => stackWrap.append(chip(item)));
  els.jobDetail.append(stackWrap);

  const facts = document.createElement("div");
  facts.className = "facts";
  (job.facts || []).forEach((fact) => {
    const block = document.createElement("div");
    block.className = "fact";
    block.append(
      SafeDom.textEl("strong", `${fact.field}: ${fact.value}`),
      SafeDom.textEl("blockquote", fact.quote)
    );
    facts.append(block);
  });
  els.jobDetail.append(facts);
}

async function loadJobs() {
  const query = els.searchInput.value.trim();
  if (query) {
    const data = await fetchJson(`/jobs/search?q=${encodeURIComponent(query)}`);
    renderJobs(data.items, data.items.length);
    return;
  }
  const params = new URLSearchParams();
  if (els.sourceFilter.value) params.set("source", els.sourceFilter.value);
  if (els.stackFilter.value.trim()) params.set("stack", els.stackFilter.value.trim());
  if (els.salaryFilter.value) params.set("min_salary", els.salaryFilter.value);
  if (els.japaneseFilter.value) params.set("japanese_level", els.japaneseFilter.value);
  if (els.remoteFilter.value) params.set("remote", els.remoteFilter.value);
  if (els.overseasFilter.value) params.set("overseas_ok", els.overseasFilter.value);
  params.set("status", els.statusFilter.value);
  const data = await fetchJson(`/jobs?${params.toString()}`);
  renderJobs(data.items, data.total);
}

async function loadDemo() {
  const data = await fetchJson("/demo/remote-vs-overseas");
  SafeDom.clear(els.demoList);
  if (!data.items.length) {
    els.demoList.append(emptyMessage("Hozircha ziddiyatli remote/overseas holati yo‘q."));
    return;
  }
  data.items.forEach((item) => {
    const card = document.createElement("article");
    card.className = "demo-item";
    card.dataset.id = String(item.job.id);
    card.append(
      SafeDom.textEl("h3", item.job.title),
      SafeDom.textEl("p", item.job.company, "muted"),
      SafeDom.textEl("p", item.reason),
      jobChips(item.job)
    );
    els.demoList.append(card);
  });
}

async function openJob(id) {
  state.selectedId = id;
  const job = await fetchJson(`/jobs/${id}`);
  renderDetail(job);
  document.querySelectorAll(".job-card").forEach((card) => {
    card.classList.toggle("active", Number(card.dataset.id) === id);
  });
}

els.jobList.addEventListener("click", (event) => {
  const card = event.target.closest(".job-card");
  if (card) openJob(Number(card.dataset.id));
});

els.demoList.addEventListener("click", (event) => {
  const card = event.target.closest(".demo-item");
  if (card) openJob(Number(card.dataset.id));
});

els.applyFilters.addEventListener("click", () => {
  loadJobs().catch((error) => showToast(error.message));
});

els.searchInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") loadJobs().catch((error) => showToast(error.message));
});

els.ingestBtn.addEventListener("click", async () => {
  const token = (els.adminToken.value || "").trim();
  if (!token) {
    showToast("Yig‘ish uchun admin token kiriting");
    return;
  }
  els.ingestBtn.disabled = true;
  els.ingestBtn.textContent = "Yig‘ilmoqda...";
  try {
    const run = await fetchJson("/ingest/run?max_jobs=12", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    showToast(`Yig‘ish ${run.status}: ${run.stats.jobs_upserted || 0} ta vakansiya`);
    await Promise.all([loadJobs(), loadDemo()]);
  } catch (error) {
    showToast(error.message);
  } finally {
    els.adminToken.value = "";
    els.ingestBtn.disabled = false;
    els.ingestBtn.textContent = "Yig‘ishni boshlash";
  }
});

Promise.all([loadJobs(), loadDemo()]).catch((error) => showToast(error.message));
