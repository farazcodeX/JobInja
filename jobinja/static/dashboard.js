"use strict";

const byId = (id) => document.getElementById(id);
const filters = byId("filters");
const rows = byId("applicant-rows");
const details = byId("details");
const numbers = new Intl.NumberFormat("fa-IR");
const demoMode = document.body.dataset.demoMode === "true";
const dates = new Intl.DateTimeFormat("fa-IR", { dateStyle: "medium", timeZone: "Asia/Tehran" });
const statuses = {
  discovered: "ثبت‌شده", downloaded: "دانلودشده", extracted: "متن استخراج شد",
  evaluated: "ارزیابی‌شده", exported: "صادرشده", needs_review: "نیازمند بازبینی",
  failed: "ناموفق",
};
const reviewStages = {
  new: "جدید",
  reviewing: "در حال بررسی",
  shortlisted: "فهرست نهایی",
  rejected: "رد شده",
  hired: "استخدام‌شده",
  on_hold: "متوقف‌شده",
  needs_hr_review: "نیازمند بازبینی HR",
};
const evaluationLabels = {
  completed: "ارزیابی کامل", pending: "در انتظار ارزیابی",
  failed: "ارزیابی ناموفق", blocked: "نیازمند تنظیمات", invalidated: "ارزیابی نامعتبر شده",
};
const outcomes = {
  met: "دارای شواهد", partial: "شواهد محدود", not_met: "معیار برآورده نشده",
  insufficient_evidence: "شواهد کافی نیست",
};

let session = null;
let listVersion = 0;
const pageState = { offset: 0, limit: 50, total: 0 };
let detailVersion = 0;
let filterTimer;
let scanTimer;
let scanVersion = 0;
let scanPollDelay = 1000;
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

function isolated(tag, text, className, direction = "auto") {
  const node = element(tag, text, className);
  node.dir = direction;
  return node;
}

function tokens(values, direction = "auto") {
  const node = element("p");
  values.filter(Boolean).forEach((value, index) => {
    if (index) node.append(document.createTextNode(" · "));
    node.append(isolated("bdi", value, null, direction));
  });
  return node;
}

