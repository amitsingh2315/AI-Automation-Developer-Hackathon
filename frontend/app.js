const input = document.querySelector("#urlInput");
const count = document.querySelector("#urlCount");
const button = document.querySelector("#researchButton");
const error = document.querySelector("#inputError");
const runSection = document.querySelector("#runSection");
const resultsGrid = document.querySelector("#resultsGrid");
const template = document.querySelector("#resultTemplate");
const progressLabel = document.querySelector("#progressLabel");
const progressPercent = document.querySelector("#progressPercent");
const progressBar = document.querySelector("#progressBar");
const jsonExport = document.querySelector("#jsonExport");
const csvExport = document.querySelector("#csvExport");

let pollTimer = null;

function getUrls() {
  return input.value
    .split(/\n|,/)
    .map((url) => url.trim())
    .filter(Boolean);
}

function showCount() {
  const total = getUrls().length;
  count.textContent = `${total} URL${total === 1 ? "" : "s"}`;
}

function setExportLinks(jobId, enabled) {
  [jsonExport, csvExport].forEach((link) => {
    link.classList.toggle("disabled", !enabled);
  });
  jsonExport.href = `/api/research/${jobId}/export/json`;
  csvExport.href = `/api/research/${jobId}/export/csv`;
}

function emptyValue(value) {
  return value || "Not found on website";
}

function renderRecords(records) {
  resultsGrid.replaceChildren();
  records.forEach((record) => {
    const card = template.content.cloneNode(true);
    const status = card.querySelector(".record-status");
    card.querySelector(".result-url").textContent = record.url;
    status.textContent = record.status;
    status.className = `record-status ${record.status}`;

    if (record.status === "complete") {
      const profile = record.profile;
      card.querySelector(".result-title").textContent =
        profile.company_name || profile.website_name || "Company profile";
      card.querySelector(".loading-block").classList.add("hidden");
      card.querySelector(".profile-content").classList.remove("hidden");
      card.querySelector('[data-field="core_service"]').textContent =
        emptyValue(profile.core_service);
      card.querySelector('[data-field="target_customer"]').textContent =
        emptyValue(profile.target_customer);
      card.querySelector('[data-field="probable_pain_point"]').textContent =
        emptyValue(profile.probable_pain_point);
      card.querySelector('[data-field="contact"]').textContent =
        [profile.mobile_number, ...(profile.mail || [])].filter(Boolean).join(" | ") ||
        "Not found on website";
      card.querySelector('[data-field="outreach_opener"]').textContent =
        emptyValue(profile.outreach_opener);
    } else if (record.status === "running") {
      card.querySelector(".result-title").textContent = "Scraping and enriching...";
    } else if (record.status === "failed") {
      card.querySelector(".result-title").textContent = "Research failed";
      card.querySelector(".loading-block").classList.add("hidden");
      const recordError = card.querySelector(".record-error");
      recordError.classList.remove("hidden");
      recordError.textContent = record.error || "Unable to enrich this website.";
    }
    resultsGrid.append(card);
  });
}

function renderJob(job) {
  const percent = Math.round((job.completed / job.total) * 100);
  progressPercent.textContent = `${percent}%`;
  progressBar.style.width = `${percent}%`;
  progressLabel.textContent =
    job.status === "complete"
      ? `Research complete: ${job.completed} of ${job.total} processed`
      : `Researching prospect ${Math.min(job.completed + 1, job.total)} of ${job.total}`;
  renderRecords(job.records);
  setExportLinks(job.id, job.completed > 0);
}

async function pollJob(jobId) {
  try {
    const response = await fetch(`/api/research/${jobId}`);
    if (!response.ok) throw new Error("Unable to read research status.");
    const job = await response.json();
    renderJob(job);
    if (job.status === "complete") {
      clearInterval(pollTimer);
      pollTimer = null;
      button.disabled = false;
      button.querySelector("span:first-child").textContent = "Research prospects";
    }
  } catch (requestError) {
    clearInterval(pollTimer);
    pollTimer = null;
    button.disabled = false;
    error.textContent = requestError.message;
  }
}

async function startResearch() {
  const urls = getUrls();
  error.textContent = "";
  if (!urls.length) {
    error.textContent = "Add at least one company website to begin.";
    return;
  }
  if (urls.length > 20) {
    error.textContent = "Keep each research run to 20 websites or fewer.";
    return;
  }

  button.disabled = true;
  button.querySelector("span:first-child").textContent = "Starting pipeline...";

  try {
    const response = await fetch("/api/research", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ urls }),
    });
    const job = await response.json();
    if (!response.ok) {
      throw new Error(job.detail?.[0]?.msg || job.detail || "Unable to start research.");
    }
    runSection.classList.remove("hidden");
    renderJob(job);
    runSection.scrollIntoView({ behavior: "smooth", block: "start" });
    clearInterval(pollTimer);
    pollTimer = setInterval(() => pollJob(job.id), 1500);
    pollJob(job.id);
  } catch (requestError) {
    button.disabled = false;
    button.querySelector("span:first-child").textContent = "Research prospects";
    error.textContent = requestError.message;
  }
}

input.addEventListener("input", showCount);
button.addEventListener("click", startResearch);
showCount();
