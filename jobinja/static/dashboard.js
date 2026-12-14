"use strict";

const byId = (id) => document.getElementById(id);
const filters = byId("filters");
const rows = byId("applicant-rows");
const details = byId("details");
const numbers = new Intl.NumberFormat("fa-IR");
const dates = new Intl.DateTimeFormat("fa-IR", { dateStyle: "medium", timeZone: "Asia/Tehran" });
const statuses = {
  discovered: "ثبت‌شده", downloaded: "دانلودشده", extracted: "متن استخراج شد",
  evaluated: "ارزیابی‌شده", exported: "صادرشده", needs_review: "نیازمند بازبینی",
  failed: "ناموفق",
};
const evaluationLabels = {
  completed: "ارزیابی کامل", pending: "در انتظار ارزیابی",
  failed: "ارزیابی ناموفق", blocked: "نیازمند تنظیمات",
};
const outcomes = {
  met: "دارای شواهد", partial: "شواهد محدود", not_met: "معیار برآورده نشده",
  insufficient_evidence: "شواهد کافی نیست",
};

let session = null;
let listVersion = 0;
let detailVersion = 0;
let filterTimer;
let scanTimer;
let scanVersion = 0;
const runTime = new Intl.DateTimeFormat("fa-IR", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Tehran",
});
const displayNumber = (value) => value == null ? "—" : numbers.format(value);
const displayDate = (value) => value ? dates.format(new Date(value)) : "—";

function element(tag, value = "", className) {
  const node = document.createElement(tag);
  node.textContent = value;
  if (className) node.className = className;
  return node;
}

function notice(message, error = false) {
  const node = byId("notice");
  node.textContent = message;
  node.classList.toggle("error", error);
  node.hidden = !message;
}

function signOut(message = "") {
  session?.controller.abort();
  session = null;
  clearTimeout(filterTimer);
  clearTimeout(scanTimer);
  scanVersion++;
  filters.reset();
  rows.replaceChildren();
  byId("detail-body").replaceChildren();
  byId("detail-title").textContent = "جزئیات درخواست";
  byId("result-count").textContent = "";
  byId("list-message").hidden = true;
  if (details.open) details.close();
  byId("workspace").hidden = true;
  byId("logout").hidden = true;
  byId("gate").hidden = false;
  byId("login-error").textContent = message;
  byId("login").querySelector("button").disabled = false;
  byId("token").value = "";
  byId("token").focus();
}

async function request(path, options = {}, current = session) {
  if (!current) throw new DOMException("Session unavailable", "AbortError");
  const response = await fetch(path, {
    ...options,
    headers: { Authorization: `Bearer ${current.token}` },
    signal: current.controller.signal,
  });
  if (current !== session) throw new DOMException("Session changed", "AbortError");
  if (response.status === 401) {
    signOut("توکن دسترسی معتبر نیست. دوباره وارد شوید.");
    throw new DOMException("Authentication failed", "AbortError");
  }
  return response;
}

async function json(path, current = session) {
  const response = await request(path, {}, current);
  if (!response.ok) throw new Error("دریافت اطلاعات ناموفق بود. دوباره تلاش کنید.");
  return response.json();
}

function showError(error, current = session) {
  if (error.name !== "AbortError" && current === session) {
    notice(error.message || "درخواست ناموفق بود.", true);
  }
}

function badge(status) {
  const node = element("span", statuses[status] || status, "badge");
  node.dataset.status = status;
  return node;
}

function renderRows(items) {
  const count = byId("result-count");
  byId("clear-filters").hidden = !Array.from(new FormData(filters).values()).some(Boolean);
  count.textContent = `${numbers.format(items.length)} درخواست`;
  const message = byId("list-message");
  message.textContent = "درخواستی مطابق این فیلترها پیدا نشد.";
  message.hidden = items.length > 0;
  rows.replaceChildren(...items.map((item) => {
    const row = element("tr");
    const name = element("td");
    name.append(element("span", item.candidate_name));
    name.append(element("span", item.job_title, "compact-job"));
    row.append(name, element("td", item.job_title), element("td", displayNumber(item.score)));
    row.cells[2].classList.add("score-cell");
    const status = element("td");
    status.append(badge(item.status));
    if (item.evaluation_status !== "completed") {
      status.append(element("span", evaluationLabels[item.evaluation_status], "resume-flag"));
    }
    const action = element("td");
    const button = element("button", "جزئیات", "quiet");
    button.type = "button";
    button.setAttribute("aria-label", `جزئیات ${item.candidate_name}، ${item.job_title}`);
    button.addEventListener("click", () => openDetails(item.id));
    action.append(button);
    if (!item.resume_available) action.append(element("span", "فایل موجود نیست", "resume-flag"));
    row.append(status, element("td", displayDate(item.applied_at)), action);
    return row;
  }));
}

