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
let refreshVersion = 0;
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
  byId("ops-probe-result").hidden = true;
  byId("ops-probe-result").replaceChildren();
  byId("system-grid").replaceChildren();
  byId("ops-summary").replaceChildren();
  clearHR();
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
  rows.replaceChildren();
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
    });
    host.append(button);
  }
}

async function refresh(current, initialStats) {
  const version = ++refreshVersion;
  // Never leave previously authorized scores visible while authorization
  // is being rechecked, including when a new request fails.
  ++listVersion;
  rows.replaceChildren();
  byId("average").textContent = displayNumber(null);
  byId("analyzed").textContent = displayNumber(null);
  byId("export").disabled = true;
  const listQuery = applicationQuery();
  const [stats, listing, workbook] = await Promise.all([
    initialStats || json("/api/dashboard", current),
    json(`/api/applications?${listQuery}`, current),
    request("/api/export", { method: "HEAD" }, current),
  ]);
  if (current !== session || version !== refreshVersion) return;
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

function workflowEditor(item, current, reviewMode = false) {
  const editor = element("div", "", "workflow-editor");
  const stageLabel = element("label", "مرحله استخدام");
  const stage = document.createElement("select");
  stage.name = "review_stage";
  stage.setAttribute("aria-label", "مرحله استخدام متقاضی");
  for (const [value, label] of Object.entries(reviewStages)) {
    const option = new Option(label, value);
    option.disabled = ["hired","rejected"].includes(item.review_stage) && !["hired","rejected","reviewing","needs_hr_review"].includes(value);
    stage.add(option);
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
  const stageFeedback=element("p","","error"); stageFeedback.setAttribute("role","alert"); stageFeedback.hidden=true;
  save.type = "button";
  save.addEventListener("click", async () => {
    if (save.disabled) return;
    const version = detailVersion;
    const terminal = ["rejected","hired"].includes(item.review_stage) && stage.value !== item.review_stage;
    if (terminal && !confirm("بازگشایی یا اصلاح تصمیم نهایی را تأیید می‌کنید؟")) return;
    save.disabled = true; stageFeedback.hidden=true;
    try {
      const response = await request(`/api/applications/${encodeURIComponent(item.id)}/workflow`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stage: stage.value, note: note.value, revision: item.workflow_revision, reopen: terminal }),
      }, current);
      if (!response.ok) {
        const failure = await response.json().catch(() => ({}));
        if (response.status === 409) throw new Error("پرونده تغییر کرده است. قبل از ذخیره دوباره، آخرین وضعیت را باز کنید.");
        throw new Error(reasonFa(failure.error) || "ذخیره مرحله استخدام ناموفق بود.");
      }
      if (current !== session) return;
      if (details.open && version === detailVersion) notice("مرحله استخدام و یادداشت داخلی ذخیره شد.");
      await Promise.all([refresh(current), loadPipeline(current), loadJobs(current)]);
      if (current === session && details.open && version === detailVersion) openDetails(item.id, reviewMode);
    } catch (error) {
      if(reviewMode && error.name!=="AbortError" && current===session){stageFeedback.textContent=error.message;stageFeedback.hidden=false;}
      else showError(error,current);
    } finally {
      save.disabled = false;
    }
  });
  const reload = element("button", "دریافت آخرین وضعیت", "quiet");
  reload.type = "button"; reload.onclick = () => openDetails(item.id, reviewMode);
  editor.append(stageLabel, noteLabel, save, reload, stageFeedback);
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

