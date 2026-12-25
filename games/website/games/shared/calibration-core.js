(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.GripCalibrationCore = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const clamp = (value, min = 0, max = 100) => Math.min(max, Math.max(min, value));
  const mean = (values) => values.reduce((sum, value) => sum + value, 0) / Math.max(1, values.length);
  const variance = (values) => {
    const average = mean(values);
    return values.reduce((sum, value) => sum + (value - average) ** 2, 0) / Math.max(1, values.length);
  };
  const sd = (values) => Math.sqrt(variance(values));
  const percentile = (values, p) => {
    const sorted = [...values].sort((a, b) => a - b);
    if (!sorted.length) return 0;
    const index = (sorted.length - 1) * p;
    const lower = Math.floor(index);
    const upper = Math.ceil(index);
    const ratio = index - lower;
    return sorted[lower] * (1 - ratio) + sorted[upper] * ratio;
  };

  function summarizePhase(samples, settleFraction = 0.2) {
    if (!Array.isArray(samples) || samples.length < 4) {
      return { count: samples?.length || 0, mean: null, sd: null, cv: null, p95: null, valid: false };
    }
    const usable = samples.slice(Math.floor(samples.length * settleFraction));
    const average = mean(usable);
    const deviation = sd(usable);
    return {
      count: usable.length,
      mean: average,
      sd: deviation,
      cv: average > 0 ? (deviation / average) * 100 : deviation > 0 ? Infinity : 0,
      p95: percentile(usable, 0.95),
      valid: true,
    };
  }

  function calculateThresholds(phases) {
    const rest = summarizePhase(phases.rest);
    const light = summarizePhase(phases.light);
    const normal = summarizePhase(phases.normal);
    const strong = summarizePhase(phases.strong);
    const release = summarizePhase(phases.release, 0.05);
    const releaseTail = phases.release.slice(-Math.max(4, Math.ceil(phases.release.length * 0.15)));
    const releaseEnd = mean(releaseTail);
    const invalid = [rest, light, normal, strong, release].filter((item) => !item.valid);
    if (invalid.length) {
      return { valid: false, error: "有测量阶段的数据不足，请重新完成全部步骤。" };
    }

    const levels = [rest.mean, light.mean, normal.mean, strong.mean];
    const gaps = levels.slice(1).map((value, index) => value - levels[index]);
    const monotonic = gaps.every((gap) => gap >= 2.5);
    const released = releaseEnd <= Math.min(light.mean - 3, rest.mean + 12);
    const stable = [rest, light, normal, strong].every((item) => item.cv <= 35 || item.sd <= 4);

    if (!monotonic) {
      return {
        valid: false,
        error: "四个握力阶段没有逐级增加。请让放松、轻握、正常握和较舒服地用力握依次更强。",
        phases: { rest, light, normal, strong, release: { ...release, endMean: releaseEnd } },
      };
    }
    if (!released) {
      return {
        valid: false,
        error: "最后一步没有回到放松水平。请先在最后阶段慢慢松开，再完成测量。",
        phases: { rest, light, normal, strong, release: { ...release, endMean: releaseEnd } },
      };
    }
    if (!stable) {
      return {
        valid: false,
        error: "测量过程中握力波动太大。请保持每个阶段约2.5秒，再重新测量。",
        phases: { rest, light, normal, strong, release: { ...release, endMean: releaseEnd } },
      };
    }

    const restFloor = clamp(rest.mean + Math.min(5, Math.max(2, rest.sd * 2)));
    const start = clamp((restFloor + light.mean) / 2, restFloor + 2, light.mean - 1);
    const releasePoint = clamp(start - Math.max(2.5, (start - restFloor) * 0.35), restFloor, start - 1);
    const strongPoint = clamp(normal.mean + (strong.mean - normal.mean) * 0.55, normal.mean + 3, strong.p95);
    const workingLow = clamp(light.mean + (normal.mean - light.mean) * 0.42, light.mean, normal.mean);
    const workingHigh = clamp(normal.mean + (strongPoint - normal.mean) * 0.45, normal.mean, strongPoint);
    const comfortableMax = clamp(strong.p95, strong.mean + 1, 100);
    const responseRange = comfortableMax - rest.mean;

    const quality = Math.max(0, Math.min(100, 100 - mean([rest, light, normal, strong].map((item) => item.cv)) * 2.5));
    const thresholds = {
      rest: rest.mean,
      start,
      release: releasePoint,
      light: light.mean,
      workingLow,
      targetCenter: normal.mean,
      workingHigh,
      strong: strongPoint,
      comfortableMax,
      responseRange,
      quality,
    };
    Object.keys(thresholds).forEach((key) => { thresholds[key] = Number(thresholds[key].toFixed(2)); });
    return {
      valid: true,
      thresholds,
      phases: { rest, light, normal, strong, release: { ...release, endMean: releaseEnd } },
      rule: "握紧起点与松开点之间采用回差，避免在临界值附近反复触发。",
    };
  }

  function seededNoise(seed, length, amplitude = 1.2) {
    let state = seed >>> 0;
    return Array.from({ length }, () => {
      state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
      return ((state / 4294967295) - 0.5) * 2 * amplitude;
    });
  }

  function simulateProfile(name = "模拟用户") {
    const seedText = [...name].reduce((sum, char) => sum + char.codePointAt(0), 0) || 42;
    const low = 24 + (seedText % 8);
    const width = 30 + (seedText % 11);
    const rest = 2.5 + (seedText % 4) * 0.5;
    const light = low;
    const normal = low + width * 0.48;
    const strong = Math.min(94, low + width);
    const releaseTarget = rest + 1;
    const makePhase = (target, count = 58, amplitude = 1.2) => {
      const noise = seededNoise(seedText + Math.round(target * 17) + count, count, amplitude);
      return noise.map((value, index) => {
        const ramp = Math.min(1, index / 7);
        return clamp(target * ramp + value);
      });
    };
    const phases = {
      rest: makePhase(rest, 60, 0.55),
      light: makePhase(light, 60, 1.0),
      normal: makePhase(normal, 60, 1.35),
      strong: makePhase(strong, 60, 1.6),
      release: Array.from({ length: 60 }, (_, index) => {
        const ratio = Math.max(0, 1 - index / 12);
        return clamp(releaseTarget + (normal - releaseTarget) * ratio + Math.sin(index * 0.8) * 0.4);
      }),
    };
    return phases;
  }

  return { clamp, mean, sd, percentile, summarizePhase, calculateThresholds, simulateProfile };
});
