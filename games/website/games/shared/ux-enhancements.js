(function () {
  "use strict";

  const ONBOARDING_VERSION = "v1";
  const TOLERANCE_KEY = NG.prefix+"tolerance";
  const CHANGE_KEY = NG.prefix+"lastChange";
  const CONFIG = {
    balloon: {
      buttonId: "balloon-start",
      viewId: "view-balloon",
      title: "控制大师 · 10秒入门",
      video: "../shared/onboarding-balloon.webm",
      storageKey: NG.prefix+`neurogrip.onboarding.${ONBOARDING_VERSION}.balloon`,
    },
    rhythm: {
      buttonId: "rhythm-start",
      viewId: "view-rhythm",
      title: "节奏大师 · 10秒入门",
      video: "../shared/onboarding-rhythm.webm",
      storageKey: NG.prefix+`neurogrip.onboarding.${ONBOARDING_VERSION}.rhythm`,
    },
  };

  const $ = (selector) => document.querySelector(selector);
  function injectStyles() {
    if ($("#ux-enhancement-styles")) return;
    const style = document.createElement("style");
    style.id = "ux-enhancement-styles";
    style.textContent = `
      #onboarding-dialog{width:min(920px,calc(100vw - 28px));max-height:calc(100dvh - 24px);padding:0;overflow:hidden;color:var(--ink,#132d3c);background:#fff;border:0;border-radius:22px;box-shadow:0 28px 90px rgba(10,31,45,.38)}
      #onboarding-dialog::backdrop{background:rgba(8,26,38,.72);backdrop-filter:blur(5px)}
      .onboarding-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;padding:20px 24px 12px}
      .onboarding-head small{display:block;color:var(--coral,#b84a36);font-size:9px;font-weight:800;letter-spacing:1.5px}.onboarding-head h2{margin:4px 0 0;font-family:Georgia,"Noto Serif SC",serif;font-size:23px}
      .onboarding-close{width:34px;height:34px;color:#547080;font-size:21px;background:#edf4f7;border:0;border-radius:50%;cursor:pointer}
      .onboarding-video-wrap{margin:0 16px;overflow:hidden;background:#102635;border-radius:16px;aspect-ratio:16/9}.onboarding-video-wrap video{display:block;width:100%;height:100%;object-fit:contain;background:#102635}
      .onboarding-copy{padding:13px 24px 5px;color:var(--muted,#667b89);font-size:11px;line-height:1.6}
      .onboarding-actions{display:flex;justify-content:flex-end;align-items:center;gap:8px;padding:10px 24px 20px}.onboarding-progress{margin-right:auto;color:var(--muted,#667b89);font-size:10px}
      .onboarding-button{padding:9px 14px;color:var(--teal,#246b8a);font-size:11px;font-weight:750;background:#fff;border:1px solid color-mix(in srgb,var(--teal,#246b8a) 36%,transparent);border-radius:10px;cursor:pointer}.onboarding-button.primary{color:#fff;background:var(--teal,#246b8a);border-color:var(--teal,#246b8a)}.onboarding-button:disabled{opacity:.45;cursor:not-allowed}
      #balloon-difficulty-card{margin-top:16px;padding:13px 14px;color:var(--ink,#132d3c);background:color-mix(in srgb,var(--mint,#dceef8) 54%,white);border:1px solid color-mix(in srgb,var(--teal,#246b8a) 20%,transparent);border-radius:13px}
      #balloon-difficulty-card .difficulty-head{display:flex;align-items:center;justify-content:space-between;gap:8px}#balloon-difficulty-card strong{font-size:11px}#balloon-difficulty-card .difficulty-level{padding:4px 8px;color:#fff;font-size:9px;font-weight:750;background:var(--teal,#246b8a);border-radius:999px}
      #balloon-difficulty-card .difficulty-range{margin-top:8px;font-family:Georgia,serif;font-size:18px}#balloon-difficulty-card p{margin:5px 0 0;color:var(--muted,#667b89);font-size:9px;line-height:1.55}#balloon-difficulty-card .difficulty-rule{padding-top:6px;color:var(--teal,#246b8a);border-top:1px dashed color-mix(in srgb,var(--teal,#246b8a) 23%,transparent)}
      .onboarding-replay{padding:0 10px!important;min-height:38px!important;font-size:10px!important}
      #ux-calibration-nav{text-decoration:none}
      @media(max-width:600px){.onboarding-head{padding:16px 16px 10px}.onboarding-head h2{font-size:19px}.onboarding-copy{padding:10px 16px 4px}.onboarding-actions{flex-wrap:wrap;padding:8px 16px 16px}.onboarding-progress{flex-basis:100%}}
    `;
    document.head.append(style);
  }

  function injectReplayButtons() {
    for (const [gameId, config] of Object.entries(CONFIG)) {
      const view = document.getElementById(config.viewId);
      const actions = view?.querySelector(".toolbar-actions");
      if (!actions || actions.querySelector(`[data-onboarding="${gameId}"]`)) continue;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "button ghost onboarding-replay";
      button.dataset.onboarding = gameId;
      button.textContent = "10秒引导";
      button.addEventListener("click", () => showOnboarding(gameId, { autoStart: false }));
      actions.prepend(button);
    }
    const nav = $(".nav");
    if (nav && !$("#ux-calibration-nav")) {
      const link = document.createElement("a");
      link.id = "ux-calibration-nav";
      link.className = "nav-item";
      link.href = "../shared/calibration.html";
      link.innerHTML = '<span class="nav-icon">◎</span><span>握力测量</span>';
      nav.append(link);
    }
  }

  let activeOnboarding = null;

  function showOnboarding(gameId, { autoStart = false } = {}) {
    const config = CONFIG[gameId];
    if (!config) return;
    $("#onboarding-dialog")?.remove();
    activeOnboarding = { gameId, autoStart };
    const dialog = document.createElement("dialog");
    dialog.id = "onboarding-dialog";dialog.setAttribute("aria-label",config.title);
    dialog.innerHTML = `
      <div class="onboarding-head"><div><small>10秒入门</small><h2>${config.title}</h2></div><button class="onboarding-close" type="button" aria-label="关闭引导">×</button></div>
      <div class="onboarding-video-wrap"><video id="onboarding-video" src="${config.video}" controls playsinline preload="auto"></video></div>
      <div class="onboarding-copy">${gameId==="balloon"?"按住上箭头加力升空，再用下箭头或滑杆调节，累计保持在目标区三秒。":"四拍预备后，按空格握紧。短音轻按，长音保持到结束再松开。"}</div>
      <div class="onboarding-actions"><span class="onboarding-progress" id="onboarding-progress">大约10秒</span><button class="onboarding-button" id="onboarding-later" type="button">暂时不练</button><button class="onboarding-button primary" id="onboarding-continue" type="button" disabled>看完后开始训练</button></div>
    `;
    document.body.append(dialog);
    const video = dialog.querySelector("video");
    const continueButton = dialog.querySelector("#onboarding-continue");
    const progress = dialog.querySelector("#onboarding-progress");
    let completed = false;
    const cleanup = () => {
      dialog.close();dialog.remove();
      activeOnboarding = null;
    };
    const complete = () => {
      completed = true;
      continueButton.disabled = false;
      progress.textContent = "引导已完成";
      NG.store.setItem(config.storageKey, "watched");
    };
    const durationOf = () => Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 10;
    video.addEventListener("loadedmetadata", () => {
      progress.textContent = `大约${Math.max(1, Math.round(durationOf()))}秒`;
    });
    video.addEventListener("ended", complete);
    video.addEventListener("timeupdate", () => {
      const duration = durationOf();
      if (!completed && video.currentTime >= duration - 0.2) complete();
      if (!completed) progress.textContent = `还剩${Math.max(1, Math.ceil(duration - video.currentTime))}秒`;
    });
    video.addEventListener("error", () => {
      progress.textContent = "视频不可用，请阅读上方文字说明";
    });
    dialog.querySelector(".onboarding-close").addEventListener("click", cleanup);
    dialog.querySelector("#onboarding-later").addEventListener("click", cleanup);
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      cleanup();
    });
    continueButton.addEventListener("click", () => {
      if (!completed) return;
      const shouldStart = autoStart;
      cleanup();
      if(shouldStart)document.getElementById(config.buttonId)?.click();
    });
    const skip=document.createElement('button')
    skip.type='button';skip.className='onboarding-button';skip.textContent=autoStart?'跳过并开始':'关闭说明'
    skip.onclick=()=>{complete();continueButton.click()}
    continueButton.before(skip)
    dialog.showModal();
    setTimeout(() => {
      video.muted = true;
      video.play().catch(() => {
        progress.textContent = "请点击视频播放";
      });
    }, 80);
  }

  function interceptFirstStart() {
    if (new URLSearchParams(location.search).has("session_id")) return;
    document.addEventListener(
      "click",
      (event) => {
        const button = event.target.closest("#balloon-start, #rhythm-start");
        if (!button) return;
        const gameId = button.id === "balloon-start" ? "balloon" : "rhythm";
        const config = CONFIG[gameId];
        if (NG.store.getItem(config.storageKey) === "watched") return;
        event.preventDefault();
        event.stopImmediatePropagation();
        showOnboarding(gameId, { autoStart: true });
      },
      true,
    );
  }

  function readDifficulty() {
    const tolerance = Math.max(0.1, Math.min(0.18, Number(NG.store.getItem(TOLERANCE_KEY)) || 0.14));
    const recognition = tolerance + 0.035;
    const level = tolerance <= 0.1 ? "进阶" : tolerance <= 0.14 ? "标准" : "入门";
    return {
      tolerance,
      recognition,
      level,
      low: Math.max(0, 0.5 - recognition) * 100,
      high: Math.min(1, 0.5 + recognition) * 100,
    };
  }

  function changeExplanation() {
    let change = null;
    try { change = JSON.parse(NG.store.getItem(CHANGE_KEY) || "null"); } catch {}
    if (!change) return "这是初始标准设置。完成一局后，系统只会为下一局调整目标范围。";
    return change.direction === "narrow"
      ? "上一局得分较高，所以下一局目标的上下限各向内收了2个百分点。"
      : "上一局得分较低，所以下一局目标的上下限各向外放了2个百分点。";
  }

  function injectDifficultyCard() {
    const hud = $("#view-balloon .hud-card");
    if (!hud || $("#balloon-difficulty-card")) return;
    const card = document.createElement("div");
    card.id = "balloon-difficulty-card";
    card.innerHTML = `
      <div class="difficulty-head"><strong>本局难度说明</strong><span class="difficulty-level" id="balloon-difficulty-level">标准</span></div>
      <div class="difficulty-range" id="balloon-difficulty-range">目标范围 32.5%–67.5%</div>
      <p id="balloon-difficulty-reason"></p>
      <p class="difficulty-rule">调整规则：一局得分达到85分或以上，下一局目标上下限各向内收2个百分点；低于60分，下一局上下限各向外放2个百分点。本局开始后不会中途改变难度。</p>
    `;
    const tip = hud.querySelector(".hud-tip");
    hud.insertBefore(card, tip || null);
    updateDifficultyCard();
  }

  function updateDifficultyCard() {
    const card = $("#balloon-difficulty-card");
    if (!card) return;
    const value = readDifficulty();
    $("#balloon-difficulty-level").textContent = value.level;
    $("#balloon-difficulty-range").textContent = `本局目标范围 ${value.low.toFixed(1)}%–${value.high.toFixed(1)}%`;
    $("#balloon-difficulty-reason").textContent = changeExplanation();
  }

  function init() {
    injectStyles();
    injectReplayButtons();
    interceptFirstStart();
    injectDifficultyCard();
    setInterval(updateDifficultyCard, 500);
    window.addEventListener("storage", updateDifficultyCard);
  }

  window.ngOnboarding = { show: showOnboarding, reset(gameId) { NG.store.removeItem(CONFIG[gameId].storageKey); } };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