function notice(message, error = false) {
  const node = byId("notice");
  node.textContent = message;
  node.classList.toggle("error", error);
  node.setAttribute("role", error ? "alert" : "status");
  node.hidden = !message;
  if (details.open) {
    const feedback = byId("detail-feedback");
    feedback.textContent = message;
    feedback.classList.toggle("error", error);
    feedback.setAttribute("role", error ? "alert" : "status");
    feedback.hidden = !message;
  }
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
  pageState.offset = 0;
  pageState.total = 0;
  byId("previous-page").disabled = true;
  byId("next-page").disabled = true;
  byId("page-label").textContent = "";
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
    headers: { ...(options.headers || {}), Authorization: `Bearer ${current.token}` },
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

function reasonFa(message) {
  if (!message || /[آ-ی]/.test(message)) return message;
  const rules = [
    [/revoked/i,"مجوز ارزیابی لغو شده است."],
    [/expired/i,"اعتبار مجوز پایان یافته است."],
    [/not yet effective/i,"زمان شروع مجوز فرا نرسیده است."],
    [/employer identity/i,"شناسه کارفرما باید تأیید شود."],
    [/verification|sign-in/i,"ابتدا ورود به پنل کارفرما را در مرورگر تأیید کنید."],
    [/registry/i,"فایل مجوزهای منابع انسانی را بررسی کنید."],
    [/rubric|approval/i,"معیارهای این موقعیت و مجوز ارزیابی منابع انسانی را بررسی کنید."],
    [/provider|API_KEY/i,"تنظیمات سرویس ارزیابی و دسترسی آن را بررسی کنید."],
    [/PDF is damaged|DOCX is damaged/i,"فایل آسیب‌دیده، غیرقابل خواندن یا محافظت شده است."],
    [/already exists/i,"این رزومه قبلاً ثبت شده است؛ برای تلاش مجدد به پرونده متقاضی بروید."],
    [/10 MiB/i,"اندازه رزومه باید حداکثر ۱۰ مگابایت باشد."],
    [/resume|download/i,"فایل رزومه و دسترسی به آن را بررسی کنید."],
    [/share/i,"دسترسی به پوشه مشترک گزارش‌ها را بررسی کنید."],
  ];
  return rules.find(([pattern])=>pattern.test(message))?.[1] || "پردازش نیاز به بررسی دارد. تاریخچه اسکن را ببینید.";
}

function badge(status) {
  const node = element("span", reviewStages[status] || statuses[status] || status, "badge");
  node.dataset.status = status;
  return node;
}

function renderRows(items) {
  const count = byId("result-count");
  byId("clear-filters").hidden = !Array.from(new FormData(filters).entries()).some(
    ([name, value]) => name === "sort" ? value !== "date_desc" : Boolean(value)
  );
  count.textContent = `${numbers.format(pageState.total)} درخواست`;
  const pageCount = Math.max(1, Math.ceil(pageState.total / pageState.limit));
  const currentPage = Math.floor(pageState.offset / pageState.limit) + 1;
  byId("previous-page").disabled = pageState.offset <= 0;
  byId("next-page").disabled = pageState.offset + items.length >= pageState.total;
  byId("page-label").textContent = `${numbers.format(currentPage)} از ${numbers.format(pageCount)}`;
  const message = byId("list-message");
  message.textContent = "درخواستی مطابق این فیلترها پیدا نشد.";
  message.hidden = items.length > 0;
  rows.replaceChildren(...items.map((item) => {
    const row = element("tr");
    row.className = "applicant-row";
    const name = element("td");
    name.append(isolated("bdi", item.candidate_name, "candidate-name"));
    name.append(isolated("bdi", item.job_title, "compact-job"));
    name.dataset.label = "متقاضی";
    const job = element("td");
    job.append(isolated("bdi", item.job_title));
    job.dataset.label = "عنوان شغل";
    const score = element("td", displayNumber(item.score));
    score.dataset.label = "امتیاز";
    score.classList.add("score-cell");
    const status = element("td");
    status.dataset.label = "پردازش";
    status.append(badge(item.status));
    if (item.evaluation_status !== "completed") {
      status.append(element("span", evaluationLabels[item.evaluation_status] || "ارزیابی در انتظار بررسی", "resume-flag"));
    }
    const review = element("td");
    review.dataset.label = "مرحله استخدام";
    review.append(badge(item.review_stage || "new"));
    const applied = element("td", displayDate(item.applied_at));
    applied.dataset.label = "تاریخ درخواست";
    const action = element("td");
    action.dataset.label = "جزئیات";
    const button = element("button", "مشاهده", "quiet");
    button.type = "button";
    button.setAttribute("aria-label", `جزئیات ${item.candidate_name}، ${item.job_title}`);
    button.addEventListener("click", () => openDetails(item.id));
    action.append(button);
    if (!item.resume_available) action.append(element("span", "فایل موجود نیست", "resume-flag"));
    row.append(name, job, score, status, review, applied, action);
    return row;
  }));
}

function applicationQuery() {
  const query = new URLSearchParams();
  for (const [name, value] of new FormData(filters)) {
    if (value) query.set(name, value);
  }
  query.set("limit", String(pageState.limit));
  query.set("offset", String(pageState.offset));
  return query;
}

async function loadList(current = session, initialListing = null, initialQuery = null) {
  const version = ++listVersion;
  const query = applicationQuery();
  const region = rows.closest(".table-wrap");
  const message = byId("list-message");
  region.setAttribute("aria-busy", "true");
  message.textContent = "در حال بارگذاری…";
  message.hidden = false;
  try {
    const listing = initialListing && initialQuery === query.toString()
      ? initialListing : await json(`/api/applications?${query}`, current);
    if (version === listVersion && current === session) {
      pageState.total = listing.total;
      renderRows(listing.applications);
    }
  } catch (error) {
    if (version === listVersion && current === session) {
      message.textContent = "دریافت فهرست ناموفق بود. فیلترها را تغییر دهید یا دوباره تلاش کنید.";
      message.hidden = false;
      throw error;
    }
  } finally {
    if (version === listVersion && current === session) region.setAttribute("aria-busy", "false");
  }
}

function showMetrics(stats) {
  byId("posting-count").textContent = stats.posting_count == null ? "" : displayNumber(stats.posting_count) + " موقعیت شغلی";
  for (const [id, key] of Object.entries({
    total: "total_applications", new: "new_applications", analyzed: "analyzed_applications",
    pending: "pending_applications", average: "average_score",
  })) byId(id).textContent = displayNumber(stats[key]);
  const host = byId("overview-pipeline");
  host.replaceChildren();
  for (const [stage, label] of Object.entries(reviewStages)) {
    const button = element("button", "", "pipeline-stage");
    button.type = "button";
    button.setAttribute("aria-label", `${label}، ${displayNumber(stats.review_stages?.[stage] || 0)} متقاضی`);
    button.append(element("strong", label));
    button.append(element("b", displayNumber(stats.review_stages?.[stage] || 0)));
    button.addEventListener("click", () => {
      filters.reset();
      filters.elements.review_stage.value = stage;
      pageState.offset = 0;
      activatePage("applicants");
      loadList(session).catch((error) => showError(error));
    });
    host.append(button);
  }
}

async function refresh(current, initialStats) {
  const listQuery = applicationQuery();
  const [stats, listing, workbook] = await Promise.all([
    initialStats || json("/api/dashboard", current),
    json(`/api/applications?${listQuery}`, current),
    request("/api/export", { method: "HEAD" }, current),
  ]);
  if (current !== session) return;
  showMetrics(stats);
  const jobs = filters.elements.posting_key;
  const previous = jobs.value;
  const choices = Object.entries(listing.posting_choices || {});
  jobs.replaceChildren(new Option("همه موقعیت‌ها", ""), ...choices.map(
    ([key, title]) => new Option(title + " · " + key.slice(0,8), key)
  ));
  if (choices.some(([key]) => key === previous)) jobs.value = previous;
  const stageFilter = filters.elements.review_stage;
  const previousStage = stageFilter.value;
  stageFilter.replaceChildren(new Option("همه مراحل", ""), ...Object.entries(reviewStages).map(
    ([value, label]) => new Option(label, value),
  ));
  if (reviewStages[previousStage]) stageFilter.value = previousStage;
  byId("export").disabled = !workbook.ok;
  await loadList(current, listing, listQuery.toString());
}

function addDetail(body, label, content) {
  const section = element("section");
  section.append(element("h3", label));
  section.append(typeof content === "string" ? element("p", content) : content);
  body.append(section);
}

function workflowEditor(item, current) {
  const editor = element("div", "", "workflow-editor");
  const stageLabel = element("label", "مرحله استخدام");
  const stage = document.createElement("select");
  stage.name = "review_stage";
  stage.setAttribute("aria-label", "مرحله استخدام متقاضی");
  for (const [value, label] of Object.entries(reviewStages)) {
    stage.add(new Option(label, value));
  }
  stage.value = item.review_stage || "new";
  stageLabel.append(stage);
  const noteLabel = element("label", "یادداشت داخلی HR (اختیاری)");
  const note = document.createElement("textarea");
  note.dir = "auto";
  note.maxLength = 500;
  note.value = item.workflow_note || "";
  note.placeholder = "یادداشت کوتاه برای پیگیری این متقاضی";
  noteLabel.append(note);
  const save = element("button", "ذخیره مرحله استخدام", "primary");
  save.type = "button";
  save.addEventListener("click", async () => {
    save.disabled = true;
    try {
      const response = await request(`/api/applications/${encodeURIComponent(item.id)}/workflow`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stage: stage.value, note: note.value }),
      }, current);
      if (!response.ok) {
        const failure = await response.json().catch(() => ({}));
        throw new Error(failure.error || "ذخیره مرحله استخدام ناموفق بود.");
      }
      notice("مرحله استخدام و یادداشت داخلی ذخیره شد.");
      await Promise.all([refresh(current), loadPipeline(current), loadJobs(current)]);
      if (current === session && details.open) openDetails(item.id);
    } catch (error) {
      showError(error, current);
    } finally {
      save.disabled = false;
    }
  });
  editor.append(stageLabel, noteLabel, save);
  return editor;
}