async function loadList(current = session) {
  const version = ++listVersion;
  const query = new URLSearchParams();
  for (const [name, value] of new FormData(filters)) {
    if (value) query.set(name, value);
  }
  const { applications } = await json(`/api/applications?${query}`, current);
  if (version === listVersion && current === session) renderRows(applications);
}

function showMetrics(stats) {
  for (const [id, key] of Object.entries({
    total: "total_applications", new: "new_applications", analyzed: "analyzed_applications",
    pending: "pending_applications", average: "average_score",
  })) byId(id).textContent = displayNumber(stats[key]);
}

async function refresh(current, initialStats) {
  const [stats, listing, workbook] = await Promise.all([
    initialStats || json("/api/dashboard", current),
    json("/api/applications", current),
    request("/api/export", { method: "HEAD" }, current),
  ]);
  if (current !== session) return;
  showMetrics(stats);
  const jobs = filters.elements.job_title;
  const previous = jobs.value;
  const titles = [...new Set(listing.applications.map((item) => item.job_title))].sort(
    (a, b) => a.localeCompare(b, "fa"),
  );
  jobs.replaceChildren(new Option("همه شغل‌ها", ""), ...titles.map(
    (title) => new Option(title, title),
  ));
  if (titles.includes(previous)) jobs.value = previous;
  byId("export").disabled = !workbook.ok;
  await loadList(current);
}

function addDetail(body, label, content) {
  const section = element("section");
  section.append(element("h3", label));
  section.append(typeof content === "string" ? element("p", content) : content);
  body.append(section);
}

async function openDetails(id) {
  const current = session;
  const version = ++detailVersion;
  const body = byId("detail-body");
  byId("detail-title").textContent = "جزئیات درخواست";
  body.replaceChildren(element("p", "در حال دریافت اطلاعات…"));
  if (!details.open) details.showModal();
  try {
    const item = await json(`/api/applications/${encodeURIComponent(id)}`, current);
    if (!details.open || version !== detailVersion || current !== session) return;
    byId("detail-title").textContent = item.candidate_name;
    const meta = element("div", "", "detail-note");
    meta.append(element("strong", item.job_title), badge(item.status));
    if (item.score != null) meta.append(element("span", `امتیاز ${displayNumber(item.score)} از ۱۰۰`));
    if (item.applied_at) meta.append(element("span", displayDate(item.applied_at)));
    body.replaceChildren(meta);
    addDetail(body, "شناسه‌های منبع", [item.employer_id, item.job_id, item.source_application_id]
      .filter(Boolean).join(" · "));
    if (item.resume_metadata) {
      const { file_type, size_bytes, archived_at } = item.resume_metadata;
      addDetail(body, "فایل بایگانی‌شده", [
        file_type, `${displayNumber(size_bytes)} بایت`, runTime.format(new Date(archived_at)),
      ].join(" · "));
    }
    addDetail(body, "شرح شغل", item.job_description || "شرح شغل هنوز ثبت نشده است.");
    const evaluation = item.evaluation;
    if (evaluation) {
      addDetail(body, "خلاصه", evaluation.summary_fa);
      addDetail(body, "دلیل امتیاز", evaluation.score_reason_fa);
      const criteria = element("ul");
      for (const criterion of evaluation.criteria) {
        const entry = element("li");
        entry.append(element("strong", `${criterion.requirement || criterion.criterion_id} · ${outcomes[criterion.status] || criterion.status}`));
        if (criterion.evidence) entry.append(element("p", criterion.evidence));
        criteria.append(entry);
      }
      addDetail(body, "معیارها و شواهد", criteria);
      if (evaluation.missing_criterion_ids.length) {
        const criteriaLabels = new Map(evaluation.criteria.map(
          (criterion) => [criterion.criterion_id, criterion.requirement],
        ));
        addDetail(body, "اطلاعات نامشخص", evaluation.missing_criterion_ids.map(
          (id) => criteriaLabels.get(id) || id,
        ).join("، "));
      }
    } else {
      const explanation = element("div");
      explanation.append(element("p", evaluationLabels[item.evaluation_status]));
      if (item.evaluation_reason) explanation.append(element("p", item.evaluation_reason));
      addDetail(body, "ارزیابی", explanation);
    }
    if (item.issue) addDetail(body, "نیاز به پیگیری", item.issue.reason);
    if (item.resume_available && item.resume_url) {
      const button = element("button", "دریافت رزومه");
      button.type = "button";
      button.addEventListener("click", () => download(
        item.resume_url, null, button, body,
      ));
      body.append(button);
    } else {
      body.append(unavailableResume());
    }
  } catch (error) {
    if (current === session && version === detailVersion && details.open) {
      body.replaceChildren(element("p", error.message, "error"));
    }
  }
}

