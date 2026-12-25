(function () {
  "use strict";

  const DB_NAME = "NeuroGripCurveDB.v2."+encodeURIComponent(NG.owner);
  const DB_VERSION = 1;
  const STORE = "curves";
  
  const MAX_SELECTED = 4;
  const COLORS = ["#246b8a", "#ef795d", "#4e9dbb", "#f2bd6b"];
  const GAME_NAMES = {
    balloon_flight: "热气球游戏",
    rhythm_training: "音乐节奏游戏",
  };

  let databasePromise = null;
  let initialized = false;
  let records = [];
  let selected = [];
  let message = "";

  const $ = (selector) => document.querySelector(selector);
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  function openDatabase() {
    if (!databasePromise) {
      databasePromise = new Promise((resolve, reject) => {
        if (!("indexedDB" in window)) {
          reject(new Error("当前浏览器不支持IndexedDB"));
          return;
        }
        const request = indexedDB.open(DB_NAME, DB_VERSION);
        request.onupgradeneeded = () => {
          const db = request.result;
          const store = db.objectStoreNames.contains(STORE)
            ? request.transaction.objectStore(STORE)
            : db.createObjectStore(STORE, { keyPath: "id" });
          if (!store.indexNames.contains("startedAt")) store.createIndex("startedAt", "startedAt");
          if (!store.indexNames.contains("gameId")) store.createIndex("gameId", "gameId");
        };
        request.onblocked=()=>reject(new Error("请关闭旧版标签页后重试"))
        request.onsuccess = () => {request.result.onversionchange=()=>{request.result.close();databasePromise=null};resolve(request.result)};
        request.onerror = () => reject(request.error || new Error("无法打开曲线数据库"));
      });
    }
    return databasePromise.catch(e=>{databasePromise=null;throw e});
  }

  function requestResult(request) {
    return new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error || new Error("数据库操作失败"));
    });
  }

  function transactionDone(transaction) {
    return new Promise((resolve, reject) => {
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => reject(transaction.error || new Error("数据库事务失败"));
      transaction.onabort = () => reject(transaction.error || new Error("数据库事务已取消"));
    });
  }

  function cleanSamples(input) {
    if (!Array.isArray(input)) return [];
    const samples = input
      .map((item) => {
        if (Array.isArray(item)) return [Number(item[0]), Number(item[1])];
        return [Number(item.t ?? item.time_ms), Number(item.pressure)];
      })
      .filter(([time, pressure]) => Number.isFinite(time) && Number.isFinite(pressure) && pressure >= 0 && pressure <= 1)
      .sort((a, b) => a[0] - b[0]);
    const deduplicated = [];
    for (const sample of samples) {
      if (!deduplicated.length || sample[0] > deduplicated.at(-1)[0]) deduplicated.push(sample);
    }
    return deduplicated;
  }

  function fingerprint(gameId, samples) {
    let hash = 2166136261;
    const text = `${samples.length}:${samples[0]?.[0]}:${samples.at(-1)?.[0]}:${samples
      .slice(0, 64)
      .map((sample) => `${sample[0]},${sample[1].toFixed(4)}`)
      .join(";")}`;
    for (let index = 0; index < text.length; index += 1) {
      hash ^= text.charCodeAt(index);
      hash = Math.imul(hash, 16777619);
    }
    return `${gameId}:import:${(hash >>> 0).toString(16)}`;
  }

  async function record(data, result, session) {
    try {
      if (!data || !GAME_NAMES[data.game_id]) return null;
      if(data.userId && data.userId!==NG.owner)throw Error("档案不匹配")
      const samples=cleanSamples(data.fullSamples||data.samples)
      if (!samples.length) return null;
      const sessionId = data.session_id || session?.id || "";
      const id = data.attemptId || (sessionId ? `${data.game_id}:${sessionId}` : fingerprint(data.game_id, samples));
      const durationMs = samples.at(-1)[0] - samples[0][0];
      const stored = {
        id,
        sessionId,userId:NG.owner,finished:data.finished!==false,
        gameId: data.game_id,
        startedAt: data.startedAt || session?.startedAt || new Date().toISOString(),
        recordedAt: new Date().toISOString(),
        source: data.source || "unknown",
        storage:data.finished===false?"partial":"full",
        originalScore: Number.isFinite(Number(data.originalScore ?? session?.score))
          ? Number(data.originalScore ?? session?.score)
          : null,
        ftScore: Number.isFinite(Number(result?.score)) ? Number(result.score) : null,
        durationMs,
        target: Number.isFinite(Number(data.target)) ? Number(data.target) : null,
        tolerance: Number.isFinite(Number(data.tolerance)) ? Number(data.tolerance) : null,
        data: {
          ...data,
          scoreSamples:data.finished===false?[]:data.samples,
          samples,fullSamples:undefined,
          quality:data.fullSamples?.map(p=>p[2]),
          notes: Array.isArray(data.notes) ? data.notes : undefined,
        },
        result: result || null,
        schemaVersion: 2,
      };
      const db = await openDatabase();
      const transaction = db.transaction(STORE, "readwrite");
      const table=transaction.objectStore(STORE)
      const read=table.get(id)
      read.onsuccess=()=>{
        const prev=read.result
        if(prev && !stored.finished && (prev.finished || prev.data.samples.length>samples.length))return
        table.put(stored)
      }
      await transactionDone(transaction);
      if(data.reason!=="checkpoint")window.dispatchEvent(new CustomEvent("ng-curve-db-updated", { detail: { id } }));
      return stored;
    } catch (error) {
      console.warn("曲线数据库写入失败", error);
      return null;
    }
  }

  async function listRecords() {
    const db = await openDatabase();
    const transaction = db.transaction(STORE, "readonly");
    const all = await requestResult(transaction.objectStore(STORE).getAll());
    return all.sort((a, b) => new Date(b.startedAt) - new Date(a.startedAt));
  }

  function summarize(recordItem) {
    const samples = recordItem.data.samples;
    const pressures = samples.map((sample) => sample[1]);
    const mean = pressures.reduce((sum, value) => sum + value, 0) / pressures.length;
    const variance = pressures.reduce((sum, value) => sum + (value - mean) ** 2, 0) / pressures.length;
    const sd = Math.sqrt(variance);
    const durationMs = samples.at(-1)[0] - samples[0][0];
    let targetPct = null;
    if (recordItem.target != null && recordItem.tolerance != null) {
      let total = 0;
      let inside = 0;
      for (let index = 0; index < samples.length; index += 1) {
        const dt = index === 0 ? 0 : samples[index][0] - samples[index - 1][0];
        total += dt;
        if (Math.abs(samples[index][1] - recordItem.target) <= recordItem.tolerance + 1e-9) inside += dt;
      }
      if (total > 0) targetPct = (inside / total) * 100;
    }
    return {
      samples: samples.length,
      durationMs,
      meanPct: mean * 100,
      sdPct: sd * 100,
      cvPct: mean > 0 ? (sd / mean) * 100 : 0,
      minPct: pressures.reduce((m,p)=>Math.min(m,p),1) * 100,
      maxPct: pressures.reduce((m,p)=>Math.max(m,p),0) * 100,
      targetPct,
    };
  }

  function normalizedSeries(recordItem, count = 101) {
    const samples = recordItem.data.samples;
    const start = samples[0][0];
    const end = samples.at(-1)[0];
    const span = Math.max(1, end - start);
    const output = [];
    let cursor = 0;
    for (let index = 0; index < count; index += 1) {
      const time = start + (span * index) / (count - 1);
      while (cursor < samples.length - 2 && samples[cursor + 1][0] < time) cursor += 1;
      const [t0, p0] = samples[cursor];
      const [t1, p1] = samples[Math.min(cursor + 1, samples.length - 1)];
      const ratio = t1 === t0 ? 0 : Math.max(0, Math.min(1, (time - t0) / (t1 - t0)));
      output.push(p0 + (p1 - p0) * ratio);
    }
    return output;
  }

  function compareSeries(first, second) {
    const a = normalizedSeries(first);
    const b = normalizedSeries(second);
    const differences = a.map((value, index) => b[index] - value);
    const meanShiftPct = (differences.reduce((sum, value) => sum + value, 0) / differences.length) * 100;
    const madPct = (differences.reduce((sum, value) => sum + Math.abs(value), 0) / differences.length) * 100;
    const rmsePct = Math.sqrt(differences.reduce((sum, value) => sum + value ** 2, 0) / differences.length) * 100;
    const meanA = a.reduce((sum, value) => sum + value, 0) / a.length;
    const meanB = b.reduce((sum, value) => sum + value, 0) / b.length;
    let numerator = 0;
    let varianceA = 0;
    let varianceB = 0;
    for (let index = 0; index < a.length; index += 1) {
      numerator += (a[index] - meanA) * (b[index] - meanB);
      varianceA += (a[index] - meanA) ** 2;
      varianceB += (b[index] - meanB) ** 2;
    }
    const correlation = varianceA > 0 && varianceB > 0 ? numerator / Math.sqrt(varianceA * varianceB) : null;
    return { meanShiftPct, madPct, rmsePct, correlation };
  }

  function adviceForRecord(recordItem, summary) {
    if (recordItem.result?.error) {
      return ["这一局的过程数据不完整。下一次先完成整个训练，再查看曲线和对比结果。"];
    }
    if (recordItem.gameId === "balloon_flight") {
      const advice = [];
      const shift = summary.meanPct - (recordItem.target == null ? 50 : recordItem.target * 100);
      if (shift < -5) advice.push("平均握力偏低。下一次可以先稍微多握一点，再努力保持稳定。");
      else if (shift > 5) advice.push("平均握力偏高。下一次尝试用更轻的力度，只要热气球还在目标区就可以。");
      else advice.push("平均握力比较接近目标。下一次重点是让保持过程更平稳。");
      if (summary.sdPct > 12) advice.push("保持时压力上下波动较大。可以先缩短保持时间，让曲线更平缓后再延长时间。");
      if (summary.targetPct != null && summary.targetPct < 70) advice.push("这次有较多时间离开了目标区。下一次看到提示后，小幅增加或减小握力，不要一次调得太多。");
      return advice;
    }
    const metrics = recordItem.result?.metrics || [];
    const metric = (part) => metrics.find((item) => item.name.includes(part))?.value;
    const missed = metric("漏握");
    const incomplete = metric("长按未完成");
    const release = metric("松手");
    const variation = metric("时序标准差");
    const advice = [];
    if (missed > 0) advice.push("这一次漏掉了一些握紧提示。下一次先听清四拍预备拍，看到音符到达识别线时再握紧。");
    if (incomplete > 0) advice.push("有些长音没有完整保持到结束。下一次只在音符接近结束时慢慢松手。");
    if (release > 120) advice.push("松手时机还不够准确。可以在心里默数到音符最后一拍，再开始松开。");
    if (variation > 80) advice.push("每一次握紧的时间差别较大。下一次先放慢节奏，优先做到每拍都跟得上。");
    if (!advice.length) advice.push("这一次节奏和松手都比较稳定。下一次可以保持相同速度，继续减少动作之间的波动。");
    return advice.slice(0, 3);
  }

  async function removeAll() {
    const db = await openDatabase();
    const transaction = db.transaction(STORE, "readwrite");
    transaction.objectStore(STORE).clear();
    await transactionDone(transaction);
    selected = [];
    window.dispatchEvent(new CustomEvent("ng-curve-db-updated", { detail: { cleared: true } }));
  }

  function formatDate(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime())
      ? "时间未知"
      : new Intl.DateTimeFormat("zh-CN", {
          month: "2-digit",
          day: "2-digit",
          hour: "2-digit",
          minute: "2-digit",
          hour12: false,
        }).format(date);
  }

  function formatSeconds(ms) {
    return `${(ms / 1000).toFixed(1)} s`;
  }

  function sourceName(source) {
    return source === "platform" ? "平台" : source === "sim" ? "模拟" : source === "sensor" ? "设备" : source === "legacy" ? "旧记录" : "导入";
  }

  function downsampleForChart(samples, maximum = 1600) {
    if (samples.length <= maximum) return samples;
    const stride = (samples.length - 1) / (maximum - 1);
    return Array.from({ length: maximum }, (_, index) => samples[Math.round(index * stride)]);
  }

  function drawChart() {
    const canvas = $("#curve-db-chart");
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(rect.width * dpr);
    canvas.height = Math.round(rect.height * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const width = rect.width;
    const height = rect.height;
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, width, height);
    const plot = { left: 48, top: 20, right: width - 18, bottom: height - 34 };
    const plotWidth = plot.right - plot.left;
    const plotHeight = plot.bottom - plot.top;
    const y = (pressure) => plot.bottom - pressure * plotHeight;

    const chosen = selected
      .map((id) => records.find((item) => item.id === id))
      .filter(Boolean);
    const mode = $("#curve-db-mode")?.value || "normalized";

    if (chosen.length && chosen[0].target != null && chosen[0].tolerance != null) {
      const low = Math.max(0, chosen[0].target - chosen[0].tolerance);
      const high = Math.min(1, chosen[0].target + chosen[0].tolerance);
      ctx.fillStyle = "rgba(242, 189, 107, 0.22)";
      ctx.fillRect(plot.left, y(high), plotWidth, y(low) - y(high));
    }

    ctx.strokeStyle = "#d9e4e9";
    ctx.fillStyle = "#738895";
    ctx.lineWidth = 1;
    ctx.font = '10px "PingFang SC", "Microsoft YaHei", sans-serif';
    ctx.textAlign = "right";
    for (let index = 0; index <= 4; index += 1) {
      const pressure = index / 4;
      const yy = y(pressure);
      ctx.beginPath();
      ctx.moveTo(plot.left, yy);
      ctx.lineTo(plot.right, yy);
      ctx.stroke();
      ctx.fillText(`${Math.round(pressure * 100)}%`, plot.left - 7, yy + 3);
    }
    ctx.textAlign = "center";
    for (let index = 0; index <= 4; index += 1) {
      const xx = plot.left + (plotWidth * index) / 4;
      ctx.fillText(mode === "normalized" ? `${index * 25}%` : `${Math.round((chosen.at(-1)?.durationMs || 0) * index / 4000)}s`, xx, height - 12);
    }

    if (!chosen.length) {
      ctx.fillStyle = "#738895";
      ctx.font = '13px "PingFang SC", "Microsoft YaHei", sans-serif';
      ctx.textAlign = "center";
      ctx.fillText("从左侧选择2–4条曲线进行对比", plot.left + plotWidth / 2, plot.top + plotHeight / 2);
      return;
    }

    const maxDuration = Math.max(...chosen.map((item) => item.durationMs), 1);
    chosen.forEach((recordItem, index) => {
      const samples = downsampleForChart(recordItem.data.samples);
      const start = samples[0][0];
      const span = Math.max(1, samples.at(-1)[0] - start);
      ctx.strokeStyle = COLORS[index % COLORS.length];
      ctx.lineWidth = index === 0 ? 3 : 2.4;
      ctx.lineJoin = "round";
      ctx.beginPath();
      samples.forEach(([time, pressure], sampleIndex) => {
        const progress = (time - start) / span;
        const xx = plot.left + (mode === "normalized" ? progress : (time - start) / maxDuration) * plotWidth;
        const yy = y(pressure);
        if (sampleIndex === 0) ctx.moveTo(xx, yy);
        else ctx.lineTo(xx, yy);
      });
      ctx.stroke();
    });
  }

  function renderLegend() {
    const legend = $("#curve-db-legend");
    if (!legend) return;
    legend.replaceChildren();
    selected.forEach((id, index) => {
      const item = records.find((recordItem) => recordItem.id === id);
      if (!item) return;
      const chip = document.createElement("div");
      chip.className = "curve-db-legend-item";
      const swatch = document.createElement("i");
      swatch.style.background = COLORS[index % COLORS.length];
      const text = document.createElement("span");
      text.textContent = `${GAME_NAMES[item.gameId]} · ${formatDate(item.startedAt)}`;
      chip.append(swatch, text);
      legend.append(chip);
    });
  }

  function renderAnalysis() {
    const panel = $("#curve-db-panel");
    if (!panel) return;
    const chosen = selected.map((id) => records.find((item) => item.id === id)).filter(Boolean);
    const summaryHost = $("#curve-db-summary");
    const detailHost = $("#curve-db-detail");
    const adviceHost = $("#curve-db-advice");
    const warning = $("#curve-db-warning");
    summaryHost.replaceChildren();
    detailHost.replaceChildren();
    adviceHost.replaceChildren();
    warning.textContent = "";

    if (chosen.length < 2) {
      const card = document.createElement("div");
      card.className = "curve-db-empty";
      card.textContent = "至少选择2条曲线，才能比较平均压力差、整体差异和变化趋势相似度。";
      detailHost.append(card);
    } else {
      const first = chosen[0];
      const comparison = compareSeries(first, chosen[1]);
      const cards = [
        ["平均压力高低", `${comparison.meanShiftPct >= 0 ? "高 " : "低 "}${Math.abs(comparison.meanShiftPct).toFixed(1)} 个百分点`],
        ["平均相差多少", `${comparison.madPct.toFixed(1)} 个百分点`],
        ["整体曲线差异", `${comparison.rmsePct.toFixed(1)} 个百分点`],
        ["变化趋势相似度", comparison.correlation == null ? "无法比较" : `${Math.round(Math.max(0, comparison.correlation) * 100)}%`],
      ];
      cards.forEach(([label, value]) => {
        const card = document.createElement("div");
        const span = document.createElement("span");
        const strong = document.createElement("strong");
        span.textContent = label;
        strong.textContent = value;
        card.append(span, strong);
        summaryHost.append(card);
      });
      if (new Set(chosen.map((item) => item.gameId)).size > 1) {
        warning.textContent = "当前选择跨越两款游戏。两组压力任务与时间结构不同，只建议比较曲线形态，不建议直接比较原始游戏分数或作出临床结论。";
      }
      const adviceBox = document.createElement("div");
      adviceBox.className = "curve-db-advice-box";
      const adviceTitle = document.createElement("strong");
      adviceTitle.textContent = "下一步怎么做";
      const comparisonAdvice = document.createElement("p");
      if (new Set(chosen.map((item) => item.gameId)).size > 1) {
        comparisonAdvice.textContent = "这两局来自不同游戏。请先分别和同款游戏的历史曲线比较；如果要比较压力控制，建议下一次固定同一游戏、同一只手和相同难度。";
      } else if (comparison.correlation != null && comparison.correlation < 0) {
        comparisonAdvice.textContent = "两次曲线的变化方向不太一致。下一次请保持相同任务、手侧和难度，再比较一次。";
      } else if (comparison.rmsePct > 25) {
        comparisonAdvice.textContent = "两次曲线差异较明显。下一次先把目标放慢、放稳，重点让每一次动作更接近。";
      } else if (comparison.rmsePct < 10) {
        comparisonAdvice.textContent = "两次曲线已经比较接近。下一次可以保持当前条件，观察这种稳定表现能否再次出现。";
      } else {
        comparisonAdvice.textContent = "两次曲线有一定差异。下一次继续保持相同条件，重点减少压力波动或松手时间差。";
      }
      adviceBox.append(adviceTitle, comparisonAdvice);
      adviceHost.append(adviceBox);
    }

    chosen.forEach((item) => {
      const summary = summarize(item);
      const row = document.createElement("div");
      row.className = "curve-db-detail-row";
      const title = document.createElement("strong");
      title.textContent = `${GAME_NAMES[item.gameId]} · ${formatDate(item.startedAt)}`;
      const values = document.createElement("span");
      values.textContent = [
        `时长 ${formatSeconds(summary.durationMs)}`,
        `平均 ${summary.meanPct.toFixed(1)}%`,
        `压力波动 ${summary.sdPct.toFixed(1)}%`,
        `相对波动 ${summary.cvPct.toFixed(1)}%`,
        `范围 ${summary.minPct.toFixed(0)}%–${summary.maxPct.toFixed(0)}%`,
        summary.targetPct == null ? null : `目标区 ${summary.targetPct.toFixed(1)}%`,
        item.ftScore == null ? null : `表现分 ${item.ftScore}`,
      ]
        .filter(Boolean)
        .join(" · ");
      row.append(title, values);
      detailHost.append(row);
      const personalAdvice = document.createElement("p");
      personalAdvice.className = "curve-db-personal-advice";
      personalAdvice.textContent = `下一步：${adviceForRecord(item, summary).join(" ")}`;
      row.append(personalAdvice);
    });
    renderLegend();
    requestAnimationFrame(drawChart);
  }

  function renderRecords() {
    const list = $("#curve-db-records");
    if (!list) return;
    const balloonCount = records.filter((item) => item.gameId === "balloon_flight").length;
    const rhythmCount = records.filter((item) => item.gameId === "rhythm_training").length;
    $("#curve-db-count").textContent = String(records.length);
    $("#curve-db-balloon-count").textContent = String(balloonCount);
    $("#curve-db-rhythm-count").textContent = String(rhythmCount);
    $("#curve-db-full-count").textContent = String(records.filter((item) => item.storage === "full").length);
    $("#curve-db-note").textContent = message;
    list.replaceChildren();
    if (!records.length) {
      const empty = document.createElement("div");
      empty.className = "curve-db-empty";
      empty.textContent = "这里还没有训练记录。完成任一游戏后，压力曲线会自动保存。";
      list.append(empty);
    }
    records.forEach((item) => {
      const order = selected.indexOf(item.id);
      const label = document.createElement("label");
      label.className = `curve-db-record ${order >= 0 ? "selected" : ""}`;
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = order >= 0;checkbox.disabled=!item.finished;
      checkbox.dataset.recordId = item.id;
      checkbox.addEventListener("change", () => {
        if (checkbox.checked) {
          if (selected.length >= MAX_SELECTED) {
            checkbox.checked = false;
            message = `最多选择${MAX_SELECTED}条曲线进行同屏对比。`;
            $("#curve-db-note").textContent = message;
            return;
          }
          selected.push(item.id);
        } else {
          selected = selected.filter((id) => id !== item.id);
        }
        message = "";
        renderRecords();
        list.querySelectorAll("input")[records.indexOf(item)]?.focus({preventScroll:true});
      });
      const content = document.createElement("span");
      const title = document.createElement("strong");
      title.textContent = `${GAME_NAMES[item.gameId]} · ${formatDate(item.startedAt)}`;
      const meta = document.createElement("small");
      const summary = summarize(item);
      meta.textContent = [
        `${summary.samples}点`,
        formatSeconds(summary.durationMs),
        sourceName(item.source),
        item.finished ? "全程曲线" : "未完成 · 仅回看",
        item.ftScore == null ? null : `表现分 ${item.ftScore}`,
      ]
        .filter(Boolean)
        .join(" · ");
      content.append(title, meta);
      const index = document.createElement("b");
      index.textContent = order >= 0 ? String(order + 1) : "";
      index.style.background = order >= 0 ? COLORS[order % COLORS.length] : "transparent";
      label.append(checkbox, content, index);
      list.append(label);
    });
    renderAnalysis();
  }

  async function refresh() {
    try {
      records = await listRecords();
      window.ngMonitor?.update(records);
      selected = selected.filter((id) => records.some((item) => item.id === id));
      renderRecords();
    } catch (error) {
      window.ngMonitor?.failed();message = `无法读取曲线数据库：${error.message}`;
      renderRecords();
    }
  }

  async function exportDatabase() {
    try{records=await listRecords()}catch{NG.status("读取失败，请重试");return}
    const payload = {
      schema: "NeuroGripCurveDB",
      version: 2, userId:NG.owner,
      exportedAt: new Date().toISOString(),
      recordCount: records.length,
      records,
    };
    const link = document.createElement("a");
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" }));
    link.href = url;
    link.download = `NeuroGrip-CurveDB-${Date.now()}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  function openDeleteDialog() {
    if (!records.length) {
      message = "当前没有可以清空的训练曲线。";
      renderRecords();
      return;
    }
    const dialog = document.createElement("dialog");
    dialog.id = "curve-db-delete-dialog";dialog.setAttribute("aria-label","清空当前档案的曲线");
    document.body.append(dialog);
    const close = () => dialog.remove();
    const count = records.length;

    const showFirstConfirmation = () => {
      dialog.innerHTML = `
        <p class="curve-db-delete-step">第1次确认</p>
        <h3>确定要清空本档案全部训练曲线吗？</h3>
        <p>当前共有 <strong>${count}</strong> 条压力曲线。清空后，曲线、对比记录和后台分析结果都无法恢复。</p>
        <p>原有游戏结束页和历史摘要不会一起删除。</p>
        <div class="curve-db-delete-actions"><button type="button" class="curve-db-btn" data-action="cancel">取消</button><button type="button" class="curve-db-btn primary" data-action="continue">我了解，继续</button></div>
      `;
      dialog.querySelector('[data-action="cancel"]').addEventListener("click", close);
      dialog.querySelector('[data-action="continue"]').addEventListener("click", showSecondConfirmation);
    };

    const showSecondConfirmation = () => {
      dialog.innerHTML = `
        <p class="curve-db-delete-step">第2次确认</p>
        <h3>最后确认：永久删除 ${count} 条记录</h3>
        <p>这一步不能撤销，也不能从浏览器内存中找回。请在下方输入“确认清空”后再继续。</p>
        <label class="curve-db-delete-confirm">输入“确认清空”<input type="text" autocomplete="off" placeholder="确认清空"></label>
        <p class="curve-db-delete-error" role="alert"></p>
        <div class="curve-db-delete-actions"><button type="button" class="curve-db-btn" data-action="back">返回上一步</button><button type="button" class="curve-db-btn danger" data-action="delete" disabled>永久清空</button></div>
      `;
      const input = dialog.querySelector("input");
      const deleteButton = dialog.querySelector('[data-action="delete"]');
      const error = dialog.querySelector(".curve-db-delete-error");
      input.addEventListener("input", () => {
        const matches = input.value.trim() === "确认清空";
        deleteButton.disabled = !matches;
        error.textContent = input.value && !matches ? "文字不一致，请完整输入“确认清空”。" : "";
      });
      dialog.querySelector('[data-action="back"]').addEventListener("click", showFirstConfirmation);
      deleteButton.addEventListener("click", async () => {
        if (input.value.trim() !== "确认清空") return;
        deleteButton.disabled = true;
        try{await removeAll();NG.rec.clearBackup()}catch{error.textContent="清空失败，请重试";deleteButton.disabled=false;return}
        close();
        message = "全部压力曲线记录已清空。";
        await refresh();
      });
      setTimeout(() => input.focus(), 0);
    };

    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      close();
    });
    showFirstConfirmation();
    dialog.showModal();
  }

  function createPanel() {
    const logs = $("#view-logs");
    if (!logs || $("#curve-db-panel")) return;
    const style = document.createElement("style");
    style.textContent = `
      #curve-db-panel{margin:15px 0;padding:22px;background:var(--surface,#fff);border:1px solid rgba(36,107,138,.13);border-radius:20px;box-shadow:0 12px 36px rgba(32,65,80,.06);color:var(--ink,#17302d)}
      .curve-db-head{display:flex;align-items:flex-start;justify-content:space-between;gap:18px}
      .curve-db-head h3{margin:0;font-family:Georgia,"Noto Serif SC",serif;font-size:20px}
      .curve-db-head p{margin:6px 0 0;color:var(--muted,#6e817d);font-size:10px;line-height:1.55}
      .curve-db-actions{display:flex;gap:7px;flex-wrap:wrap;justify-content:flex-end}
      .curve-db-btn{padding:8px 11px;color:var(--teal,#246b8a);font-size:10px;font-weight:700;background:transparent;border:1px solid color-mix(in srgb,var(--teal,#246b8a) 35%,transparent);border-radius:9px;cursor:pointer}
      .curve-db-btn.primary{color:white;background:var(--teal,#246b8a);border-color:var(--teal,#246b8a)}
      .curve-db-stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:17px}
      .curve-db-stats div{padding:11px 13px;background:color-mix(in srgb,var(--mint,#dceef8) 62%,white);border-radius:12px}
      .curve-db-stats span{display:block;color:var(--muted,#6e817d);font-size:8px}.curve-db-stats strong{display:block;margin-top:3px;font-family:Georgia,serif;font-size:21px}
      .curve-db-note{min-height:16px;margin:9px 0 0;color:var(--coral,#b83629);font-size:9px}
      .curve-db-workbench{display:grid;grid-template-columns:285px minmax(0,1fr);gap:14px;margin-top:12px}
      .curve-db-side,.curve-db-chartbox{background:#f6f8f7;border:1px solid var(--line,#dce7ec);border-radius:15px}
      .curve-db-side{padding:11px}.curve-db-side h4,.curve-db-chartbox h4{margin:0;font-size:11px}
      #curve-db-records{display:grid;gap:7px;max-height:370px;margin-top:9px;overflow:auto}
      .curve-db-record{display:grid;grid-template-columns:18px minmax(0,1fr) 22px;align-items:center;gap:8px;padding:10px;background:white;border:1px solid transparent;border-radius:11px;cursor:pointer}
      .curve-db-record:hover{border-color:var(--line,#dce7ec)}.curve-db-record.selected{border-color:color-mix(in srgb,var(--teal,#246b8a) 45%,transparent);background:color-mix(in srgb,var(--mint,#dceef8) 45%,white)}
      .curve-db-record input{margin:0;accent-color:var(--teal,#246b8a)}.curve-db-record strong,.curve-db-record small{display:block}.curve-db-record strong{font-size:10px}.curve-db-record small{margin-top:3px;color:var(--muted,#6e817d);font-size:8px;line-height:1.4}
      .curve-db-record b{display:grid;width:21px;height:21px;color:white;font-size:10px;border-radius:50%;place-items:center}
      .curve-db-chartbox{min-width:0;padding:13px}.curve-db-chart-head{display:flex;align-items:center;justify-content:space-between;gap:12px}.curve-db-chart-head select{padding:6px 8px;color:var(--ink,#17302d);font-size:10px;background:white;border:1px solid var(--line,#dce7ec);border-radius:8px}
      #curve-db-chart{display:block;width:100%;height:285px;margin-top:8px;border-radius:11px}
      #curve-db-legend{display:flex;gap:10px;flex-wrap:wrap;min-height:20px;margin-top:5px}.curve-db-legend-item{display:flex;align-items:center;gap:5px;color:var(--muted,#6e817d);font-size:9px}.curve-db-legend-item i{width:17px;height:4px;border-radius:4px}
      #curve-db-summary{display:grid;grid-template-columns:repeat(4,1fr);gap:7px;margin-top:10px}#curve-db-summary>div{padding:9px;background:white;border:1px solid var(--line,#dce7ec);border-radius:10px}#curve-db-summary span{display:block;color:var(--muted,#6e817d);font-size:8px}#curve-db-summary strong{display:block;margin-top:3px;font-family:Georgia,serif;font-size:13px}
      #curve-db-warning{min-height:18px;margin-top:8px;color:var(--coral,#b83629);font-size:9px;line-height:1.45}#curve-db-detail{display:grid;gap:5px;margin-top:8px}.curve-db-detail-row{padding:8px 10px;background:white;border-radius:9px}.curve-db-detail-row strong,.curve-db-detail-row span{display:block}.curve-db-detail-row strong{font-size:9px}.curve-db-detail-row span{margin-top:3px;color:var(--muted,#6e817d);font-size:8px;line-height:1.45}
      .curve-db-empty{padding:26px 14px;color:var(--muted,#6e817d);font-size:10px;line-height:1.6;text-align:center}
      .curve-db-advice-box{margin-top:9px;padding:11px 12px;color:var(--ink,#17302d);background:color-mix(in srgb,var(--mint,#dceef8) 55%,white);border-radius:11px}.curve-db-advice-box strong{font-size:10px}.curve-db-advice-box p{margin:4px 0 0;font-size:9px;line-height:1.55}
      .curve-db-personal-advice{margin:6px 0 0!important;padding-top:6px;color:var(--teal,#246b8a)!important;border-top:1px dashed var(--line,#dce7ec);font-size:9px!important;line-height:1.55}
      #curve-db-delete-dialog{width:min(500px,calc(100vw - 32px));padding:26px;color:var(--ink,#17302d);background:#fff;border:0;border-radius:20px;box-shadow:0 28px 80px rgba(12,35,48,.35);line-height:1.6}
      #curve-db-delete-dialog::backdrop{background:rgba(10,30,42,.55);backdrop-filter:blur(4px)}
      #curve-db-delete-dialog h3{margin:5px 0 10px;font-family:Georgia,"Noto Serif SC",serif;font-size:20px}
      #curve-db-delete-dialog p{margin:7px 0;color:#536d7c;font-size:11px}.curve-db-delete-step{margin:0!important;color:#b84a36!important;font-size:9px!important;font-weight:800;letter-spacing:1px}
      .curve-db-delete-actions{display:flex;justify-content:flex-end;gap:8px;margin-top:18px}.curve-db-btn.danger{color:#fff;background:#b84a36;border-color:#b84a36}.curve-db-btn:disabled{opacity:.45;cursor:not-allowed}
      .curve-db-delete-confirm{display:grid;gap:6px;margin-top:13px;color:var(--ink,#17302d);font-size:11px;font-weight:700}.curve-db-delete-confirm input{padding:10px 12px;color:#17302d;font:inherit;background:#f7f9fa;border:1px solid #b8d0dc;border-radius:10px}.curve-db-delete-error{min-height:17px;color:#b84a36!important;font-size:9px!important}
      @media(max-width:850px){.curve-db-workbench{grid-template-columns:1fr}.curve-db-stats,#curve-db-summary{grid-template-columns:1fr 1fr}.curve-db-head{flex-direction:column}.curve-db-actions{justify-content:flex-start}}
    `;
    document.head.append(style);

    const panel = document.createElement("section");
    panel.id = "curve-db-panel";
    panel.innerHTML = `
      <div class="curve-db-head">
        <div><p class="eyebrow">PRESSURE HISTORY</p><h3>压力曲线记录与对比</h3><p>当前档案的完整曲线保存在本机。未完成局可通过导出记录回看，不纳入对比。</p></div>
        <div class="curve-db-actions"><button class="curve-db-btn" id="curve-db-refresh">刷新</button><button class="curve-db-btn" id="curve-db-export">导出本档案</button><button class="curve-db-btn" id="curve-db-clear">清空本档案曲线</button></div>
      </div>
      <div class="curve-db-stats"><div><span>全部曲线</span><strong id="curve-db-count">0</strong></div><div><span>热气球</span><strong id="curve-db-balloon-count">0</strong></div><div><span>音乐节奏</span><strong id="curve-db-rhythm-count">0</strong></div><div><span>全量采样曲线</span><strong id="curve-db-full-count">0</strong></div></div>
      <p class="curve-db-note" id="curve-db-note" role="status"></p>
      <div class="curve-db-workbench">
        <div class="curve-db-side"><h4>选择2–4条记录进行对比</h4><div id="curve-db-records"></div></div>
        <div class="curve-db-chartbox"><div class="curve-db-chart-head"><h4>压力曲线对比</h4><select id="curve-db-mode" aria-label="横轴显示方式"><option value="normalized">按训练完成比例显示</option><option value="time">按实际用时显示</option></select></div><canvas id="curve-db-chart" aria-label="所选训练记录的压力曲线对比图"></canvas><div id="curve-db-legend"></div><div id="curve-db-summary"></div><div id="curve-db-warning"></div><div id="curve-db-advice"></div><div id="curve-db-detail"></div></div>
      </div>`;
    logs.querySelector(".logs-summary").after(panel);
    $("#curve-db-refresh").addEventListener("click", refresh);
    $("#curve-db-export").addEventListener("click", exportDatabase);
    $("#curve-db-clear").addEventListener("click", () => openDeleteDialog());
    $("#curve-db-mode").addEventListener("change", drawChart);
    window.addEventListener("resize", () => {
      if ($("#view-logs")?.classList.contains("active")) drawChart();
    });
    const observer = new MutationObserver(() => {
      if ($("#view-logs")?.classList.contains("active")) void refresh();
    });
    observer.observe(logs, { attributes: true, attributeFilter: ["class"] });
    renderRecords();
  }

  async function init() {
    if (initialized) return;
    initialized = true;
    createPanel();
    try {
      await openDatabase();
      records = await listRecords();
      window.ngMonitor?.update(records);
      renderRecords();
    } catch (error) {
      window.ngMonitor?.failed();message = `曲线数据库初始化失败：${error.message}`;
      renderRecords();
    }
  }

  window.ngCurveDB = {
    record,
    list: listRecords,
    summarize,
    compare: compareSeries,
    normalizedSeries,
    refresh,
  };

  window.addEventListener("ng-curve-db-updated", () => {
    if (initialized) void refresh();
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    void init();
  }
})();