function restoreDialogFocus(opener) {
  if (opener?.isConnected && !opener.closest("[hidden]")) opener.focus();
  else document.querySelector(".app-page:not([hidden]) h1")?.focus({ preventScroll: true });
}

function showDetails() {
  if (details.open) return;
  const opener = document.activeElement;
  const feedback = byId("detail-feedback");
  feedback.textContent = "";
  feedback.hidden = true;
  details.addEventListener("close", () => restoreDialogFocus(opener), { once: true });
  details.showModal();
}

async function openDetails(id) {
  const current = session;
  const version = ++detailVersion;
  const body = byId("detail-body");
  byId("detail-title").textContent = "جزئیات درخواست";
  body.replaceChildren(element("p", "در حال دریافت اطلاعات…"));
  showDetails();
  try {
    const item = await json(`/api/applications/${encodeURIComponent(id)}`, current);
    if (!details.open || version !== detailVersion || current !== session) return;
    byId("detail-title").textContent = item.candidate_name;
    const meta = element("div", "", "detail-note");
    meta.append(isolated("strong", item.job_title), badge(item.status));
    if (item.score != null) meta.append(element("span", `امتیاز ${displayNumber(item.score)} از ۱۰۰`));
    if (item.applied_at) meta.append(element("span", displayDate(item.applied_at)));
    body.replaceChildren(meta);
    addDetail(body, "مدیریت مرحله استخدام", workflowEditor(item, current));
    if (item.workflow_history?.length) {
      const history=element("details");
      history.append(element("summary","سوابق تغییرات"));
      for (const step of item.workflow_history) history.append(element("p",
        [reviewStages[step.stage],step.updated_at && runTime.format(new Date(step.updated_at)),step.note].filter(Boolean).join(" · ")));
      body.append(history);
    }
    addDetail(body, "شناسه‌های منبع", tokens([item.employer_id, item.job_id, item.source_application_id], "ltr"));
    if (item.resume_metadata) {
      const { filename, file_type, size_bytes, archived_at, page_count } = item.resume_metadata;
      addDetail(body, "فایل بایگانی‌شده", tokens([
        filename, file_type, `${displayNumber(size_bytes)} بایت`,
        page_count != null ? `${displayNumber(page_count)} صفحه` : "",
        runTime.format(new Date(archived_at)),
      ]));
    }
    if (item.extracted_characters) addDetail(body, "متن استخراج‌شده", `${displayNumber(item.extracted_characters)} نویسه`);
    if (item.retry_available) {
      const retry=element("button","تلاش مجدد پردازش");
      retry.type="button"; retry.onclick=async()=>{
        retry.disabled=true;
        try {
          const response=await request(`/api/applications/${encodeURIComponent(id)}/retry`,{method:"POST"});
          if (!response.ok) throw new Error(reasonFa((await response.json()).error));
          await refresh(current);
          await openDetails(id);
        } catch(error) { showError(error,current); }
        finally { retry.disabled=false; }
      }; body.append(retry);
    }
    addDetail(body, "شرح شغل", item.job_description || "شرح شغل هنوز ثبت نشده است.");
    const approval = item.rubric_approval;
    if (approval) {
      addDetail(body, "وضعیت تأیید HR", [
        `Rubric ${approval.version}`,
        approval.approval_status === "approved" ? "تأیید معتبر"
          : approval.approval_status === "not_used_in_demo" ? "Rubric نمایشی — بدون تأیید HR"
            : "ارزیابی مسدود",
        approval.approved_by ? `تأییدکننده: ${approval.approved_by}` : "",
        approval.expires_at ? `انقضا: ${displayDate(approval.expires_at)}` : "",
        reasonFa(approval.approval_reason) || "",
      ].filter(Boolean).join(" · "));
    }
    const evaluation = item.evaluation;
    if (evaluation) {
      addDetail(body, "مشخصات ارزیابی", [
        `Rubric ${evaluation.rubric_version}`, evaluation.provider, evaluation.model,
      ].filter(Boolean).join(" · "));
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
      for (const [label, items] of [["نقاط قوت مستند", item.strengths], ["موارد نیازمند بهبود", item.weaknesses]]) {
        if (items?.length) addDetail(body, label, items.map(c => c.requirement || c.criterion_id).join("، "));
      }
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
      if (item.evaluation_reason) explanation.append(element("p", reasonFa(item.evaluation_reason)));
      addDetail(body, "ارزیابی", explanation);
    }
    if (item.issue) addDetail(body, "نیاز به پیگیری", reasonFa(item.issue.reason));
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
  if (run.error && run.status !== "verification_required") meta.push(reasonFa(run.error));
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
    await loadScans(current);
    return;
  }
  scanTimer = setTimeout(async () => {
    try {
      const status = await json(`/api/scan/status?run_id=${encodeURIComponent(run.run_id)}`, current);
      if (status.status === "running") scanPollDelay = Math.min(5000, Math.round(scanPollDelay * 1.5));
      await watchScan(status, current, version);
    } catch (error) {
      if (version === scanVersion) {
        if (current === session) button.disabled = false;
        showError(error, current);
      }
    }
  }, scanPollDelay);
}