function unavailableResume() {
  const message = element("p", "فایل رزومه در دسترس نیست.", "muted");
  message.setAttribute("role", "status");
  return message;
}

async function download(path, filename, button, detailBody) {
  const current = session;
  button.disabled = true;
  try {
    const response = await request(path);
    if (response.status === 404 && detailBody) {
      if (current === session && button.isConnected) button.replaceWith(unavailableResume());
      return;
    }
    if (!response.ok) throw new Error("فایل در دسترس نیست یا دریافت آن ناموفق بود.");
    const blob = await response.blob();
    if (current !== session) return;
    const url = URL.createObjectURL(blob);
    const link = element("a");
    link.href = url;
    link.download = filename || (blob.type === "application/pdf" ? "resume.pdf" : "resume.docx");
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    if (detailBody && current === session && error.name !== "AbortError") {
      const previous = detailBody.querySelector(".download-error");
      previous?.remove();
      const feedback = element("p", error.message, "download-error");
      feedback.setAttribute("role", "alert");
      detailBody.append(feedback);
    } else {
      showError(error, current);
    }
  } finally {
    button.disabled = false;
  }
}

const scanMessages = {
  running: "بررسی درخواست‌ها در حال انجام است…",
  completed: "بررسی درخواست‌ها پایان یافت.",
  partial: "بررسی کامل نشده است. موارد در انتظار یا نیازمند پیگیری را بررسی کنید.",
  verification_required: "ورود یا تأیید کارفرما لازم است. پس از تأیید در مرورگر مجاز، بررسی را دوباره شروع کنید.",
  failed: "بررسی ناموفق بود. بسته ورودی و تنظیمات را بررسی کنید.",
  busy: "یک فرایند دیگر در حال بررسی درخواست‌هاست.",
};

const runLabels = {
  idle: "اجرا نشده", running: "در حال اجرا", completed: "موفق",
  partial: "ناتمام", verification_required: "نیازمند تأیید کارفرما", failed: "ناموفق", busy: "در انتظار",
};

function showRun(run) {
  const state = byId("run-state");
  state.textContent = runLabels[run.status] || "نامشخص";
  state.dataset.status = run.status;
  const meta = [];
  if (run.finished_at || run.started_at) {
    const time = new Date(run.finished_at || run.started_at);
    if (!Number.isNaN(time.getTime())) meta.push(runTime.format(time));
  }
  if (run.applications_with_issues != null) {
    meta.push(`${displayNumber(run.applications_with_issues)} مورد نیازمند پیگیری`);
  }
  if (run.collection_counts) {
    const { discovered, transfers_completed, reused, download_issues } = run.collection_counts;
    meta.push(`${displayNumber(discovered)} درخواست شناسایی‌شده`);
    meta.push(`${displayNumber(transfers_completed)} انتقال کامل`);
    meta.push(`${displayNumber(reused)} فایل بایگانی‌شدهٔ استفاده‌شده`);
    meta.push(`${displayNumber(download_issues)} مشکل دریافت فایل`);
  }
  if (run.error && run.status !== "verification_required") meta.push(run.error);
  byId("run-meta").textContent = meta.join(" · ") || (
    run.status === "idle" ? "هنوز اجرایی در این نشست سرور ثبت نشده است." : ""
  );
}