async function openDetails(id, reviewMode = false) {
  const current = session;
  const version = ++detailVersion;
  const body = byId("detail-body");
  byId("detail-title").textContent = "جزئیات درخواست";
  body.replaceChildren(element("p", "در حال دریافت اطلاعات…"));
  showDetails();
  if(reviewMode) details.scrollTop=0;
  try {
    const [item, review] = await Promise.all([
      json(`/api/applications/${encodeURIComponent(id)}`, current),
      reviewMode ? json(`/api/hr/review/${encodeURIComponent(id)}?${hrReviewQuery || hrAppliedQuery}`, current) : null,
    ]);
    if (!details.open || version !== detailVersion || current !== session) return;
    byId("detail-title").textContent = item.candidate_name;
    if(reviewMode) { byId("detail-title").tabIndex=-1; byId("detail-title").focus({preventScroll:true}); }
    const meta = element("div", "", "detail-note");
    meta.append(isolated("strong", item.job_title), badge(item.status));
    if (item.score != null) meta.append(element("span", `امتیاز ${displayNumber(item.score)} از ۱۰۰`));
    if (item.applied_at) meta.append(element("span", displayDate(item.applied_at)));
    body.replaceChildren(meta);
    if (review) {
      if (item.workflow_revision !== review.revision) {
        const reload = element("button","دریافت آخرین وضعیت","primary");
        reload.onclick = () => openDetails(id,true);
        body.append(element("p","پرونده در هنگام دریافت اطلاعات تغییر کرد. دوباره بررسی کنید."),reload);
        return;
      }
      addDetail(body,"جابه‌جایی در صف", hrReviewNavigation(review,id));
      if (item.resume_available && item.resume_url) {
        const cv = element("button","دریافت اصل رزومه","secondary");
        cv.onclick = () => download(item.resume_url,null,cv,body);
        body.append(cv);
      } else body.append(unavailableResume());
      renderHRExtraction(body,review);
    }
    addDetail(body, "مدیریت مرحله استخدام", workflowEditor(item, current, reviewMode));
    if (review) renderHRReview(body,item,review,current);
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
          await openDetails(id, reviewMode);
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
    if (!reviewMode && item.resume_available && item.resume_url) {
      const button = element("button", "دریافت رزومه");
      button.type = "button";
      button.addEventListener("click", () => download(
        item.resume_url, null, button, body,
      ));
      body.append(button);
    } else if (!reviewMode) {
      body.append(unavailableResume());
    }
  } catch (error) {
    if (current === session && version === detailVersion && details.open) {
      body.replaceChildren(element("p", error.message, "error"));
      if (reviewMode) { const retry = element("button","تلاش مجدد","secondary"); retry.onclick=()=>openDetails(id,true); body.append(retry); }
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
  workbench: "میز بررسی منابع انسانی", pipeline: "مسیر استخدام", scans: "اجرای اسکن‌ها",
  evaluations: "ارزیابی و Rubric", reports: "گزارش‌ها", system: "مرکز عملیات",
};
const scanStateLabels = {
  running: "در حال اجرا", completed: "موفق", partial: "ناتمام",
  verification_required: "نیازمند تأیید", failed: "ناموفق", busy: "در انتظار",
};
const opsStates = {
  READY: "آماده", DEGRADED: "دارای اختلال", BLOCKED: "مسدود",
  NOT_CONFIGURED: "تنظیم نشده", DISABLED: "غیرفعال",
  ACTION_REQUIRED: "نیازمند اقدام", NOT_VERIFIED: "تأیید نشده",
};
const opsNames = {
  runtime: "اجرای برنامه و Python", dependencies: "وابستگی‌های اصلی", storage: "فضای خصوصی داده",
  snapshots: "سلامت داده‌های JSON", archive: "بایگانی رزومه", pdf: "استخراج PDF",
  docx: "استخراج DOCX", excel: "تولید اکسل", browser: "Playwright و مرورگر",
  employer: "منبع کارفرما و موقعیت‌ها", session: "نشست کارفرما", provider: "ارائه‌دهنده و مدل AI",
  rubric: "معیارهای ارزیابی و نسخه‌ها", approval: "اعتبار تأیید HR",
  external_authorization: "مجوز پردازش بیرونی", share: "اشتراک گزارش HR",
  n8n: "اتصال n8n", backup: "مقصد پشتیبان", restore: "اعتبار پشتیبان و بازیابی",
};
// Fixed explanations and recovery directions. No raw errors or config values are rendered.
const opsReasons = {
  runtime_supported: "برنامه پاسخ می‌دهد و نسخه هدف Python اجرا شده است.",
  runtime_non_target: "برنامه پاسخ می‌دهد اما نسخه Python با نسخه هدف ۳.۱۳ متفاوت است.",
  runtime_unsupported: "نسخه Python پشتیبانی‌شده نیست.",
  dependencies_match: "تمام نسخه‌های وابستگی‌های اصلی با نسخه‌های تثبیت‌شده مطابقت دارند.",
  dependencies_missing: "یک یا چند وابستگی اصلی نصب نشده است.",
  dependencies_mismatch: "نسخه یک یا چند وابستگی با نسخه تثبیت‌شده متفاوت است.",
  private_accessible: "دسترسی مسیر خصوصی بدون ایجاد فایل بررسی شد؛ نوشتن واقعی تأیید نشده است.",
  storage_near_capacity: "فضای آزاد ذخیره‌سازی کم است؛ پیش از دریافت رزومه‌های بیشتر ظرفیت را بررسی کنید.",
  storage_capacity_exhausted: "فضای آزاد ذخیره‌سازی تمام شده است؛ ثبت جدید ممکن نیست.",
  storage_capacity_unverified: "فضای آزاد ذخیره‌سازی قابل بررسی نبود؛ ظرفیت تأیید نشده است.",
  unsafe_or_unwritable: "مسیر ذخیره‌سازی در دسترس، خصوصی یا قابل نوشتن نیست.",
  new_archive: "بایگانی هنوز ایجاد نشده است؛ اولین ثبت مجاز آن را ایجاد می‌کند.",
  snapshot_valid: "ساختار و محدوده داده‌های JSON موجود بررسی شد؛ فایل‌های هنوز ایجاد نشده به‌عنوان داده تازه در نظر گرفته شدند.",
  snapshot_invalid: "حداقل یک فایل داده یا محدوده کارفرما معتبر یا قابل خواندن نیست.",
  snapshot_limit: "حجم یک فایل از سقف بررسی سریع ۱۶ مگابایت بیشتر است؛ سلامت آن تأیید نشد.",
  document_probe_required: "بسته نصب است؛ آزمون عملی نیازمند بررسی جداگانه در محیط آزمایشی است.",
  document_dependency_missing: "بسته لازم برای آزمون سند نصب نیست.",
  browser_dependency_missing: "بسته Playwright نصب نیست.",
  browser_path_invalid: "مسیر اجرایی یا انتخاب هم‌زمان کانال و فایل مرورگر معتبر نیست.",
  browser_not_selected: "وجود مرورگر پیش‌فرض به‌طور قطعی تأیید نشد.",
  browser_installed_unverified: "فایل اجرایی مرورگر پیدا شد؛ اجرای واقعی هنوز آزموده نشده است.",
  browser_channel_unverified: "کانال مرورگر تنظیم شده؛ نصب و اجرای آن تأیید نشده است.",
  browser_missing: "فایل اجرایی مرورگر پیدا نشد.",
  contract_valid_unverified: "ساختار قرارداد محلی معتبر است؛ دسترسی زنده بررسی نشده است.",
  contract_invalid: "قرارداد یا فایل ورودی مجاز در دسترس یا معتبر نیست.",
  manifest_unverified: "فایل ورودی وجود دارد؛ صحت محتوای آن در فرایند ورود داده بررسی می‌شود.",
  employer_missing: "هویت کارفرما نیاز به تنظیم دارد.",
  manual_only: "منبع مرورگری تنظیم نشده؛ ثبت دستی موقعیت و متقاضی قابل استفاده است.",
  session_unverified: "پروفایل محلی موجود است؛ ورود کارفرما تأیید نشده است.",
  session_missing: "پروفایل مرورگر کارفرما ایجاد یا تنظیم نشده است.",
  session_invalid: "پروفایل مسیر خصوصی معتبر ندارد.",
  demo_isolated: "برای حفاظت از داده واقعی، این قابلیت در حالت نمایشی فعال نیست.",
  provider_missing: "یک مدل یا کلید ارائه‌دهنده تنظیم نشده است.",
  provider_dependency_missing: "وابستگی ارائه‌دهنده نصب نشده است.",
  gemini_unverified: "کلید و مدل Gemini تنظیم شده‌اند؛ اتصال و سهمیه بررسی نشده است.",
  openai_unverified: "کلید و مدل OpenAI تنظیم شده‌اند؛ اتصال و سهمیه بررسی نشده است.",
  rubric_missing: "معیار معتبر برای موقعیت‌های فعلی پیدا نشد.",
  rubric_invalid: "معیارهای فعال قابل تأیید نیستند.",
  rubric_available: "معیارهای فعال با قواعد هویت و نسخه جاری پیدا شدند.",
  approval_valid: "تمام معیارهای فعال دارای تأیید معتبر برای نسخه و مدل فعلی هستند.",
  approval_missing_or_invalid: "حداقل یک تأیید فعال موجود، معتبر یا مطابق نسخه و مدل نیست.",
  approval_registry_invalid: "فایل خصوصی ثبت تأییدها معتبر یا قابل بررسی نیست.",
  authorization_missing: "مجوز صریح پردازش بیرونی فعال نیست.",
  authorization_enabled: "مجوز پردازش بیرونی در تنظیمات فعال است؛ اعتبار تأیید هر موقعیت مستقل بررسی می‌شود.",
  optional_missing: "این اتصال اختیاری تنظیم نشده است.",
  share_invalid: "مقصد اشتراک وجود ندارد، قابل دسترسی نیست یا از فضای خصوصی جدا نیست.",
  share_unverified: "مقصد جداگانه تنظیم شده و بررسی اولیه مسیر انجام شده است؛ انتشار و دسترسی HR آزمایش نشده است.",
  n8n_invalid: "نشانی امن n8n معتبر نیست؛ نباید شامل اطلاعات ورود یا پارامتر محرمانه باشد.",
  n8n_unverified: "نشانی امن تنظیم شده؛ اتصال، احراز هویت و اجرای گردش کار آزمایش نشده است.",
  backup_invalid: "مقصد مستقل و خصوصی پشتیبان معتبر یا قابل دسترسی نیست.",
  backup_unverified: "مقصد مستقل و خصوصی بررسی شد؛ نوشتن پشتیبان یا اعتبار نسخه تأیید نشده است.",
  restore_unverified: "مدرک اعتبارسنجی پشتیبان و بازیابی ایزوله در این بررسی وجود ندارد.",
};
const opsRecovery = {
  runtime: ["اجرای نسخه نادرست می‌تواند باعث ناسازگاری شود.", "اپراتور: Python 3.13 و محیط مجازی را مطابق راهنمای راه‌اندازی انتخاب کند."],
  dependencies: ["پردازش سند، ذخیره یا ساخت گزارش ممکن است کار نکند.", "اپراتور: در محیط مجازی requirements.txt یا requirements-demo.txt و سپس python -m pip check را اجرا کند."],
  storage: ["ثبت یا بازیابی داده قابل اتکا نیست.", "اپراتور: پوشه خصوصی مستقل و مالکیت/ACL را بررسی کند؛ مسیر هدایت‌شده یا عمومی را استفاده نکند."],
  snapshots: ["اطمینان از سوابق فعلی ممکن نیست.", "اپراتور: بدون حذف فایل، از داده نسخه پشتیبان بگیرد و JSON یا هویت کارفرما را با ابزارهای بازیابی معتبر بررسی کند."],
  archive: ["اصل رزومه ممکن است ذخیره یا دریافت نشود.", "اپراتور: پوشه خصوصی داده را بررسی کند؛ اگر اولین اجراست ثبت مجاز یا آزمون نمایشی را انجام دهد."],
  pdf: ["استخراج متن PDF ممکن است کار نکند.", "اپراتور: نصب PyMuPDF را بررسی کند و آزمون را دوباره اجرا کند."],
  docx: ["استخراج متن DOCX ممکن است کار نکند.", "اپراتور: python-docx و lxml را بررسی کند؛ فایل خراب/رمزدار را به‌عنوان نتیجه موفق نپذیرد."],
  excel: ["ساخت گزارش محلی ممکن است ناموفق شود.", "اپراتور: openpyxl و فضای خصوصی را بررسی کند؛ سپس از بخش گزارش‌ها دوباره تلاش کند."],
  browser: ["جمع‌آوری مرورگری تا نصب و اجرای مرورگر تأیید نمی‌شود؛ ثبت دستی مستقل است.", "اپراتور: requirements-browser.txt و python -m playwright install chromium را اجرا کند. آزمون مرورگر آفلاین این صفحه را با اجازه اجرا کنید."],
  employer: ["جمع‌آوری خودکار بدون منبع معتبر ممکن نیست.", "داخل برنامه: ثبت دستی موقعیت؛ اپراتور: قرارداد/فایل ورودی مجاز و هویت کارفرما را بررسی کند."],
  session: ["ورود به پنل کارفرما هنوز تأیید نشده است.", "اپراتور مجاز: در مرورگر امن ورود و CAPTCHA یا MFA را دستی انجام دهد؛ هرگز کنترل‌ها را دور نزند."],
  provider: ["ارزیابی AI ممکن نیست یا اتصال آن مشخص نیست؛ ثبت دستی و اکسل مستقل‌اند.", "اپراتور: فقط یک مدل و کلید را در محیط امن تنظیم کند. اتصال زنده را جداگانه با مجوز و بدون CV واقعی بررسی کند."],
  rubric: ["امتیاز معتبر نیازمند معیارهای فعال و نسخه مشخص است.", "داخل برنامه: در موقعیت‌ها و بخش ارزیابی معیارهای هر موقعیت را تنظیم و بررسی کنید."],
  approval: ["امتیاز بدون تأیید معتبر نمایش یا صادر نمی‌شود.", "داخل برنامه: مسئول مجاز HR در بخش ارزیابی نسخه، مدل و تاریخ اعتبار را جداگانه تأیید کند."],
  external_authorization: ["ارسال CV کارفرما به AI تا مجوز صریح مجاز نیست.", "اپراتور: پس از مجوز صریح و مستند HR، تنظیم پردازش بیرونی را بررسی کند."],
  share: ["اشتراک اختیاری است؛ گزارش خصوصی محلی باقی می‌ماند.", "اپراتور: پوشه مستقل و دسترسی HR را بررسی کند؛ انتشار واقعی فقط با مجوز."],
  n8n: ["زمان‌بندی اختیاری است؛ اجرای محلی مستقل باقی می‌ماند.", "اپراتور: تنظیم URL امن، احراز هویت و اجرای مجاز گردش کار را جداگانه بررسی کند."],
  backup: ["بدون مقصد معتبر، نسخه مستقل از داده اصلی تأیید نشده است.", "اپراتور: مقصد خصوصی جداگانه را تنظیم کند و طبق راهنمای پشتیبان‌گیری اعتبارسنجی کند."],
  restore: ["بدون بازیابی ایزوله، امکان بازیابی پس از حادثه اثبات نشده است.", "اپراتور: با jobinja_backup.py و دستور verify اعتبار نسخه را بررسی کند؛ سپس restore را فقط در پوشه جدید ایزوله اجرا کند."],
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
  if(name==="workbench") notice("");
  const current = session;
  const loaders = {
    overview: refresh, applicants: refresh,
    jobs: loadJobs, pipeline: loadPipeline, scans: loadScans,
    evaluations: loadEvaluations, reports: loadReports, system: loadSystem, workbench: loadHRQueue,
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

function applyOpsFilter() {
  const selected = byId("ops-filter").value;
  const cards = [...byId("system-grid").querySelectorAll(".system-item")];
  for (const card of cards) {
    card.hidden = selected === "core" ? card.dataset.required !== "true" :
      selected === "attention" ? ["READY", "DISABLED"].includes(card.dataset.state) : false;
  }
  byId("ops-filter-empty").hidden = !cards.length || cards.some(card => !card.hidden);
}

async function loadSystem(current = session) {
  const host = byId("system-grid");
  const checked = byId("ops-checked-at");
  const overall = byId("ops-overall");
  checked.textContent = "در حال بررسی محلی…";
  overall.textContent = "بررسی نشده";
  overall.dataset.state = "NOT_VERIFIED";
  byId("ops-summary").replaceChildren();
  byId("ops-filter-empty").hidden = true;
  let result;
  try {
    result = await collectionRequest([host], current, () => json("/api/operations", current));
  } catch (error) {
    if (current === session) checked.textContent = "بررسی ناموفق بود؛ نتیجه‌ای تأیید نشد.";
    throw error;
  }
  if (!result || current !== session) return;
  const checks = result.checks;
  const core = checks.filter(item => item.required);
  const ready = core.filter(item => item.state === "READY").length;
  const attention = checks.filter(item => !["READY","DISABLED"].includes(item.state)).length;
  const status = core.some(item => item.state === "BLOCKED") ? "BLOCKED" :
    core.every(item => item.state === "READY") ? "READY" : "DEGRADED";
  overall.textContent = opsStates[status];
  overall.dataset.state = status;
  checked.textContent = "آخرین بررسی محلی: " + runTime.format(new Date(result.checked_at)) +
    (result.mode === "demo" ? " · حالت نمایشی" : " · حالت واقعی");
  for (const [value, label] of [
    [displayNumber(ready) + " از " + displayNumber(core.length), "قابلیت اصلی آماده"],
    [displayNumber(attention), "نیازمند پیگیری یا تأیید"],
    [displayNumber(checks.length), "زیرسامانه بررسی‌شده"],
  ]) {
    const metric = element("div", "", "ops-metric");
    metric.append(element("strong", value), element("span", label));
    byId("ops-summary").append(metric);
  }
  host.replaceChildren();
  for (const service of checks) {
    const card = element("article", "", "system-item");
    card.dataset.required = String(service.required);
    card.dataset.state = service.state;
    card.dataset.check = service.id;
    const heading = element("div", "", "ops-card-heading");
    heading.append(element("h3", opsNames[service.id]));
    const state = element("span", opsStates[service.state], "system-state");
    state.dataset.state = service.state;
    heading.append(state);
    const description = element("p", opsReasons[service.reason], "ops-card-scope");
    card.append(heading, element("p", service.required ? "قابلیت اصلی · محلی" :
      "وابسته به فرایند یا اتصال اختیاری", "ops-card-scope"), description);
    if (service.id === "runtime") {
      const runtime = element("p", "Python " + result.python.join(".") + " · " + result.platform, "ops-card-scope");
      runtime.dir = "ltr";
      card.append(runtime);
    }
    const recovery = element("details", "", "ops-card-recovery");
    recovery.append(element("summary", service.state === "READY" ? "جزئیات بررسی" : "اثر و راهکار"));
    const [impact, action] = opsRecovery[service.id];
    recovery.append(element("p", impact), element("p", action));
    if (service.id === "dependencies") {
      const list = element("ul");
      for (const pkg of result.packages) {
        const row = element("li");
        row.append(isolated("bdi", pkg.name + " " + pkg.expected, null, "ltr"),
          document.createTextNode(" — " + opsStates[pkg.state]));
        list.append(row);
      }
      recovery.append(list);
    }
    card.append(recovery);
    host.append(card);
  }
  applyOpsFilter();
}

const probeLabels = {pdf:"PDF", docx:"DOCX", persistence:"ماندگاری داده", duplicates:"عدم ثبت تکراری",
  excel:"اکسل", history:"تاریخچه", isolation:"جداسازی داده", browser_reporting:"گزارش آمادگی مرورگر"};
async function runOpsProbe(kind) {
  const current = session;
  const prompt = kind === "browser" ? "مرورگر آفلاین با پروفایل موقت اجرا شود؟" :
    "آزمون نمایشی مستقل با اسناد کاملاً ساختگی اجرا شود؟";
  if (!confirm(prompt)) return;
  const feedback = byId("ops-probe-result");
  const buttons = [byId("probe-browser"),byId("probe-demo")];
  buttons.forEach(button => button.disabled = true);
  feedback.hidden = false;
  delete feedback.dataset.result;
  feedback.textContent = "آزمون محلی در حال اجراست…";
  try {
    const response = await request("/api/operations/probe/" + kind, {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({confirm:true})
    }, current);
    const result = await response.json();
    if (current !== session) return;
    if (response.status === 409) {
      feedback.textContent = "آزمون دیگری در حال اجراست. بعداً دوباره تلاش کنید.";
      feedback.dataset.result = "failed";
      return;
    }
    const passed = response.ok && result.passed === true;
    feedback.dataset.result = passed ? "passed" : "failed";
    feedback.replaceChildren(element("strong", passed ? "آزمون موفق" :
      result.reason === "timeout" ? "مهلت آزمون پایان یافت" : "آزمون ناموفق"));
    if (result.checked_at) feedback.append(element("p", runTime.format(new Date(result.checked_at))));
    for (const [key, ok] of Object.entries(result.checks || {})) {
      if (probeLabels[key]) feedback.append(element("p", probeLabels[key] + " — " + (ok ? "موفق" : "ناموفق")));
    }
    if (!passed) feedback.append(element("p", "راهنمای رفع مشکل زیرسامانه را بررسی کنید و سپس دوباره تلاش کنید."));
  } catch (error) {
    if (current === session && error.name !== "AbortError") {
      feedback.dataset.result = "failed";
      feedback.textContent = "پاسخ آزمون در دسترس نیست؛ نتیجه‌ای تأیید نشد.";
    }
  } finally { buttons.forEach(button => button.disabled = false); }
}
byId("ops-filter").addEventListener("change", applyOpsFilter);
byId("support-report").addEventListener("click", event => download("/api/operations/support", "jobinja-support.json", event.currentTarget));
byId("probe-browser").addEventListener("click", () => runOpsProbe("browser"));
byId("probe-demo").addEventListener("click", () => runOpsProbe("demo"));

const hrForm = byId("hr-filters");
const hrState = {offset:0,limit:20,total:0,version:0};
let hrAppliedQuery = new URLSearchParams(new FormData(hrForm)).toString();
let hrReviewQuery = null;
const hrReasons = {hr_required:"نیازمند بررسی HR", original_missing:"اصل رزومه ناموجود",
  extraction_missing:"متن استخراج نشده", processing_issue:"اشکال پردازش", approval_unavailable:"تأیید ارزیابی نامعتبر یا ناموجود"};
const hrEvents = {stage_changed:"تغییر مرحله",decision_recorded:"ثبت تصمیم نهایی",reopened:"بازگشایی بررسی",
  decision_corrected:"اصلاح تصمیم",legacy_note_changed:"تغییر یادداشت مرحله",note_created:"ثبت یادداشت",
  note_edited:"ویرایش یادداشت",note_removed:"حذف یادداشت"};
for (const [value,label] of Object.entries(reviewStages)) hrForm.elements.stage.add(new Option(label,value));

function clearHR() {
  hrState.version++; hrState.offset = 0; hrState.total = 0;
  hrForm.reset(); hrForm.elements.posting.replaceChildren(new Option("همه موقعیت‌ها",""));
  hrAppliedQuery = new URLSearchParams(new FormData(hrForm)).toString(); hrReviewQuery = null;
  byId("hr-queue").replaceChildren(); byId("hr-metrics").replaceChildren();
  byId("hr-activity-metrics").replaceChildren(); byId("hr-count").textContent = "";
  byId("hr-page").textContent = ""; byId("hr-prev-page").disabled = true; byId("hr-next-page").disabled = true;
}
function hrQuery(offset = hrState.offset) {
  const params = new URLSearchParams(hrAppliedQuery);
  params.set("offset", offset); params.set("limit",hrState.limit);
  return params;
}
function hrMetric(value,label) {
  const card = element("div","","hr-metric");
  card.append(element("strong",displayNumber(value)),element("span",label)); return card;
}
function renderHRMetrics(metrics) {
  byId("hr-metrics").replaceChildren(...[
    ["total","کل متقاضیان در این فیلتر"],["pending","در انتظار اقدام"],
    ["reviewing","در حال بررسی"],["completed","بررسی تکمیل‌شده"],
  ].map(([key,label])=>hrMetric(metrics[key],label)));
  const host=byId("hr-activity-metrics"), stats=element("div","","hr-report-details");
  for (const [key,label] of [["awaiting_decision","آماده تصمیم"],["attention","نیازمند پیگیری"],
    ["aging_7_days","انتظار ۷ روز یا بیشتر"],["unknown_age_pending","قدمت نامعلوم"],
    ["decisions_recorded","رویداد تصمیم"],["actions","فعالیت ثبت‌شده"]]) {
    stats.append(element("span",label + ": " + displayNumber(metrics[key])));
  }
  const stages=element("div","","hr-report-details");
  for (const [stage,count] of Object.entries(metrics.stage_counts)) stages.append(element("span",reviewStages[stage]+": "+displayNumber(count)));
  const days=element("ul","","hr-daily");
  for (const [day,count] of Object.entries(metrics.activity_by_day).reverse()) days.append(element("li",day+" UTC — "+displayNumber(count)));
  if (!days.children.length) days.append(element("li","فعالیتی در بازه انتخاب‌شده ثبت نشده است."));
  host.replaceChildren(stats,element("h3","تفکیک مرحله"),stages,element("h3","فعالیت روزانه"),days);
}
async function loadHRQueue(current=session) {
  const version=++hrState.version, host=byId("hr-queue");
  host.setAttribute("aria-busy","true"); host.replaceChildren(element("p","در حال بارگذاری صف…","muted"));
  byId("hr-metrics").replaceChildren(); byId("hr-activity-metrics").replaceChildren();
  byId("hr-count").textContent=""; byId("hr-page").textContent="";
  byId("hr-prev-page").disabled=true; byId("hr-next-page").disabled=true; byId("hr-export").disabled=true;
  try {
    let result=await json("/api/hr/queue?"+hrQuery(),current);
    if(version!==hrState.version||current!==session)return;
    if(hrState.offset>0 && hrState.offset>=result.total) {
      hrState.offset=Math.max(0,Math.floor((result.total-1)/hrState.limit)*hrState.limit);
      result=await json("/api/hr/queue?"+hrQuery(),current);
      if(version!==hrState.version||current!==session)return;
    }
    const selected=new URLSearchParams(hrAppliedQuery).get("posting")||"";
    const choices=Object.entries(result.posting_choices);
    hrForm.elements.posting.replaceChildren(new Option("همه موقعیت‌ها",""),...choices.map(([key,title])=>new Option(title+" · "+key.slice(0,8),key)));
    if(selected && !choices.some(([key])=>key===selected)) hrForm.elements.posting.add(new Option("موقعیت دیگر در داده موجود نیست",selected));
    hrForm.elements.posting.value=selected;
    hrState.total=result.total;
    byId("hr-count").textContent=displayNumber(result.total)+" متقاضی";
    byId("hr-page").textContent=result.total?displayNumber(hrState.offset+1)+" تا "+displayNumber(Math.min(result.total,hrState.offset+hrState.limit)):"بدون نتیجه";
    byId("hr-prev-page").disabled=hrState.offset===0;
    byId("hr-next-page").disabled=hrState.offset+hrState.limit>=hrState.total;
    byId("hr-export").disabled=false;
    renderHRMetrics(result.metrics);
    host.replaceChildren();
    for(const row of result.applications) {
      const card=element("article","","record-item hr-queue-item");
      card.dataset.applicationId=row.id;
      const main=element("div","","record-main");
      main.append(isolated("strong",row.candidate_name),isolated("p",row.job_title),element("p",reviewStages[row.review_stage]));
      const meta=element("div","","hr-meta");
      meta.append(element("span",row.age_days==null?"قدمت نامعلوم":displayNumber(row.age_days)+" روز انتظار (از "+(row.age_basis==="stage_updated"?"آخرین ثبت گردش‌کار":"ثبت درخواست")+")"),
        element("span",row.score==null?"امتیاز معتبر در دسترس نیست":(demoMode?"امتیاز نمایشی: ":"امتیاز معتبر: ")+displayNumber(row.score)),
        element("span",displayNumber(row.note_count)+" یادداشت"));
      if(row.attention) meta.append(element("p",row.reasons.map(key=>hrReasons[key]).filter(Boolean).join("، "),"hr-reason"));
      const button=element("button","بررسی پرونده","primary hr-open");
      button.type="button"; button.setAttribute("aria-label","بررسی پرونده "+row.candidate_name);
      button.onclick=()=>{hrReviewQuery=hrAppliedQuery;openDetails(row.id,true);};
      card.append(main,meta,button); host.append(card);
    }
    if(!result.applications.length)host.append(element("p","متقاضی مطابق این فیلتر پیدا نشد.","list-message"));
  } catch(error) {
    if(current===session && version===hrState.version) {
      const msg=element("p","صف در دسترس نیست. دوباره تلاش کنید یا مرکز عملیات را بررسی کنید.","error");
      msg.setAttribute("role","alert");host.replaceChildren(msg);
    }
  } finally { if(current===session && version===hrState.version)host.setAttribute("aria-busy","false"); }
}
function hrReviewNavigation(review,id) {
  const nav=element("div","","hr-review-nav");
  const pos=element("p",review.position==null?"پرونده دیگر در صف فعال نیست. به صف برگردید.":displayNumber(review.position)+" از "+displayNumber(review.total)+" در صف فعال","hr-position");
  pos.setAttribute("role","status");nav.append(pos);
  for(const [label,key,name] of [["متقاضی قبلی","previous_id","hr-review-prev"],["متقاضی بعدی","next_id","hr-review-next"]]) {
    const button=element("button",label,"secondary");button.id=name;button.disabled=!review[key];
    button.onclick=()=>openDetails(review[key],true);nav.append(button);
  }
  const back=element("button","بازگشت به صف","quiet");back.id="hr-review-return";back.onclick=()=>details.close();nav.append(back);
  return nav;
}
function renderHRReview(body,item,review,current) {
  const notes=element("div","","hr-review-notes");
  const editor=element("form","","hr-note-editor"), label=element("label","یادداشت جدید"), field=element("textarea");
  field.id="hr-note-text";field.dir="auto";field.maxLength=1000;field.required=true;label.htmlFor=field.id;
  const save=element("button","ثبت یادداشت","primary");save.type="submit";save.id="hr-note-save";
  const cancel=element("button","انصراف از ویرایش","quiet");cancel.type="button";cancel.hidden=true;
  let editing=null, pending=false;
  const version=detailVersion;
  function reset() { editing=null;field.value="";label.textContent="یادداشت جدید";save.textContent="ثبت یادداشت";cancel.hidden=true; }
  const feedback=element("p","","error"); feedback.id="hr-note-feedback"; feedback.setAttribute("role","alert");feedback.hidden=true;
  function noteError(error) { if(error.name!=="AbortError"&&current===session){feedback.textContent=error.message;feedback.hidden=false;} }
  cancel.onclick=()=>{if(pending)return;reset();feedback.hidden=true;};editor.append(label,field,save,cancel,feedback);
  async function mutate(method,noteId,text) {
    const url="/api/hr/review/"+encodeURIComponent(item.id)+"/notes"+(noteId?"/"+encodeURIComponent(noteId):"");
    const payload={revision:review.revision};
    if(method!=="DELETE")payload.text=text;
    const response=await request(url,{method,headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)},current);
    if(response.status===409)throw new Error("پرونده توسط عملیات دیگری تغییر کرده است. آخرین وضعیت را باز کنید؛ متن شما ذخیره نشده است.");
    if(!response.ok)throw new Error("یادداشت ذخیره نشد. مجوز و داده‌های واردشده را بررسی کنید.");
    if(current===session&&details.open&&version===detailVersion){notice("یادداشت و سابقه فعالیت ذخیره شد.");await openDetails(item.id,true);}
  }
  editor.onsubmit=async event=>{
    event.preventDefault();if(pending)return;pending=true;save.disabled=true;feedback.hidden=true;
    try { await mutate(editing?"PATCH":"POST",editing,field.value); }
    catch(error){noteError(error);}finally{pending=false;save.disabled=false;}
  };
  if(!review.notes.length)notes.append(element("p","یادداشت مستقلی ثبت نشده است.","muted"));
  for(const note of review.notes) {
    const card=element("article","","hr-note"), text=element("p",note.text);text.dir="auto";
    const stamp=element("time",runTime.format(new Date(note.created_at))+" — ایجاد؛ "+runTime.format(new Date(note.modified_at))+" — آخرین تغییر");
    stamp.dateTime=note.modified_at;card.append(text,stamp,element("p",note.actor_scope==="demo"?"حساب نمایشی":"دسترسی مشترک محیط کاری","muted"));
    if(note.can_edit) {
      const actions=element("div","","module-actions"), edit=element("button","ویرایش","quiet"), remove=element("button","حذف","quiet");
      edit.onclick=()=>{if(pending)return;editing=note.id;field.value=note.text;label.textContent="ویرایش یادداشت";save.textContent="ذخیره ویرایش";cancel.hidden=false;field.focus();};
      remove.onclick=async()=>{if(pending||!confirm("این یادداشت حذف شود؟ سابقه حذف باقی می‌ماند."))return;pending=true;remove.disabled=true;save.disabled=true;
        try{await mutate("DELETE",note.id);}catch(error){noteError(error);}finally{pending=false;remove.disabled=false;save.disabled=false;}};
      actions.append(edit,remove);card.append(actions);
    }
    notes.append(card);
  }
  notes.append(editor);addDetail(body,"یادداشت‌های HR",notes);
  const timeline=element("ol","","hr-timeline");
  for(const event of review.activity) {
    const line=element("li"), time=element("time",runTime.format(new Date(event.timestamp)));time.dateTime=event.timestamp;
    line.append(element("strong",hrEvents[event.kind]||event.kind),time,
      element("p",reviewStages[event.previous_stage]+" ← "+reviewStages[event.resulting_stage]),
      element("p",event.actor_scope==="demo"?"حساب نمایشی":event.actor_scope==="local"?"ابزار محلی — هویت فردی نامعلوم":"دسترسی مشترک محیط کاری"),
      element("p",event.approval_state==="available"?"تأیید در زمان اقدام: معتبر":event.approval_state==="unavailable"?"تأیید در زمان اقدام: نامعتبر یا ناموجود":event.approval_state==="demo"?"تأیید نمایشی":"وضعیت تأیید ثبت نشده"));
    timeline.append(line);
  }
  const activity=element("div");
  if(!review.activity.length)activity.append(element("p","فعالیت جدیدی ثبت نشده است.","muted"));
  if(review.legacy_history_count)activity.append(element("p","سوابق قدیمی در بخش سوابق تغییرات موجودند؛ هویت یا رویداد جدید برای آن‌ها ساخته نشده است."));
  activity.append(timeline);addDetail(body,"تاریخچه فعالیت",activity);
}
function renderHRExtraction(body,review) {
  const extracted=element("details");extracted.append(element("summary","پیش‌نمایش متن استخراج‌شده از رزومه"));
  extracted.append(element("p","متن ثبت‌شده از سند اصلی؛ موقعیت صفحه در داده ذخیره نشده و این متن خلاصه AI نیست."));
  if(review.extracted_text) {const preview=element("pre",review.extracted_text,"hr-extracted");preview.dir="auto";extracted.append(preview);}
  else extracted.append(element("p","متن استخراج‌شده در دسترس نیست."));
  if(review.extracted_truncated)extracted.append(element("p","نمایش به ۱۰۰٬۰۰۰ نویسه محدود است؛ اصل فایل را دریافت کنید."));
  body.append(extracted);
}
hrForm.addEventListener("submit",event=>{event.preventDefault();hrAppliedQuery=new URLSearchParams(new FormData(hrForm)).toString();hrState.offset=0;loadHRQueue();});
byId("hr-clear").onclick=()=>{hrForm.reset();hrAppliedQuery=new URLSearchParams(new FormData(hrForm)).toString();hrState.offset=0;loadHRQueue();};
byId("hr-refresh").onclick=()=>loadHRQueue();
byId("hr-prev-page").onclick=()=>{hrState.offset=Math.max(0,hrState.offset-hrState.limit);loadHRQueue();};
byId("hr-next-page").onclick=()=>{if(hrState.offset+hrState.limit<hrState.total){hrState.offset+=hrState.limit;loadHRQueue();}};
byId("hr-export").onclick=event=>download("/api/hr/report?"+hrQuery(),"hr-workload.xlsx",event.currentTarget);
details.addEventListener("close",()=>{++detailVersion;if(hrReviewQuery!==null){hrReviewQuery=null;if(session && !byId("page-workbench").hidden)loadHRQueue();}});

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
  try {
    const stats = await json("/api/dashboard", current);
    await refresh(current, stats);
  } catch (error) {
    if (current !== session || error.name === "AbortError") throw error;
    // A corrupt store can prevent normal dashboard data loading; retain the
    // Operations Center only after the protected endpoint accepts the session.
    await json("/api/operations", current);
    if (current !== session) return;
    byId("gate").hidden = true;
    byId("workspace").hidden = false;
    byId("logout").hidden = demoMode;
    byId("token").value = "";
    notice("بارگذاری داده‌های اصلی ناموفق بود. مرکز عملیات را بررسی کنید.", true);
    activatePage("system");
    return;
  }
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