async function refreshScan(current, refreshRecords = true) {
  const previous = scanVersion;
  const run = await json("/api/scan/status", current);
  if (previous !== scanVersion || current !== session) return;
  const version = ++scanVersion;
  scanPollDelay = 1000;
  clearTimeout(scanTimer);
  if (run.status !== "running") {
    showRun(run);
    byId("scan").disabled = false;
    notice(scanMessages[run.status] || "", ["failed", "busy", "partial", "verification_required"].includes(run.status));
  } else {
    await watchScan(run, current, version);
  }
  if (refreshRecords) {
    await refresh(current);
    await loadScans(current);
  }
}


const pageTitles = {
  overview: "نمای کلی", applicants: "متقاضیان", jobs: "موقعیت‌های شغلی",
  pipeline: "مسیر استخدام", scans: "اجرای اسکن‌ها",
  evaluations: "ارزیابی و Rubric", reports: "گزارش‌ها", system: "وضعیت سیستم",
};
const scanStateLabels = {
  running: "در حال اجرا", completed: "موفق", partial: "ناتمام",
  verification_required: "نیازمند تأیید", failed: "ناموفق", busy: "در انتظار",
};
const systemLabels = {
  available: "فعال", configured: "پیکربندی‌شده", not_configured: "تنظیم نشده",
  not_created: "هنوز ایجاد نشده", unavailable: "در دسترس نیست", blocked: "مسدود",
  not_used_in_demo: "در حالت نمایشی استفاده نمی‌شود",
  requires_verification: "نیازمند تأیید",
  degraded: "دارای اختلال",
};

