const form = document.getElementById("parseForm");
const input = document.getElementById("linkInput");
const parseButton = document.getElementById("parseButton");
const clearButton = document.getElementById("clearButton");
const statusBand = document.getElementById("statusBand");
const resultShell = document.getElementById("resultShell");
const resultTitle = document.getElementById("resultTitle");
const resourceTitle = document.getElementById("resourceTitle");
const qualityBadge = document.getElementById("qualityBadge");
const resourceSwitcher = document.getElementById("resourceSwitcher");
const downloadLink = document.getElementById("downloadLink");
const openLink = document.getElementById("openLink");
const copyButton = document.getElementById("copyButton");
const mediaStage = document.getElementById("mediaStage");
const mascotImage = document.getElementById("mascotImage");
const tutorialButton = document.getElementById("tutorialButton");
const tutorialDialog = document.getElementById("tutorialDialog");
const tutorialCloseButton = document.getElementById("tutorialCloseButton");
const tutorialPreviousButton = document.getElementById("tutorialPreviousButton");
const tutorialNextButton = document.getElementById("tutorialNextButton");
const tutorialStepLabel = document.getElementById("tutorialStepLabel");
const tutorialTabs = Array.from(document.querySelectorAll("[data-tutorial-target]"));
const tutorialSteps = Array.from(document.querySelectorAll("[data-tutorial-step]"));

const supportedHint = "请粘贴豆包 PC 端分享链接。";
const mascotSources = {
  idle: "/static/assets/b2/mascot-idle.png",
  success: "/static/assets/b2/mascot-success.png",
  error: "/static/assets/b2/mascot-error.png",
};

let currentCopyUrl = "";
let currentTutorialStep = 1;
let currentItems = [];
let currentResourceIndex = 0;
const tutorialPreloads = new Map();

renderInitialState();
renderTutorialStep(currentTutorialStep);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  await parseCurrentInput();
});

clearButton.addEventListener("click", () => {
  input.value = "";
  statusBand.innerHTML = "";
  setMascotState("idle");
  renderInitialState();
  input.focus();
});

copyButton.addEventListener("click", async () => {
  if (!currentCopyUrl) {
    return;
  }
  try {
    await navigator.clipboard.writeText(currentCopyUrl);
    copyButton.textContent = "已复制";
    window.setTimeout(() => {
      copyButton.textContent = "复制地址";
    }, 1200);
  } catch (error) {
    copyButton.textContent = "复制失败";
  }
});

tutorialButton.addEventListener("pointerenter", () => {
  preloadTutorialImage(1);
});

tutorialButton.addEventListener("focus", () => {
  preloadTutorialImage(1);
});

tutorialButton.addEventListener("click", async () => {
  await preloadTutorialImage(1);
  currentTutorialStep = 1;
  renderTutorialStep(currentTutorialStep);
  tutorialDialog.showModal();
  tutorialSteps.slice(1).forEach((_, index) => preloadTutorialImage(index + 2));
});

tutorialCloseButton.addEventListener("click", () => {
  tutorialDialog.close();
});

tutorialPreviousButton.addEventListener("click", () => {
  renderTutorialStep(currentTutorialStep - 1);
});

tutorialNextButton.addEventListener("click", () => {
  if (currentTutorialStep === tutorialSteps.length) {
    tutorialDialog.close();
    return;
  }
  renderTutorialStep(currentTutorialStep + 1);
});

tutorialTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    renderTutorialStep(Number(tab.dataset.tutorialTarget));
  });

  tab.addEventListener("keydown", (event) => {
    const activeIndex = tutorialTabs.indexOf(tab);
    let nextIndex = activeIndex;
    if (event.key === "ArrowLeft") {
      nextIndex = (activeIndex - 1 + tutorialTabs.length) % tutorialTabs.length;
    } else if (event.key === "ArrowRight") {
      nextIndex = (activeIndex + 1) % tutorialTabs.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = tutorialTabs.length - 1;
    } else {
      return;
    }
    event.preventDefault();
    renderTutorialStep(Number(tutorialTabs[nextIndex].dataset.tutorialTarget));
    tutorialTabs[nextIndex].focus();
  });
});