async function watchScan(run, current, version) {
  if (current !== session || version !== scanVersion) return;
  showRun(run);
  const button = byId("scan");
  button.disabled = run.status === "running";
  if (run.status === "idle") {
    notice("");
    return;
  }
  notice(scanMessages[run.status], ["failed", "busy", "partial", "verification_required"].includes(run.status));
  if (run.status !== "running") {
    await refresh(current);
    return;
  }
  scanTimer = setTimeout(async () => {
    try {
      const status = await json(`/api/scan/status?run_id=${encodeURIComponent(run.run_id)}`, current);
      await watchScan(status, current, version);
    } catch (error) {
      if (version === scanVersion) {
        if (current === session) button.disabled = false;
        showError(error, current);
      }
    }
  }, 700);
}

async function refreshScan(current, refreshRecords = true) {
  const previous = scanVersion;
  const run = await json("/api/scan/status", current);
  if (previous !== scanVersion || current !== session) return;
  const version = ++scanVersion;
  clearTimeout(scanTimer);
  if (run.status !== "running") {
    showRun(run);
    byId("scan").disabled = false;
    notice(scanMessages[run.status] || "", ["failed", "busy", "partial", "verification_required"].includes(run.status));
  } else {
    await watchScan(run, current, version);
  }
  if (refreshRecords) await refresh(current);
}

byId("refresh-run").addEventListener("click", async (event) => {
  const current = session;
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await refreshScan(current);
  } catch (error) {
    showError(error, current);
  } finally {
    button.disabled = false;
  }
});

byId("scan").addEventListener("click", async () => {
  const current = session;
  const button = byId("scan");
  const version = ++scanVersion;
  clearTimeout(scanTimer);
  button.disabled = true;
  const refreshButton = byId("refresh-run");
  refreshButton.disabled = true;
  try {
    const response = await request("/api/scan", { method: "POST" }, current);
    if (![202, 409].includes(response.status)) {
      throw new Error("شروع بررسی ممکن نیست. تنظیمات منبع درخواست‌ها را بررسی کنید.");
    }
    await watchScan(await response.json(), current, version);
  } catch (error) {
    if (current === session) button.disabled = false;
    showError(error, current);
  } finally {
    refreshButton.disabled = false;
  }
});

for (const [value, label] of Object.entries(statuses)) {
  filters.elements.status.add(new Option(label, value));
}
byId("clear-filters").addEventListener("click", () => {
  clearTimeout(filterTimer);
  filters.reset();
  byId("filter-name").focus();
  const current = session;
  loadList(current).catch((error) => showError(error, current));
});
filters.addEventListener("submit", (event) => event.preventDefault());
filters.addEventListener("input", () => {
  clearTimeout(filterTimer);
  const current = session;
  filterTimer = setTimeout(() => loadList(current).catch((error) => showError(error, current)), 150);
});

byId("login").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("button");
  const current = { token: byId("token").value.trim(), controller: new AbortController() };
  session = current;
  button.disabled = true;
  byId("login-error").textContent = "";
  try {
    const stats = await json("/api/dashboard", current);
    await refresh(current, stats);
    if (current !== session) return;
    byId("gate").hidden = true;
    byId("workspace").hidden = false;
    byId("logout").hidden = false;
    byId("token").value = "";
    byId("page-title").focus();
    notice("");
    await refreshScan(current, false);
  } catch (error) {
    if (current === session) {
      if (byId("workspace").hidden) signOut(error.message);
      else showError(error, current);
    }
  } finally {
    button.disabled = false;
  }
});
byId("logout").addEventListener("click", () => signOut());
byId("export").addEventListener("click", (event) => download("/api/export", "report.xlsx", event.currentTarget));