function activatePage(name, options = {}) {
  if (!pageTitles[name]) return;
  if (options.history !== false && location.hash !== `#${name}`) {
    history.pushState({ page: name }, "", `#${name}`);
  }
  document.querySelectorAll(".app-page").forEach((page) => {
    page.hidden = page.id !== `page-${name}`;
  });
  document.querySelectorAll(".nav-item").forEach((button) => {
    const active = button.dataset.page === name;
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  const title = document.querySelector(`#page-${name} h1`);
  if (title) {
    window.scrollTo(0, 0);
    title.focus({ preventScroll: true });
    const nav = document.querySelector(".nav-item.active");
    if (nav && nav.parentElement.scrollWidth > nav.parentElement.clientWidth) {
      nav.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  }
  const current = session;
  const loaders = {
    jobs: loadJobs, pipeline: loadPipeline, scans: loadScans,
    evaluations: loadEvaluations, reports: loadReports, system: loadSystem,
  };
  if (loaders[name]) loaders[name](current).catch((error) => showError(error, current));
}

function recordItem(title, description, state, action) {
  const item = element("div", "", "record-item");
  const main = element("div", "", "record-main");
  main.append(isolated("strong", title));
  if (description) main.append(element("small", description));
  const meta = element("div", "", "record-meta");
  if (state) {
    const status = element("span", state.label, "badge");
    status.dataset.status = state.value;
    meta.append(status);
  }
  if (action) {
    if (!action.hasAttribute("aria-label") && action.textContent === "جزئیات") {
      action.setAttribute("aria-label", `جزئیات ${title}`);
    }
    meta.append(action);
  }
  item.append(main, meta);
  return item;
}

function control(label, click) {
  const button = element("button",label,"quiet");
  button.type="button";
  button.addEventListener("click",click);
  return button;
}
function filterJobs() {
  const query = byId("job-search").value.trim().toLowerCase();
  const cards = [...byId("job-list").querySelectorAll("[data-search]")];
  for (const card of cards) card.hidden = !card.dataset.search.includes(query);
  if (cards.length) {
    const matches=cards.filter(c=>!c.hidden).length;
    byId("jobs-count").textContent = matches ? displayNumber(matches)+" موقعیت" : "موقعیتی پیدا نشد";
  }
}
byId("job-search").addEventListener("input",filterJobs);
function showErrorLocal(error) { showError(error); }
async function mutate(path,method,data) {
  const upload = data instanceof FormData;
  const r = await request(path, {method, headers:upload?{}:{"Content-Type":"application/json"},body:upload?data:JSON.stringify(data)});
  if (!r.ok) {
    const result=await r.json().catch(()=>({}));
    throw new Error(result.error ? reasonFa(result.error) : "اطلاعات و اندازه فایل را بررسی کنید.");
  }
  byId("job-search").value="";
  await Promise.all([loadJobs(),refresh(session)]);
}
function manage(title, fields, save) {
  const dialog=byId("manage"), form=byId("manager"), host=byId("fields");
  byId("manage-heading").textContent=title;
  byId("manage-error").textContent="";
  host.replaceChildren();
  for (const [name,text,type="text",value=""] of fields) {
    const label=element("label",text), input=element(type==="textarea"?"textarea":"input");
    if(type!=="textarea") input.type=type; input.name=name; input.required=name!=="description";
    if (type === "text" || type === "textarea") input.dir = "auto";
    if (type==="number") { input.min=1; input.max=100; }
    if (type==="file") input.accept=".pdf,.docx";
    else input.value=value || "";
    input.maxLength=(name==="description"||name==="criteria")?4000:name==="name"?150:200;
    label.append(input);host.append(label);
  }
  form.onsubmit=async e=>{
    e.preventDefault();
    const button=form.querySelector("[type=submit]");
    button.disabled=true;
    try {
      if (await save(new FormData(form)) !== false) dialog.close();
    } catch(error) { byId("manage-error").textContent=error.message; }
    finally {button.disabled=false;}
  };
  const opener = document.activeElement;
  dialog.onclose=()=>{host.replaceChildren();form.onsubmit=null;restoreDialogFocus(opener);};
  byId("cancel-manage").onclick=()=>dialog.close();
  dialog.showModal();
}
function editJob(job) {
  manage(job?"ویرایش موقعیت داخلی":"موقعیت شغلی جدید",[
    ["job_title","عنوان موقعیت","text",job?.job_title],["description","شرح موقعیت","textarea",job?.description]
  ], form=>mutate("/api/jobs"+(job?"/"+job.posting_key:""), job?"PATCH":"POST",Object.fromEntries(form)));
}
byId("new-job").addEventListener("click",()=>editJob());

const collectionVersions = new WeakMap();
async function collectionRequest(hosts, current, fetchResult) {
  const key = hosts[0];
  const version = (collectionVersions.get(key) || 0) + 1;
  collectionVersions.set(key, version);
  const isCurrent = () => current === session && collectionVersions.get(key) === version;
  for (const host of hosts) {
    host.setAttribute("aria-busy", "true");
    const status = element("p", "در حال بارگذاری…", "muted");
    status.setAttribute("role", "status");
    host.replaceChildren(status);
  }
  try {
    const result = await fetchResult();
    if (!isCurrent()) return null;
    if (key.dataset.loadFailed === "true") {
      delete key.dataset.loadFailed;
      if (byId("notice").textContent === "دریافت اطلاعات ناموفق بود. دوباره تلاش کنید.") notice("");
    }
    return result;
  } catch (error) {
    if (!isCurrent()) return null;
    key.dataset.loadFailed = "true";
    for (const host of hosts) {
      const status = element("p", "دریافت اطلاعات ناموفق بود. دوباره تلاش کنید.", "error");
      status.setAttribute("role", "alert");
      host.replaceChildren(status);
    }
    throw error;
  } finally {
    if (isCurrent()) hosts.forEach(host => host.setAttribute("aria-busy", "false"));
  }
}

async function loadJobs(current = session) {
  const host = byId("job-list");
  byId("jobs-count").textContent = "";
  const result = await collectionRequest([host], current, () => json("/api/jobs", current));
  if (!result) return;
  host.replaceChildren();
  byId("jobs-count").textContent = `${displayNumber(result.total)} موقعیت`;
  if (!result.jobs.length) {
    host.append(element("p", "هنوز موقعیت شغلی‌ای از منبع مجاز دریافت نشده است.", "muted"));
    return;
  }
  for (const job of result.jobs) {
    const action = element("button", "مشاهده متقاضیان", "quiet");
    action.type = "button";
    action.addEventListener("click", () => {
      filters.reset();
      const select = filters.elements.posting_key;
      if (![...select.options].some(o => o.value === job.posting_key)) {
        select.add(new Option(job.job_title, job.posting_key));
      }
      select.value = job.posting_key;
      filters.elements.review_stage.value = "";
      pageState.offset = 0;
      activatePage("applicants");
      loadList(current).catch((error) => showError(error, current));
    });
    const description = [
      `${displayNumber(job.applicant_count)} متقاضی`,
      job.latest_application_at ? `آخرین درخواست: ${displayDate(job.latest_application_at)}` : "تاریخ درخواست ثبت نشده",
      job.description || "شرح موقعیت در داده منبع موجود نیست.",
    ].join(" · ");
    const card = recordItem(
      job.job_title, description + " · " + job.job_id + " · " + (job.posting_key || "").slice(0,8),
      { value: job.posting_status, label: job.archived ? "بایگانی داخلی" :
        job.local ? "داخلی · فعال" : "وضعیت آگهی از منبع دریافت نشده" }, action,
    );
    const controls = element("div", "", "job-actions");
    const path = "/api/jobs/" + job.posting_key;
    const change = data => mutate(path, "PATCH", data).catch(showErrorLocal);
    controls.append(control("ویرایش", () => editJob(job)), control(job.archived ? "بازگشایی" : "بایگانی", () => {
      if (job.archived || confirm("این موقعیت در پنل داخلی بایگانی شود؟")) change({archived: !job.archived});
    }));
    if (job.local && !job.archived && !demoMode && !job.rubric_configured) controls.append(control("تنظیم معیارهای ارزیابی", () => {
      manage("معیارهای موقعیت · نیازمند تأیید جداگانه HR",[["token","رمز مسئول تأیید","password"],
        ["version","نسخه معیارها","text","v1"],["criteria","هر خط: وزن | معیار (مجموع وزن‌ها ۱۰۰)","textarea"]],async form=>{
        const criteria=form.get("criteria").trim().split(/\n/).map((line,i)=>{
          const [weight,...parts]=line.split("|");
          return {id:`criterion-${i+1}`,weight:Number(weight.trim()),requirement:parts.join("|").trim()};
        });
        const response=await request(path+"/rubric",{method:"POST",headers:{"Content-Type":"application/json","X-HR-Token":form.get("token")},body:JSON.stringify({version:form.get("version"),criteria})});
        if(!response.ok) throw new Error("شناسه کارفرما، رمز مسئول، شرح موقعیت و مجموع وزن‌ها را بررسی کنید.");
        await loadJobs(); await refresh(session);
      });
    }));
    if (job.local && !job.archived && !demoMode) controls.append(control("ثبت متقاضی", () =>
      manage("ثبت متقاضی · " + job.job_title, [["name","نام متقاضی"],["resume","رزومه PDF یا DOCX","file"]],
        form => mutate(path+"/applicants","POST",form))));
    if (job.local && !job.applicant_count) controls.append(control("حذف", () => {
      if (confirm("این موقعیت بدون متقاضی حذف شود؟")) mutate(path,"DELETE",{}).catch(showErrorLocal);
    }));
    card.querySelector(".record-main").append(controls);
    card.dataset.search = [job.job_title, job.job_id, job.posting_key].join(" ").toLowerCase();
    host.append(card);
  }
  filterJobs();
}

async function loadPipeline(current = session) {
  const summary = byId("pipeline-summary");
  const host = byId("pipeline-list");
  const result = await collectionRequest([summary, host], current, () => json("/api/pipeline", current));
  if (!result) return;
  summary.replaceChildren();
  host.replaceChildren();
  if (!result.total) {
    summary.append(element("p", "برای ساخت مسیر استخدام، ابتدا درخواست‌های مجاز را وارد کنید.", "muted"));
    host.append(element("p", "متقاضی‌ای برای نمایش وجود ندارد.", "muted"));
    return;
  }
  for (const group of result.stages) {
    const button = element("button", "", "pipeline-stage");
    button.type = "button";
    button.setAttribute("aria-label", `${reviewStages[group.stage]}، ${displayNumber(group.count)} متقاضی`);
    button.append(element("strong", reviewStages[group.stage] || group.stage));
    button.append(element("b", displayNumber(group.count)));
    button.append(element("small", "مشاهده متقاضیان"));
    button.addEventListener("click", () => {
      filters.reset();
      filters.elements.review_stage.value = group.stage;
      pageState.offset = 0;
      activatePage("applicants");
      loadList(current).catch((error) => showError(error, current));
    });
    summary.append(button);
  }
  const applications = result.stages.flatMap((group) => group.applications.map((item) => ({
    ...item, review_stage: group.stage,
  })));
  applications.sort((a, b) => (b.applied_at || "").localeCompare(a.applied_at || ""));
  if (!applications.length) {
    host.append(element("p", "متقاضی‌ای برای نمایش وجود ندارد.", "muted"));
    return;
  }
  for (const item of applications) {
    const action = element("button", "جزئیات", "quiet");
    action.type = "button";
    action.addEventListener("click", () => openDetails(item.id));
    host.append(recordItem(
      item.candidate_name,
      `${item.job_title} · وضعیت پردازش: ${statuses[item.status] || item.status}`,
      { value: item.review_stage, label: reviewStages[item.review_stage] || item.review_stage },
      action,
    ));
  }
}

async function openScanDetails(runId) {
  const current = session;
  const version = ++detailVersion;
  const body = byId("detail-body");
  byId("detail-title").textContent = "جزئیات اجرای اسکن";
  body.replaceChildren(element("p", "در حال دریافت اطلاعات…", "muted"));
  showDetails();
  try {
    const run = await json(`/api/scans/${encodeURIComponent(runId)}`, current);
    if (!details.open || version !== detailVersion || current !== session) return;
    body.replaceChildren();
    addDetail(body, "شناسه اجرا", tokens([run.run_id || "—"], "ltr"));
    addDetail(body, "وضعیت", scanStateLabels[run.status] || run.status || "نامشخص");
    addDetail(body, "نوع داده", run.source === "demo" ? "داده آزمایشی" : run.source === "real" ? "داده عملیاتی" : "اجرای قدیمی با منبع نامشخص");
    addDetail(body, "شروع", run.started_at ? runTime.format(new Date(run.started_at)) : "—");
    addDetail(body, "پایان", run.finished_at ? runTime.format(new Date(run.finished_at)) : "—");
    if (run.resumed_from) addDetail(body, "ادامه از اجرای قبلی", run.resumed_from);
    if (run.applications_with_issues != null) {
      addDetail(body, "درخواست‌های نیازمند پیگیری", displayNumber(run.applications_with_issues));
    }
    if (run.reason_code) addDetail(body, "کد نتیجه", run.reason_code);
    if (run.collection_counts) {
      const counts = element("ul");
      const labels = {
        discovered: "کشف‌شده", downloaded: "دانلودشده", reused: "بازیابی‌شده",
        skipped: "ردشده", failed: "ناموفق", evaluated: "ارزیابی‌شده",
      };
      for (const [key, value] of Object.entries(run.collection_counts)) {
        const item = element("li", `${labels[key] || key}: ${displayNumber(value)}`);
        counts.append(item);
      }
      addDetail(body, "خلاصه پردازش", counts);
    }
    if (run.error) addDetail(body, "توضیحات خطا یا پیگیری", reasonFa(run.error));
  } catch (error) {
    if (current === session && version === detailVersion && details.open) {
      body.replaceChildren(element("p", error.message, "error"));
    }
  }
}

async function loadScans(current = session) {
  const host = byId("scan-history");
  const result = await collectionRequest([host], current, () => json("/api/scans", current));
  if (!result) return;
  host.replaceChildren();
  if (!result.scans.length) {
    host.append(element("p", "هنوز سابقه‌ای برای اسکن ثبت نشده است.", "muted"));
    return;
  }
  for (const run of result.scans) {
    const timestamp = run.finished_at || run.started_at;
    const details = [
      timestamp ? runTime.format(new Date(timestamp)) : "",
      run.run_id ? `شناسه اجرا: ${run.run_id.slice(0, 10)}` : "",
      run.applications_with_issues != null ? `${displayNumber(run.applications_with_issues)} مورد نیازمند پیگیری` : "",
      reasonFa(run.error) || "",
    ].filter(Boolean).join(" · ");
    const action = element("button", "جزئیات", "quiet");
    action.type = "button";
    action.setAttribute("aria-label", `جزئیات اجرای اسکن ${run.run_id || ""}`);
    action.addEventListener("click", () => openScanDetails(run.run_id));
    host.append(recordItem(
      scanStateLabels[run.status] || run.status, details,
      { value: run.status, label: scanStateLabels[run.status] || "نامشخص" },
      action,
    ));
  }
}

async function loadEvaluations(current = session) {
  const host = byId("evaluation-list");
  const rubrics = byId("rubric-list");
  const data = await collectionRequest([host, rubrics], current, () => Promise.all([
    json("/api/evaluations", current), json("/api/rubric", current),
  ]));
  if (!data) return;
  const [result, rubricResult] = data;
  host.replaceChildren();
  if (!result.evaluations.length) host.append(element("p", "درخواستی برای ارزیابی وجود ندارد.", "muted"));
  for (const item of result.evaluations) {
    const action = element("button", "جزئیات", "quiet");
    action.type = "button";
    action.addEventListener("click", () => openDetails(item.id));
    const label = evaluationLabels[item.evaluation_status] || item.evaluation_status;
    const description = [
      item.job_title, item.rubric_version ? `Rubric ${item.rubric_version}` : "",
      reasonFa(item.evaluation_reason) || "",
    ].filter(Boolean).join(" · ");
    host.append(recordItem(
      item.candidate_name, description,
      { value: item.evaluation_status, label: item.score == null ? label : `${displayNumber(item.score)} / ۱۰۰` },
      action,
    ));
  }
  rubrics.replaceChildren();
  if (!rubricResult.rubrics.length) {
    rubrics.append(element("p", "Rubric شغلی در تنظیمات فعلی پیدا نشد. ارزیابی رسمی تا ثبت Rubric و تأیید HR مسدود می‌ماند.", "muted"));
  }
  for (const item of rubricResult.rubrics) {
    const desc = [
      `نسخه ${item.version}`, `اثر انگشت ${item.fingerprint.slice(0, 12)}…`,
      item.approved_by ? `تأییدکننده: ${item.approved_by}` : "",
      item.expires_at ? `انقضا: ${displayDate(item.expires_at)}` : "",
      reasonFa(item.approval_reason) || "",
    ].filter(Boolean).join(" · ");
    const card = recordItem(
      item.description, [desc, item.employer_id, item.job_id, item.provider, item.model,
        item.approved_at && displayDate(item.approved_at), item.revoked_at && "لغو شده"].filter(Boolean).join(" · "),
      { value: item.approval_status, label: item.approval_status === "approved"
        ? "تأیید معتبر" : item.approval_status === "not_used_in_demo"
          ? "فقط داده نمایشی" : "مسدود" },
    );
    const info = element("details");
    info.append(element("summary", "معیارها و شناسه کامل"),element("p",item.fingerprint));
    for (const c of item.criteria || []) info.append(element("p", c.requirement+" · "+displayNumber(c.weight)));
    card.querySelector(".record-main").append(info);
    if (!demoMode && item.can_manage) {
      card.querySelector(".record-main").append(control("نسخه جدید معیارها", () => {
        const fields=[["token","رمز مسئول تأیید","password"],["version","نسخه جدید"]];
        item.criteria.forEach((c,i)=>{
          fields.push(["criterion"+i,"معیار "+displayNumber(i+1),"text",c.requirement],
            ["weight"+i,"وزن از ۱۰۰","number",c.weight]);
        });
        manage("ویرایش معیارها · مجموع وزن‌ها ۱۰۰",fields,async form=>{
          const criteria=item.criteria.map((c,i)=>({id:c.id,requirement:form.get("criterion"+i),weight:Number(form.get("weight"+i))}));
          if(!confirm("نسخه جدید به تأیید جداگانه نیاز دارد. ذخیره شود؟")) return false;
          const response=await request("/api/rubric/decision",{method:"POST",
            headers:{"Content-Type":"application/json","X-HR-Token":form.get("token")},
            body:JSON.stringify({...item,criteria,action:"revise",next_version:form.get("version")})});
          if(!response.ok) throw new Error("رمز، نسخه جدید و مجموع وزن‌ها را بررسی کنید.");
          await Promise.all([loadEvaluations(),refresh(session)]);
        });
      }));
      const revoke = item.approval_status === "approved";
      card.querySelector(".record-main").append(control(revoke ? "لغو تأیید" : "تأیید ارزیابی بیرونی", () => {
        const fields = [["token","رمز جداگانه مسئول تأیید","password"]];
        if (!revoke) fields.push(["approved_by","نام تأییدکننده"],["expires","پایان اعتبار","datetime-local"]);
        manage(revoke ? "لغو تأیید ارزیابی" : "اجازه ارسال رزومه به " + item.provider + " / " + item.model, fields, async form => {
          const payload = {action:revoke?"revoke":"approve",authorize_external:!revoke};
          for (const k of ["job_id","employer_id","version","fingerprint","provider","model"]) payload[k]=item[k];
          if (!revoke) {
            payload.approved_by=form.get("approved_by");
            payload.expires_at=new Date(form.get("expires")).toISOString();
          }
          if (!confirm(revoke ? "مجوز لغو شود؟" : "ارسال اطلاعات رزومه برای ارزیابی بیرونی را تأیید می‌کنید؟")) return false;
          const response=await request("/api/rubric/decision",{method:"POST",headers:{"Content-Type":"application/json","X-HR-Token":form.get("token")},body:JSON.stringify(payload)});
          if (!response.ok) throw new Error("مجوز، تاریخ اعتبار و رمز مسئول تأیید را بررسی کنید.");
          await Promise.all([loadEvaluations(),refresh(session)]);
        });
      }));
    }
    rubrics.append(card);
  }
}

async function loadReports(current = session) {
  const host = byId("report-list");
  const result = await collectionRequest([host], current, () => json("/api/reports", current));
  if (!result) return;
  host.replaceChildren();
  if (!result.reports.length) {
    host.append(element("p", "گزارشی آماده نیست. پس از ثبت درخواست‌ها می‌توانید فایل اکسل بسازید.", "muted"));
    return;
  }
  for (const report of result.reports) {
    const action = element("button", "دریافت فایل", "secondary");
    action.type = "button";
    action.addEventListener("click", () => download(report.download_url, report.name, action));
    const bundle = control("اکسل همراه رزومه‌ها", () => download("/api/export/bundle","applications.zip",bundle));
    host.append(recordItem(
      report.name,
      `${displayNumber(Math.round(report.size_bytes / 1024))} کیلوبایت · ${runTime.format(new Date(report.created_at))}`,
      { value: "completed", label: "آماده" }, action,
    ), bundle);
  }
}

async function loadSystem(current = session) {
  const host = byId("system-grid");
  const result = await collectionRequest([host], current, () => json("/api/system/health", current));
  if (!result) return;
  {
    host.replaceChildren();
    const labels = {
      flask: "Flask API", storage: "فضای ذخیره‌سازی", cv_archive: "بایگانی رزومه",
      evaluation_provider: "ارائه‌دهنده ارزیابی", hr_rubric: "Rubric و تأیید HR",
      browser_contract: "قرارداد مرورگر کارفرما", browser_runtime: "مرورگر Chromium",
      employer_session: "نشست کارفرما", backup_destination: "مقصد پشتیبان‌گیری",
      n8n: "اتصال n8n", hr_share: "پوشه مشترک HR",
    };
    const descriptions = {
      flask: "این صفحه از سرور Flask پاسخ دریافت کرده است.",
      storage: "آزمون نوشتن موقت و همگام‌سازی فضای داده.",
      cv_archive: "وضعیت دسترسی به پوشه خصوصی رزومه‌ها.",
      evaluation_provider: "کلید و مدل تنظیم شده‌اند؛ اتصال زنده در این صفحه آزمایش نمی‌شود.",
      hr_rubric: "اعتبار نسخه Rubric و تأیید فعال HR بررسی شده است.",
      browser_contract: "فایل قرارداد محلی اعتبارسنجی شده؛ دسترسی زنده پنل بررسی نشده است.",
      browser_runtime: "مسیر اجرایی یا کانال مرورگر تنظیم شده؛ اجرای مرورگر تأیید نشده است.",
      employer_session: "پروفایل مرورگر موجود است؛ احراز هویت پنل نیازمند بررسی است.",
      backup_destination: "آزمون دسترسی نوشتن به مقصد خصوصی پشتیبان‌گیری.",
      n8n: "نشانی امن تنظیم شده؛ اتصال و احراز هویت زنده بررسی نشده است.",
      hr_share: "دسترسی نوشتن سرور بررسی شده؛ باز شدن لینک‌ها در رایانه HR نیازمند تأیید است.",
    };
    for (const [key, service] of Object.entries(result.services || {})) {
      const card = element("div", "", "system-item");
      const text = element("div");
      text.append(element("strong", labels[key] || key));
      text.append(element("small", descriptions[key] || "وضعیت محلی سرویس."));
      if (key === "evaluation_provider" && service.provider) text.append(element("small", [service.provider, service.model].filter(Boolean).join(" / ")));
      const state = element("span", systemLabels[service.status] || service.status, "system-state");
      state.dataset.state = service.status;
      card.append(text, state);
      host.append(card);
    }
  }
}

document.querySelectorAll(".nav-item").forEach((button) => {
  button.addEventListener("click", () => activatePage(button.dataset.page));
});
window.addEventListener("popstate", () => {
  const page = location.hash.slice(1);
  activatePage(pageTitles[page] ? page : "overview", { history: false });
});
document.querySelectorAll("[data-go]").forEach((button) => {
  button.addEventListener("click", () => activatePage(button.dataset.go));
});
document.querySelectorAll('[data-action="scan"]').forEach((button) => {
  button.addEventListener("click", () => byId("scan").click());
});
byId("refresh-scans").addEventListener("click", () => loadScans().catch((error) => showError(error)));
byId("refresh-jobs").addEventListener("click", () => loadJobs().catch((error) => showError(error)));
byId("refresh-pipeline").addEventListener("click", () => loadPipeline().catch((error) => showError(error)));
byId("refresh-reports").addEventListener("click", () => loadReports().catch((error) => showError(error)));
byId("refresh-health").addEventListener("click", () => loadSystem().catch((error) => showError(error)));
byId("generate-report").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const current = session;
  button.disabled = true;
  try {
    const response = await request("/api/reports/generate", { method: "POST" }, current);
    if (!response.ok) throw new Error("ساخت گزارش ناموفق بود. وضعیت داده‌ها را بررسی کنید.");
    await loadReports(current);
    const result = await response.json();
    notice(result.shared ? "گزارش اکسل ساخته و در پوشه مشترک HR منتشر شد." : "گزارش اکسل با وضعیت فعلی تأییدها ساخته شد.");
  } catch (error) {
    showError(error, current);
  } finally {
    button.disabled = false;
  }
});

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
  scanPollDelay = 1000;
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
for (const [value, label] of Object.entries(reviewStages)) {
  filters.elements.review_stage.add(new Option(label, value));
}
byId("clear-filters").addEventListener("click", () => {
  clearTimeout(filterTimer);
  filters.reset();
  pageState.offset = 0;
  byId("filter-name").focus();
  const current = session;
  loadList(current).catch((error) => showError(error, current));
});
filters.addEventListener("submit", (event) => event.preventDefault());
filters.addEventListener("input", () => {
  clearTimeout(filterTimer);
  pageState.offset = 0;
  const current = session;
  filterTimer = setTimeout(() => loadList(current).catch((error) => showError(error, current)), 150);
});

byId("previous-page").addEventListener("click", () => {
  pageState.offset = Math.max(0, pageState.offset - pageState.limit);
  const current = session;
  loadList(current).catch((error) => showError(error, current));
});
byId("next-page").addEventListener("click", () => {
  if (pageState.offset + pageState.limit >= pageState.total) return;
  pageState.offset += pageState.limit;
  const current = session;
  loadList(current).catch((error) => showError(error, current));
});

byId("login").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("button");
  const current = { token: byId("token").value.trim(), controller: new AbortController() };
  session = current;
  button.disabled = true;
  byId("login-error").textContent = "";
  try {
    await initializeWorkspace(current);
    if (current !== session) return;
    byId("logout").hidden = false;
    byId("page-title").focus();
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

async function initializeWorkspace(current) {
  const stats = await json("/api/dashboard", current);
  await refresh(current, stats);
  if (current !== session) return;
  byId("gate").hidden = true;
  byId("workspace").hidden = false;
  byId("logout").hidden = demoMode;
  byId("token").value = "";
  notice("");
  await refreshScan(current, false);
  await loadScans(current);
  const requestedPage = location.hash.slice(1);
  if (pageTitles[requestedPage]) activatePage(requestedPage, { history: false });
}

if (demoMode) {
  session = { token: "loopback-demo-session", controller: new AbortController() };
  initializeWorkspace(session).catch((error) => {
    showError(error, session);
    byId("workspace").hidden = false;
  });
}