resourceSwitcher.addEventListener("click", (event) => {
  const tab = event.target.closest("[data-resource-index]");
  if (!tab) {
    return;
  }
  selectResource(Number(tab.dataset.resourceIndex));
});

resourceSwitcher.addEventListener("keydown", (event) => {
  const tabs = Array.from(resourceSwitcher.querySelectorAll("[data-resource-index]"));
  const activeIndex = tabs.indexOf(event.target);
  if (activeIndex < 0 || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
    return;
  }
  event.preventDefault();
  let nextIndex = activeIndex;
  if (event.key === "ArrowLeft") {
    nextIndex = (activeIndex - 1 + tabs.length) % tabs.length;
  } else if (event.key === "ArrowRight") {
    nextIndex = (activeIndex + 1) % tabs.length;
  } else if (event.key === "Home") {
    nextIndex = 0;
  } else if (event.key === "End") {
    nextIndex = tabs.length - 1;
  }
  selectResource(Number(tabs[nextIndex].dataset.resourceIndex));
  tabs[nextIndex].focus();
});

tutorialDialog.addEventListener("click", (event) => {
  if (event.target === tutorialDialog) {
    tutorialDialog.close();
  }
});

function renderTutorialStep(step) {
  const lastStep = tutorialSteps.length;
  currentTutorialStep = Math.min(Math.max(Number(step) || 1, 1), lastStep);
  tutorialStepLabel.textContent = `步骤 ${currentTutorialStep} / ${lastStep}`;

  tutorialSteps.forEach((panel) => {
    panel.hidden = Number(panel.dataset.tutorialStep) !== currentTutorialStep;
  });

  tutorialTabs.forEach((tab) => {
    const active = Number(tab.dataset.tutorialTarget) === currentTutorialStep;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
  });

  tutorialPreviousButton.disabled = currentTutorialStep === 1;
  tutorialNextButton.textContent = currentTutorialStep === lastStep ? "完成" : "下一步";
}

function preloadTutorialImage(step) {
  const panel = tutorialSteps.find((item) => Number(item.dataset.tutorialStep) === step);
  const image = panel?.querySelector("img");
  if (!image || image.complete) {
    return Promise.resolve();
  }
  if (!tutorialPreloads.has(step)) {
    tutorialPreloads.set(
      step,
      new Promise((resolve) => {
        const loader = new Image();
        let settled = false;
        const finish = () => {
          if (!settled) {
            settled = true;
            resolve();
          }
        };
        loader.onload = finish;
        loader.onerror = finish;
        window.setTimeout(finish, 2000);
        loader.src = image.currentSrc || image.src;
      }),
    );
  }
  return tutorialPreloads.get(step);
}

async function parseCurrentInput() {
  const text = input.value.trim();
  statusBand.innerHTML = "";
  if (!text) {
    setMascotState("error");
    renderErrorState("没有输入链接", supportedHint);
    return;
  }

  normalizeInputViewport();
  setBusy(true);
  setMascotState("idle");
  disableResourceActions();
  renderLoadingState();
  try {
    const response = await fetch("/api/parse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: text }),
    });
    const payload = await response.json();
    if (!response.ok || payload.success === false) {
      renderError(payload);
      return;
    }
    renderResult(payload);
  } catch (error) {
    setMascotState("error");
    renderErrorState("请求失败", error.message || "服务没有响应。");
  } finally {
    setBusy(false);
  }
}

function setBusy(value) {
  parseButton.disabled = value;
  clearButton.disabled = value;
  parseButton.textContent = value ? "解析中" : "解析";
}

function normalizeInputViewport() {
  input.blur();
  window.requestAnimationFrame(() => {
    input.setSelectionRange(0, 0);
    input.scrollLeft = 0;
  });
}

function renderInitialState() {
  resetResources();
  setResultShellState("idle");
  resultTitle.textContent = "视频预览";
  resourceTitle.textContent = "等待解析";
  setQuality("");
  disableResourceActions();
  renderStageLayer({
    state: "idle",
    title: "等待解析",
    message: "粘贴豆包分享链接后，预览会出现在这里。",
  });
}

function renderLoadingState() {
  resetResources();
  setResultShellState("loading");
  resultTitle.textContent = "视频预览";
  resourceTitle.textContent = "解析中";
  setQuality("");
  renderStageLayer({
    state: "loading",
    title: "正在解析",
    message: "正在识别链接类型，查找可下载资源。",
  });
}

function renderError(payload) {
  setMascotState("error");
  renderErrorState(payload.message || "解析失败", payload.next_check || supportedHint);
}

function renderErrorState(title, message) {
  resetResources();
  setResultShellState("error");
  resultTitle.textContent = "视频预览";
  resourceTitle.textContent = "没有可下载结果";
  setQuality("");
  disableResourceActions();
  renderStageLayer({
    state: "error",
    title,
    message,
  });
}

function renderResult(payload) {
  const items = Array.isArray(payload.items) ? payload.items : [];
  if (!items.length) {
    setMascotState("error");
    renderErrorState("没有返回可下载资源", "当前链接没有解析到图片或视频资源。");
    return;
  }

  currentItems = items;
  currentResourceIndex = 0;
  renderResourceSwitcher(currentItems);
  setResultShellState("success");
  setMascotState("success");
  selectResource(0);
  focusResult();
}

function renderResourceSwitcher(items) {
  resourceSwitcher.replaceChildren();
  resourceSwitcher.hidden = items.length <= 1;
  items.forEach((item, index) => {
    const contentLabel = item.type === "video" ? "视频" : "图片";
    const tab = document.createElement("button");
    tab.type = "button";
    tab.className = "resource-tab";
    tab.dataset.resourceIndex = String(index);
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", "mediaStage");
    tab.setAttribute("aria-label", `查看${contentLabel} ${index + 1}`);
    tab.title = `查看${contentLabel} ${index + 1}`;
    tab.textContent = String(index + 1);
    resourceSwitcher.append(tab);
  });
}

function selectResource(index) {
  if (!currentItems.length) {
    return;
  }
  currentResourceIndex = Math.min(Math.max(Number(index) || 0, 0), currentItems.length - 1);
  const item = currentItems[currentResourceIndex];
  const contentLabel = item.type === "video" ? "视频" : "图片";
  const itemNumber = currentResourceIndex + 1;
  const filename = item.type === "video"
    ? `doubao_video_${itemNumber}.mp4`
    : `doubao_image_${itemNumber}.${item.format || "png"}`;
  const previewUrl = mediaUrl(item);
  const downloadUrl = mediaUrl(item, filename);

  resultTitle.textContent = `${contentLabel}预览`;
  resourceTitle.textContent = `${contentLabel} ${itemNumber}`;
  setQuality(compactQualityText(item));
  enableResourceActions(item, previewUrl, downloadUrl, filename);
  renderPreview(item, contentLabel, previewUrl);
  resourceSwitcher.querySelectorAll("[data-resource-index]").forEach((tab, tabIndex) => {
    const active = tabIndex === currentResourceIndex;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
  });
  activateVideoDiagnostics();
}

function resetResources() {
  currentItems = [];
  currentResourceIndex = 0;
  resourceSwitcher.replaceChildren();
  resourceSwitcher.hidden = true;
}

function setResultShellState(state) {
  resultShell.dataset.state = state;
}

function setMascotState(state) {
  if (!mascotImage) {
    return;
  }
  mascotImage.src = mascotSources[state] || mascotSources.idle;
  mascotImage.dataset.state = state;
}

function setQuality(value) {
  qualityBadge.textContent = value || "";
  qualityBadge.hidden = !value;
}

function disableResourceActions() {
  currentCopyUrl = "";
  downloadLink.href = "#";
  downloadLink.removeAttribute("download");
  downloadLink.setAttribute("aria-disabled", "true");
  downloadLink.setAttribute("tabindex", "-1");
  downloadLink.classList.add("is-disabled");
  openLink.href = "#";
  openLink.textContent = "新窗口播放";
  openLink.setAttribute("aria-disabled", "true");
  openLink.setAttribute("tabindex", "-1");
  openLink.classList.add("is-disabled");
  copyButton.disabled = true;
  copyButton.textContent = "复制地址";
}

function enableResourceActions(item, previewUrl, downloadUrl, filename) {
  currentCopyUrl = item.url || "";
  downloadLink.href = downloadUrl;
  downloadLink.setAttribute("download", filename);
  downloadLink.removeAttribute("aria-disabled");
  downloadLink.removeAttribute("tabindex");
  downloadLink.classList.remove("is-disabled");
  openLink.href = previewUrl;
  openLink.textContent = item.type === "video" ? "新窗口播放" : "新窗口查看";
  openLink.removeAttribute("aria-disabled");
  openLink.removeAttribute("tabindex");
  openLink.classList.remove("is-disabled");
  copyButton.disabled = false;
  copyButton.textContent = "复制地址";
}

function renderStageLayer({ state, title, message }) {
  mediaStage.className = `video-stage media-stage stage-${state}`;
  const spinner = state === "loading" ? `<span class="stage-spinner" aria-hidden="true"></span>` : "";
  const art = state === "loading" ? "" : `<div class="stage-art" aria-hidden="true"></div>`;
  mediaStage.innerHTML = `
    <div class="stage-layer">
      ${spinner || art}
      <h3>${escapeHtml(title)}</h3>
      <p>${escapeHtml(message)}</p>
    </div>
  `;
}

function renderPreview(item, contentLabel, previewUrl) {
  mediaStage.className = `video-stage media-stage stage-success ${escapeAttribute(item.type)}-stage`;
  if (item.type === "image") {
    mediaStage.innerHTML = `<img src="${escapeAttribute(previewUrl)}" alt="${escapeAttribute(contentLabel)}预览" loading="lazy">`;
    return;
  }
  if (item.type === "video") {
    const poster = posterUrl(item);
    mediaStage.innerHTML = `
      <video src="${escapeAttribute(previewUrl)}" poster="${escapeAttribute(poster)}" controls preload="metadata" playsinline data-video-preview="0"></video>
      <div class="video-message" data-video-message hidden>浏览器暂未渲染画面。当前资源仍可下载。</div>
    `;
    return;
  }
  renderStageLayer({
    state: "error",
    title: "无预览",
    message: "这个资源类型暂时无法预览。",
  });
}

function activateVideoDiagnostics() {
  mediaStage.querySelectorAll("video[data-video-preview]").forEach((video) => {
    const message = mediaStage.querySelector("[data-video-message]");
    if (!message) {
      return;
    }

    const timer = window.setTimeout(() => {
      if (video.readyState < 2) {
        mediaStage.classList.add("preview-warning");
        message.hidden = false;
        message.textContent = "浏览器暂未渲染画面。当前资源仍可下载，请用本地播放器核验。";
      }
    }, 2500);

    video.addEventListener("canplay", () => {
      window.clearTimeout(timer);
      mediaStage.classList.remove("preview-warning");
      message.hidden = true;
    });

    video.addEventListener("error", () => {
      window.clearTimeout(timer);
      mediaStage.classList.add("preview-warning");
      message.hidden = false;
      message.textContent = "浏览器无法播放这一路编码。资源地址仍可下载，建议新窗口打开或下载后检查。";
    });
  });
}

function focusResult() {
  if (window.matchMedia("(min-width: 901px)").matches) {
    return;
  }
  const resultRect = resultShell.getBoundingClientRect();
  if (resultRect.bottom <= window.innerHeight && resultRect.top >= 0) {
    return;
  }
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.requestAnimationFrame(() => {
    resultShell.scrollIntoView({ block: "start", behavior: reduceMotion ? "auto" : "smooth" });
  });
}

function mediaUrl(item, filename = "") {
  if (item.type !== "video" && !filename) {
    return item.url;
  }
  const params = new URLSearchParams({ url: item.url });
  if (filename) {
    params.set("filename", filename);
  }
  return `/api/media?${params.toString()}`;
}

function posterUrl(item) {
  const params = new URLSearchParams({ url: item.url });
  return `/api/video-poster?${params.toString()}`;
}

function compactQualityText(item) {
  const size = formatSize(item.width, item.height);
  const codec = item.codec || "";
  if (size !== "未知" && codec) {
    return `${size} ${codec}`;
  }
  return codec || item.format || "";
}

function formatSize(width, height) {
  return width && height ? `${width} × ${height}` : "未知";
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function escapeAttribute(value) {
  return escapeHtml(value);
}
