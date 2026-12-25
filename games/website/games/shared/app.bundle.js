(() => {
  // src/core/signal.js
  var clamp = (value, min = 0, max = 1) => Math.min(max, Math.max(min, value));
  function crossingTime(previousValue, currentValue, threshold, previousTime, currentTime) {
    const span = currentValue - previousValue;
    if (Math.abs(span) < 1e-9) return currentTime;
    const ratio = clamp((threshold - previousValue) / span);
    return previousTime + (currentTime - previousTime) * ratio;
  }
  var SignalProcessor = class {
    constructor(options = {}) {
      this.onsetThreshold = options.onsetThreshold ?? 0.14;
      this.releaseThreshold = options.releaseThreshold ?? 0.065;
      this.smoothingSeconds = options.smoothingSeconds ?? 0.015;
      this.minimumQuality = options.minimumQuality ?? 0.55;
      this.reset();
    }
    reset() {
      this.smoothed = 0;
      this.previousSmoothed = 0;
      this.previousTime = null;
      this.rate = 0;
      this.active = false;
      this.phase = "idle";
      this.lastValidPressure = 0;
    }
    push(frame) {
      const pressure = clamp(Number(frame.pressure) || 0);
      const quality = clamp(frame.quality ?? 1);
      const time = Number(frame.t) || 0;
      const dt = this.previousTime == null ? 0 : clamp(time - this.previousTime, 0, 0.1);
      const good = quality >= this.minimumQuality;
      const alpha = dt > 0 ? 1 - Math.exp(-dt / this.smoothingSeconds) : 1;
      this.previousSmoothed = this.smoothed;
      this.smoothed += (pressure - this.smoothed) * alpha;
      this.rate = dt > 0 ? (this.smoothed - this.previousSmoothed) / dt : 0;
      this.previousTime = time;
      const events = [];
      if (good) {
        this.lastValidPressure = this.smoothed;
        if (!this.active && this.smoothed >= this.onsetThreshold) {
          this.active = true;
          events.push({
            type: "onset",
            t: dt > 0 ? crossingTime(this.previousSmoothed, this.smoothed, this.onsetThreshold, time - dt, time) : time,
            pressure: this.smoothed
          });
        } else if (this.active && this.smoothed <= this.releaseThreshold) {
          this.active = false;
          events.push({
            type: "release",
            t: dt > 0 ? crossingTime(
              this.previousSmoothed,
              this.smoothed,
              this.releaseThreshold,
              time - dt,
              time
            ) : time,
            pressure: this.smoothed
          });
        }
      }
      this.phase = this.describePhase(good);
      return {
        t: time,
        raw: pressure,
        pressure: this.smoothed,
        rate: this.rate,
        quality,
        good,
        phase: this.phase,
        events,
        emg: clamp(frame.emg ?? 0),
        motion: {
          ax: frame.ax ?? 0,
          ay: frame.ay ?? 0,
          az: frame.az ?? 0,
          gx: frame.gx ?? 0,
          gy: frame.gy ?? 0,
          gz: frame.gz ?? 0
        }
      };
    }
    describePhase(good) {
      if (!good) return "signal";
      if (this.smoothed < this.releaseThreshold) return "idle";
      if (this.rate > 0.12) return "rising";
      if (this.rate < -0.1) return "relaxing";
      return "holding";
    }
  };

  // src/core/sensor-source.js
  var MockSensorSource = class {
    constructor() {
      this.kind = "simulated";
      this.target = 0;
      this.pressure = 0;
      this.keys = { up: false, down: false };
      this.pulseHeld = false;
      this.pulseStartedAt = null;
      this.pulseReleaseAt = null;
      this.pulseTarget = 0.63;
      this.minimumPulseSeconds = 0.08;
      this.fastUntil = 0;
    }
    setTarget(value) {
      this.cancelPulse();
      this.target = clamp(Number(value) || 0);
    }
    setPulse(pressed, nowSeconds = performance.now() / 1e3) {
      if (pressed) {
        if (this.pulseHeld) return;
        this.pulseHeld = true;
        this.pulseStartedAt = nowSeconds;
        this.pulseReleaseAt = null;
        this.fastUntil = nowSeconds + 0.35;
        this.target = this.pulseTarget;
        return;
      }
      if (!this.pulseHeld) return;
      this.pulseHeld = false;
      const minimumReleaseAt = (this.pulseStartedAt ?? nowSeconds) + this.minimumPulseSeconds;
      this.pulseReleaseAt = Math.max(nowSeconds, minimumReleaseAt);
      this.fastUntil = Math.max(this.fastUntil, this.pulseReleaseAt + 0.3);
    }
    cancelPulse() {
      this.pulseHeld = false;
      this.pulseStartedAt = null;
      this.pulseReleaseAt = null;
      this.fastUntil = 0;
    }
    setKey(direction, pressed) {
      if (direction === "up" || direction === "down") {
        this.keys[direction] = pressed;
      }
    }
    reset() {
      this.target = 0;
      this.pressure = 0;
      this.keys.up = false;
      this.keys.down = false;
      this.cancelPulse();
    }
    sample(nowSeconds, dt) {
      if (!this.pulseHeld && this.pulseReleaseAt != null && nowSeconds >= this.pulseReleaseAt) {
        this.target = 0;
        this.pulseReleaseAt = null;
      }
      if (this.keys.up && !this.keys.down) {
        this.target = clamp(this.target + 0.9 * dt);
      } else if (this.keys.down && !this.keys.up) {
        this.target = clamp(this.target - 0.43 * dt);
      }
      const responseSeconds = nowSeconds <= this.fastUntil ? 0.018 : 0.03;
      const alpha = 1 - Math.exp(-dt / responseSeconds);
      this.pressure += (this.target - this.pressure) * alpha;
      this.pressure = clamp(this.pressure);
      const subtleNoise = this.pressure > 0.03 ? Math.sin(nowSeconds * 9.2) * 16e-4 : 0;
      return {
        t: nowSeconds,
        pressure: clamp(this.pressure + subtleNoise),
        emg: clamp(this.pressure * 0.72 + Math.sin(nowSeconds * 5) * 0.012),
        quality: 0.98
      };
    }
  };
  var WebSocketSensorSource = class {
    constructor(url) {
      this.kind = "websocket";
      this.url = url;
      this.latest = null;
      this.status = "connecting";
      this.socket = null;
      this.connect();
    }
    connect() {
      try {
        this.socket = new WebSocket(this.url);
        this.socket.addEventListener("open", () => {
          this.status = "connected";
        });
        this.socket.addEventListener("message", (event) => {
          try {
            const data = JSON.parse(event.data);
            const pressure = Number(data.pressure);
            if (!Number.isFinite(pressure)) return;
            if(!platformMode)NG.rec.sensor(data,clamp(pressure));
            this.latest = { ...data, pressure: clamp(pressure), receivedAt: performance.now() / 1e3 };
          } catch {
          }
        });
        this.socket.addEventListener("close", () => {
          this.status = "disconnected";
        });
        this.socket.addEventListener("error", () => {
          this.status = "disconnected";
        });
      } catch {
        this.status = "disconnected";
      }
    }
    setTarget() {
    }
    setKey() {
    }
    reset() {
    }
    sample(nowSeconds) {
      if (!this.latest) {
        return { t: nowSeconds, pressure: 0, emg: 0, quality: 0 };
      }
      const age = nowSeconds - this.latest.receivedAt;
      const freshness = clamp(1 - age / 0.35);
      return {
        ...this.latest,
        t: nowSeconds,
        quality: clamp((this.latest.quality ?? 0.9) * freshness)
      };
    }
    close() {
      this.socket?.close();
    }
  };
  function createSensorSource() {
    const url = new URL(window.location.href);
    const bridge = url.searchParams.get("ws");
    return bridge ? new WebSocketSensorSource(bridge) : new MockSensorSource();
  }

  // src/core/balloon.js
  var mean = (values) => values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0;
  function percentile(values, fraction) {
    if (!values.length) return 0;
    const sorted = [...values].sort((a, b) => a - b);
    const index = Math.min(sorted.length - 1, Math.max(0, Math.floor((sorted.length - 1) * fraction)));
    return sorted[index];
  }
  var BalloonRound = class {
    constructor(options = {}) {
      this.durationTarget = options.durationTarget ?? 3;
      this.tolerance = options.tolerance ?? 0.14;
      this.recognitionMargin = options.recognitionMargin ?? 0.035;
      this.completeOnCruise = options.completeOnCruise ?? true;
      this.hoverPressure = options.hoverPressure ?? 0.5;
      this.gravity = options.gravity ?? 0.6;
      this.liftCoefficient = options.liftCoefficient ?? 1.25;
      this.drag = options.drag ?? 3;
      this.reset();
    }
    reset() {
      this.started = false;
      this.complete = false;
      this.stage = "ready";
      this.altitude = 0.045;
      this.velocity = 0;
      this.pressure = 0;
      this.velocityAtTouchdown = 0;
      this.lastTime = null;
      this.stageChangedAt = null;
      this.cruiseElapsed = 0;
      this.landingElapsed = 0;
      this.cruiseSamples = [];
      this.landingSamples = [];
      this.samples = [];
      this.metrics = null;
    }
    start(time) {
      this.reset();
      this.started = true;
      this.lastTime = time;
      this.stageChangedAt = time;
      return this.snapshot();
    }
    update(time, pressure, quality = 1) {
      if (!this.started || this.complete) return this.snapshot();
      const elapsed = clamp(time - (this.lastTime ?? time), 0, 0.25);
      const dt = clamp(elapsed, 0, 0.05);
      this.lastTime = time;
      const good = quality >= 0.55;
      this.pressure = good ? pressure : this.pressure;
      if (!good) {
        this.ftBad=true; this.samples.push({ t: time, pressure, altitude: this.altitude, stage: "signal" });
        return this.snapshot();
      }
      const acceleration = this.liftCoefficient * this.pressure - this.gravity - this.drag * this.velocity;
      this.velocity = clamp(this.velocity + acceleration * dt, -0.24, 0.34);
      this.altitude = clamp(this.altitude + this.velocity * dt, 0.04, 0.96);
      if (this.stage === "ready" && this.pressure >= 0.16) {
        if (this.altitude >= 0.58) {
          this.setStage("cruise", time);
        } else {
          this.setStage("launch", time);
        }
      }
      if (this.stage === "launch" && this.altitude >= 0.58) {
        this.setStage("cruise", time);
      }
      if (this.stage === "cruise") {
        this.cruiseSamples.push(this.pressure);
        if(elapsed>0)(this.ftData??=[]).push([(this.ftData.at(-1)?.[0]||0)+elapsed*1000,this.pressure]);
        if (Math.abs(this.pressure - this.hoverPressure) <= this.effectiveTolerance) {
          this.cruiseElapsed += elapsed;
        }
        if (this.cruiseElapsed >= this.durationTarget) {
          if (this.completeOnCruise) {
            this.finish(time);
          } else {
            this.setStage("landing", time);
          }
        }
      } else if (this.stage === "landing") {
        this.landingElapsed += elapsed;
        this.landingSamples.push({ t: time, pressure: this.pressure, altitude: this.altitude, velocity: this.velocity });
        if (this.altitude <= 0.046 || this.landingElapsed >= 18) {
          this.velocityAtTouchdown = this.velocity;
          this.finish(time);
        }
      }
      this.samples.push({
        t: time,
        pressure: this.pressure,
        altitude: this.altitude,
        velocity: this.velocity,
        stage: this.stage
      });
      return this.snapshot();
    }
    setStage(stage, time) {
      this.stage = stage;
      this.stageChangedAt = time;
    }
    finish(time) {
      if (this.complete) return;
      this.complete = true;
      this.stage = "complete";
      const outsideErrors = this.cruiseSamples.map(
        (pressure) => Math.max(0, Math.abs(pressure - this.hoverPressure) - this.effectiveTolerance)
      );
      const compliance = clamp(1 - mean(outsideErrors) / 0.14);
      const spread = this.cruiseSamples.length ? Math.sqrt(mean(this.cruiseSamples.map((pressure) => (pressure - mean(this.cruiseSamples)) ** 2))) : 0.3;
      const stability = clamp(1 - Math.max(0, spread - 0.035) / 0.2);
      const holdScore = 100 * (0.7 * compliance + 0.3 * stability);
      if (this.landingSamples.length === 0) {
        this.metrics = {
          completion: "cruise",
          total: Math.round(holdScore),
          holdScore: Math.round(holdScore),
          releaseScore: null,
          landingScore: null,
          holdSeconds: Number(this.cruiseElapsed.toFixed(2)),
          duration: Number((time - (this.samples[0]?.t ?? time)).toFixed(1)),
          hoverPressure: this.hoverPressure,
          recognitionTolerance: Number(this.effectiveTolerance.toFixed(3))
        };
        return;
      }
      const releaseSamples = this.landingSamples;
      const negativeRates = [];
      for (let index = 1; index < releaseSamples.length; index += 1) {
        const dt = releaseSamples[index].t - releaseSamples[index - 1].t;
        if (dt > 1e-3) {
          negativeRates.push(Math.max(0, (releaseSamples[index - 1].pressure - releaseSamples[index].pressure) / dt));
        }
      }
      const releaseStartIndex = releaseSamples.findIndex(
        (sample) => sample.pressure < this.hoverPressure - 0.07
      );
      let rateScore = 35;
      let releaseRate = 0;
      let releaseSeconds = 0;
      if (releaseStartIndex >= 0 && releaseSamples.length > releaseStartIndex + 1) {
        const first = releaseSamples[releaseStartIndex];
        const last = releaseSamples[releaseSamples.length - 1];
        releaseSeconds = Math.max(0.01, last.t - first.t);
        releaseRate = Math.max(0, (first.pressure - last.pressure) / releaseSeconds);
        if (releaseRate >= 0.11 && releaseRate <= 0.42) {
          rateScore = 100;
        } else if (releaseRate < 0.11) {
          rateScore = clamp(40 + 60 * (releaseRate / 0.11), 40, 100);
        } else {
          rateScore = clamp(100 - (releaseRate - 0.42) / 0.5 * 100, 0, 100);
        }
      }
      const abruptRate = percentile(negativeRates, 0.95);
      const abruptnessScore = clamp(100 - Math.max(0, abruptRate - 0.58) * 105, 0, 100);
      const releaseScore = 0.65 * rateScore + 0.35 * abruptnessScore;
      const landingScore = clamp(100 * ((0.34 - Math.abs(this.velocityAtTouchdown)) / 0.22), 0, 100);
      const total = this.stage === "complete" ? clamp(0.25 * holdScore + 0.6 * releaseScore + 0.15 * landingScore, 0, 100) : 0;
      this.metrics = {
        completion: "landing",
        total: Math.round(total),
        holdScore: Math.round(holdScore),
        releaseScore: Math.round(releaseScore),
        landingScore: Math.round(landingScore),
        holdSeconds: Number(this.cruiseElapsed.toFixed(2)),
        releaseRate: Number(releaseRate.toFixed(3)),
        releaseSeconds: Number(releaseSeconds.toFixed(2)),
        abruptRate: Number(abruptRate.toFixed(3)),
        touchdownSpeed: Number(Math.abs(this.velocityAtTouchdown).toFixed(3)),
        duration: Number((time - (this.samples[0]?.t ?? time) || this.landingElapsed).toFixed(1))
      };
    }
    feedback() {
      if (!this.metrics) return [];
      const notes = [];
      if (this.metrics.releaseScore == null) {
        if (this.metrics.holdScore < 65) {
          notes.push("\u5DE1\u822A\u65F6\u538B\u529B\u6709\u8F83\u660E\u663E\u6CE2\u52A8\u3002\u4E0B\u4E00\u6B21\u5148\u8BA9\u538B\u529B\u7A33\u5B9A\u5728\u76EE\u6807\u8303\u56F4\u5185\uFF0C\u518D\u4FDD\u6301\u5230\u4E09\u79D2\u7ED3\u675F\u3002");
        } else if (this.metrics.holdScore < 85) {
          notes.push("\u4E09\u79D2\u5DE1\u822A\u5DF2\u7ECF\u5B8C\u6210\u3002\u4E0B\u4E00\u6B21\u53EF\u4EE5\u628A\u538B\u529B\u4FDD\u6301\u5728\u76EE\u6807\u533A\u95F4\u66F4\u4E2D\u95F4\u7684\u4F4D\u7F6E\uFF0C\u51CF\u5C11\u8FB9\u7F18\u6CE2\u52A8\u3002");
        } else {
          notes.push("\u4E09\u79D2\u5DE1\u822A\u5B8C\u6210\u5F97\u5F88\u7A33\u5B9A\uFF0C\u76EE\u6807\u533A\u547D\u4E2D\u4E0E\u538B\u529B\u4FDD\u6301\u90FD\u8868\u73B0\u826F\u597D\u3002");
        }
        notes.push("\u672C\u6B21\u5728\u5DE1\u822A\u6EE1\u4E09\u79D2\u65F6\u81EA\u52A8\u5B8C\u6210\uFF0C\u5F97\u5206\u4F9D\u636E\u76EE\u6807\u533A\u547D\u4E2D\u60C5\u51B5\u548C\u5DE1\u822A\u538B\u529B\u7A33\u5B9A\u6027\u3002");
        return notes;
      }
      if (this.metrics.releaseScore < 60) {
        notes.push("\u677E\u624B\u9636\u6BB5\u4E0B\u964D\u8FC7\u5FEB\u3002\u4E0B\u4E00\u6B21\u8BA9\u538B\u529B\u5728\u66F4\u957F\u65F6\u95F4\u91CC\u9010\u6B65\u4E0B\u964D\uFF0C\u800C\u4E0D\u662F\u7A81\u7136\u5F52\u96F6\u3002");
      } else if (this.metrics.releaseScore < 82) {
        notes.push("\u677E\u624B\u5DF2\u7ECF\u6709\u63A7\u5236\u3002\u5C1D\u8BD5\u8BA9\u4E0B\u964D\u4E2D\u6BB5\u66F4\u5747\u5300\uFF0C\u907F\u514D\u5148\u6162\u540E\u7A81\u7136\u52A0\u5FEB\u3002");
      } else {
        notes.push("\u8FD9\u6B21\u677E\u624B\u66F2\u7EBF\u8F83\u5E73\u7A33\uFF0C\u53EF\u4EE5\u628A\u540C\u6837\u7684\u8282\u594F\u5E26\u5230\u4E0B\u4E00\u6B21\u5C1D\u8BD5\u3002");
      }
      if (this.metrics.holdScore < 70) {
        notes.push("\u5DE1\u822A\u65F6\u538B\u529B\u504F\u79BB\u76EE\u6807\u533A\u8F83\u591A\u3002\u5148\u8BA9\u7403\u4FDD\u6301\u7A33\u5B9A\uFF0C\u518D\u5B8C\u6210\u4E09\u79D2\u5DE1\u822A\u3002");
      } else {
        notes.push("\u5DE1\u822A\u9636\u6BB5\u4FDD\u6301\u5728\u4E2A\u4EBA\u76EE\u6807\u8303\u56F4\u5185\uFF0C\u8BF4\u660E\u4F60\u5BF9\u63E1\u529B\u7684\u8C03\u8282\u8F83\u7A33\u5B9A\u3002");
      }
      if (this.metrics.landingScore < 55) {
        notes.push("\u6700\u540E\u843D\u5730\u901F\u5EA6\u504F\u5FEB\u3002\u63D0\u524D\u5F00\u59CB\u7F13\u6162\u677E\u529B\uFF0C\u4E3A\u4E0B\u964D\u9884\u7559\u66F4\u591A\u65F6\u95F4\u3002");
      }
      return notes;
    }
    snapshot() {
      return {
        started: this.started,
        complete: this.complete,
        stage: this.stage,
        altitude: this.altitude,
        velocity: this.velocity,
        pressure: this.pressure,
        hoverPressure: this.hoverPressure,
        tolerance: this.tolerance,
        recognitionTolerance: this.effectiveTolerance,
        cruiseElapsed: this.cruiseElapsed,
        cruiseTarget: this.durationTarget,
        metrics: this.metrics,
        samples: this.samples
      };
    }
    get effectiveTolerance() {
      return Math.min(0.24, this.tolerance + this.recognitionMargin);
    }
  };

  // src/core/rhythm.js
  var JUDGMENT_WINDOW_SECONDS = 0.36;
  function createRhythmSong(bpm = 72, countInBeats = 4) {
    const beatSeconds = 60 / bpm;
    const pattern = [
      { beat: 0, type: "short" },
      { beat: 3, type: "short" },
      { beat: 5, type: "long", durationBeats: 2 },
      { beat: 9, type: "short" },
      { beat: 11, type: "short" },
      { beat: 14, type: "long", durationBeats: 2 },
      { beat: 18, type: "short" },
      { beat: 20, type: "short" },
      { beat: 22, type: "long", durationBeats: 2 }
    ];
    return {
      bpm,
      countInBeats,
      beatSeconds,
      totalBeats: 24,
      totalSeconds: 24 * beatSeconds,
      notes: pattern.map((note, index) => ({
        id: `note-${index + 1}`,
        type: note.type,
        beat: note.beat,
        time: note.beat * beatSeconds,
        duration: (note.durationBeats ?? 0) * beatSeconds,
        durationBeats: note.durationBeats ?? 0
      }))
    };
  }
  function timingScore(errorSeconds) {
    const error = Math.abs(errorSeconds);
    if (error <= 0.09) return 100;
    if (error <= 0.17) return 78;
    if (error <= 0.28) return 48;
    return 0;
  }
  function judgmentLabel(score) {
    if (score >= 90) return "\u7CBE\u51C6";
    if (score >= 70) return "\u4E0D\u9519";
    if (score >= 40) return "\u63A5\u8FD1";
    return "\u9519\u8FC7";
  }
  var RhythmJudge = class {
    constructor(song) {
      this.song = song;
      this.reset();
    }
    reset() {
      this.notes = new Map(
        this.song.notes.map((note) => [
          note.id,
          {
            note,
            started: false,
            startTime: null,
            onsetError: null,
            holdSamples: [],
            finalScore: null,
            timingError: null,
            stability: null,
            label: null,
            missed: false
          }
        ])
      );
      this.combo = 0;
      this.maxCombo = 0;
    }
    nearestAvailable(time, predicate = () => true) {
      let best = null;
      let distance = Infinity;
      for (const state of this.notes.values()) {
        if (!predicate(state)) continue;
        const diff = time - state.note.time;
        if (Math.abs(diff) <= JUDGMENT_WINDOW_SECONDS && Math.abs(diff) < distance) {
          distance = Math.abs(diff);
          best = state;
        }
      }
      return best;
    }
    onset(time, pressure) {
      const state = this.nearestAvailable(time, (candidate) => !candidate.started);
      if (!state) return [];
      state.started = true;
      state.startTime = time;
      state.pressureAtStart = pressure;
      state.onsetError = time - state.note.time;
      state.holdSamples = [pressure];
      if (state.note.type === "short") {
        const score = timingScore(state.onsetError);
        return [this.finalize(state, score, state.onsetError, null)];
      }
      return [];
    }
    update(time, pressure) {
      const judgments = [];
      for (const state of this.notes.values()) {
        if (state.started && state.finalScore == null && state.note.type === "long" && time <= state.note.time + state.note.duration) {
          state.holdSamples.push(pressure);
        }
      }
      return judgments;
    }
    release(time, pressure) {
      let best = null;
      let distance = Infinity;
      for (const state of this.notes.values()) {
        if (state.note.type !== "long" || !state.started || state.finalScore != null) continue;
        const expectedRelease = state.note.time + state.note.duration;
        const rawDiff = time - state.note.time;
        const releaseDiff = time - expectedRelease;
        if (rawDiff < 0.15) continue;
        if (Math.abs(releaseDiff) <= JUDGMENT_WINDOW_SECONDS && Math.abs(releaseDiff) < distance) {
          distance = Math.abs(releaseDiff);
          best = { state, error: releaseDiff, expectedRelease };
        }
      }
      if (!best) return [];
      best.state.holdSamples.push(pressure);
      const stability = this.scoreHold(best.state);
      const timing = timingScore(best.error);
      const score = 0.55 * timing + 0.45 * stability;
      return [this.finalize(best.state, score, best.error, stability)];
    }
    scoreHold(state) {
      const errors = state.holdSamples.map((pressure) => Math.max(0, Math.abs(pressure - 0.48) - 0.16));
      const outside = errors.length ? errors.reduce((sum, value) => sum + value, 0) / errors.length : 0.3;
      const average = state.holdSamples.length ? state.holdSamples.reduce((sum, value) => sum + value, 0) / state.holdSamples.length : 0;
      const spread = state.holdSamples.length ? Math.sqrt(
        state.holdSamples.reduce((sum, value) => sum + (value - average) ** 2, 0) / state.holdSamples.length
      ) : 0.3;
      return Math.round(
        clamp(
          100 * (0.65 * clamp(1 - outside / 0.25) + 0.35 * clamp(1 - Math.max(0, spread - 0.04) / 0.2)),
          0,
          100
        )
      );
    }
    finalize(state, score, timingError, stability) {
      if (state.finalScore != null) return null;
      state.finalScore = Math.round(clamp(score, 0, 100));
      state.timingError = timingError;
      state.stability = stability;
      state.label = judgmentLabel(state.finalScore);
      if (state.finalScore >= 48) {
        this.combo += 1;
        this.maxCombo = Math.max(this.maxCombo, this.combo);
      } else {
        this.combo = 0;
      }
      return {
        type: "judgment",
        noteId: state.note.id,
        noteType: state.note.type,
        score: state.finalScore,
        timingError,
        stability,
        label: state.label,
        combo: this.combo
      };
    }
    finish(time) {
      const judgments = [];
      for (const state of this.notes.values()) {
        if (state.finalScore != null) continue;
        if (!state.started) {
          state.missed = true;
          const result = this.finalize(state, 0, null, null);
          if (result) judgments.push(result);
        } else {
          const releaseTime = Math.min(time, state.note.time + state.note.duration + JUDGMENT_WINDOW_SECONDS);
          const stability = this.scoreHold(state);
          const error = releaseTime - (state.note.time + state.note.duration);
          const result = this.finalize(state, 0.55 * timingScore(error) + 0.45 * stability, error, stability);
          if (result) judgments.push(result);
        }
      }
      return judgments;
    }
    results(time) {
      this.finish(time);
      const states = [...this.notes.values()];
      const scores = states.map((state) => state.finalScore ?? 0);
      const errors = states.map((state) => state.onsetError ?? state.timingError).filter((value) => Number.isFinite(value));
      const longStates = states.filter((state) => state.note.type === "long");
      const stabilities = longStates.map((state) => state.stability).filter(Number.isFinite);
      const accuracy = states.length ? Math.round(states.filter((state) => (state.finalScore ?? 0) >= 48).length / states.length * 100) : 0;
      return {
        score: Math.round(scores.reduce((sum, value) => sum + value, 0) / Math.max(scores.length, 1)),
        accuracy,
        meanErrorMs: errors.length ? Math.round(errors.reduce((sum, value) => sum + Math.abs(value), 0) / errors.length * 1e3) : null,
        holdStability: stabilities.length ? Math.round(stabilities.reduce((sum, value) => sum + value, 0) / stabilities.length) : null,
        maxCombo: this.maxCombo,
        judged: states.filter((state) => state.finalScore != null).length,
        total: states.length,
        noteResults: states.map((state) => ({
          id: state.note.id,
          score: state.finalScore ?? 0,
          timingError: state.onsetError ?? state.timingError,
          stability: state.stability
        }))
      };
    }
    feedback() {
      const results = this.results(999);
      const notes = [];
      if (results.meanErrorMs != null) {
        notes.push(`\u52A8\u4F5C\u4E0E\u8282\u62CD\u7684\u5E73\u5747\u65F6\u95F4\u8BEF\u5DEE\u7EA6\u4E3A ${results.meanErrorMs} ms\uFF1B\u77ED\u63E1\u4E3B\u8981\u8BC4\u4EF7\u5F00\u59CB\u65F6\u523B\uFF0C\u957F\u63E1\u540C\u65F6\u8BC4\u4EF7\u4FDD\u6301\u4E0E\u677E\u624B\u3002`);
      }
      if (results.holdStability != null && results.holdStability < 70) {
        notes.push("\u957F\u97F3\u7B26\u4FDD\u6301\u9636\u6BB5\u6CE2\u52A8\u8F83\u5927\u3002\u5148\u4FDD\u6301\u7A33\u5B9A\u538B\u529B\uFF0C\u518D\u8FFD\u6C42\u66F4\u5FEB\u8282\u594F\u3002");
      } else if (results.holdStability != null) {
        notes.push("\u957F\u97F3\u7B26\u7684\u4FDD\u6301\u8F83\u7A33\u5B9A\uFF0C\u53EF\u4EE5\u7EE7\u7EED\u7EC3\u4E60\u5728\u97F3\u7B26\u7ED3\u675F\u65F6\u4E3B\u52A8\u3001\u5E73\u7A33\u5730\u677E\u624B\u3002");
      }
      if (results.accuracy < 60) {
        notes.push("\u8FD9\u4E00\u8F6E\u6709\u8F83\u591A\u63D0\u524D\u6216\u5EF6\u8FDF\u52A8\u4F5C\u3002\u4E0B\u4E00\u6B21\u5148\u542C\u6E05\u56DB\u62CD\u9884\u5907\u62CD\uFF0C\u518D\u8DDF\u968F\u6BCF\u62CD\u63D0\u793A\u3002");
      }
      notes.push("\u8282\u594F\u5206\u6570\u53CD\u6620\u5F53\u524D\u539F\u578B\u7684\u52A8\u4F5C\u65F6\u95F4\u548C\u7A33\u5B9A\u6027\uFF0C\u4E0D\u662F\u533B\u5B66\u8BC4\u4F30\u7ED3\u679C\u3002");
      return notes;
    }
  };

  // src/core/audio.js
  var middleC = 261.63;
  var melody = [
    middleC * 1,
    middleC * 1.25,
    middleC * 1.5,
    middleC * 1.25,
    middleC * 1,
    middleC * 1.335,
    middleC * 1.5,
    middleC * 1.68
  ];
  var AudioEngine = class {
    constructor() {
      this.context = null;
      this.master = null;
      this.nodes = [];
    }
    async ensureContext() {
      if (!this.context) {
        const AudioContextClass = window.AudioContext || window.webkitAudioContext;
        if (!AudioContextClass) throw new Error("This browser does not support Web Audio API.");
        this.context = new AudioContextClass({ latencyHint: "interactive" });
        this.master = this.context.createGain();
        this.master.gain.value = 0.32;
        this.master.connect(this.context.destination);
      }
      if (this.context.state === "suspended") await this.context.resume();
      return this.context;
    }
    track(node) {
      this.nodes.push(node);
      return node;
    }
    tone(frequency, startTime, duration, type = "sine", volume = 0.1, attack = 0.015, release = 0.16) {
      const oscillator = this.track(this.context.createOscillator());
      const gain = this.context.createGain();
      const safeAttack = Math.min(attack, duration * 0.3);
      const safeRelease = Math.min(release, duration * 0.55);
      oscillator.type = type;
      oscillator.frequency.setValueAtTime(frequency, startTime);
      gain.gain.setValueAtTime(1e-4, startTime);
      gain.gain.exponentialRampToValueAtTime(Math.max(2e-4, volume), startTime + safeAttack);
      gain.gain.setValueAtTime(
        Math.max(2e-4, volume),
        Math.max(startTime + safeAttack, startTime + duration - safeRelease)
      );
      gain.gain.exponentialRampToValueAtTime(1e-4, startTime + duration);
      oscillator.connect(gain).connect(this.master);
      oscillator.start(startTime);
      oscillator.stop(startTime + duration + 0.03);
      return { oscillator, gain };
    }
    click(startTime, accent = false) {
      this.tone(accent ? 880 : 660, startTime, 0.09, "triangle", accent ? 0.105 : 0.065, 3e-3, 0.06);
    }
    kick(startTime) {
      const oscillator = this.track(this.context.createOscillator());
      const gain = this.context.createGain();
      oscillator.type = "sine";
      oscillator.frequency.setValueAtTime(105, startTime);
      oscillator.frequency.exponentialRampToValueAtTime(48, startTime + 0.13);
      gain.gain.setValueAtTime(0.13, startTime);
      gain.gain.exponentialRampToValueAtTime(1e-4, startTime + 0.2);
      oscillator.connect(gain).connect(this.master);
      oscillator.start(startTime);
      oscillator.stop(startTime + 0.22);
    }
    async playSong(song, options = {}) {
      await this.ensureContext();
      this.stopAll();
      const startOffset = Math.max(0, Math.min(song.totalSeconds, Number(options.startOffset) || 0));
      const countInBeats = options.countInBeats ?? (startOffset > 0 ? 0 : song.countInBeats);
      const lead = 0.18;
      const startAt = this.context.currentTime + lead;
      const countInDuration = countInBeats * song.beatSeconds;
      const songStartAt = startAt + countInDuration;
      const outputLatency = this.context.outputLatency || this.context.baseLatency || 0.02;
      const songStartPerf = performance.now() + (songStartAt - this.context.currentTime + outputLatency) * 1e3;
      for (let beat = 0; beat < countInBeats; beat += 1) {
        this.click(startAt + beat * song.beatSeconds, beat === 0);
      }
      const totalBeats = Math.ceil(song.totalBeats);
      for (let beat = 0; beat < totalBeats; beat += 1) {
        const beatTime = beat * song.beatSeconds;
        const halfBeatTime = beatTime + song.beatSeconds * 0.5;
        if (beatTime >= startOffset - 0.025) {
          const time = songStartAt + beatTime - startOffset;
          if (beat % 2 === 0) this.kick(time);
        }
        if (halfBeatTime >= startOffset - 0.025) {
          this.click(songStartAt + halfBeatTime - startOffset, false);
        }
      }
      const chordRoots = [middleC, 220, 174.61, 196, middleC, 174.61];
      for (let bar = 0; bar < song.totalBeats / 4; bar += 1) {
        const root = chordRoots[bar % chordRoots.length];
        const barStart = bar * 4 * song.beatSeconds;
        const barEnd = barStart + 4 * song.beatSeconds;
        if (barEnd <= startOffset) continue;
        const soundingStart = Math.max(barStart, startOffset);
        const start = songStartAt + soundingStart - startOffset;
        const duration = Math.max(0.08, barEnd - soundingStart - 0.08);
        this.tone(root, start, duration, "sine", 0.025, 0.12, 0.35);
        this.tone(root * 1.25, start, duration, "sine", 0.018, 0.15, 0.35);
        this.tone(root * 1.5, start, duration, "sine", 0.015, 0.15, 0.4);
      }
      song.notes.forEach((note, index) => {
        const noteEnd = note.time + note.duration;
        if (noteEnd <= startOffset) return;
        const frequency = melody[index % melody.length];
        const remaining = noteEnd - startOffset;
        if (note.time >= startOffset - 0.04) {
          const time = songStartAt + note.time - startOffset;
          this.tone(frequency, time, Math.max(0.22, song.beatSeconds * 0.7), "sine", 0.095, 0.012, 0.16);
          this.tone(frequency * 2, time, 0.16, "triangle", 0.025, 8e-3, 0.1);
        } else if (note.type === "long") {
          this.tone(frequency * 1.3, songStartAt, Math.max(0.1, remaining), "sine", 0.04, 0.04, 0.16);
        }
        if (note.type === "long" && noteEnd - 0.07 >= startOffset) {
          this.tone(
            frequency * 1.5,
            songStartAt + noteEnd - 0.07 - startOffset,
            0.24,
            "sine",
            0.052,
            0.012,
            0.16
          );
        }
      });
      options.onCountIn?.();
      return {
        songStartPerf,
        outputLatencyMs: Math.round(outputLatency * 1e3),
        startOffset,
        totalDurationMs: countInDuration * 1e3 + (song.totalSeconds - startOffset) * 1e3
      };
    }
    stopAll() {
      for (const node of this.nodes.splice(0)) {
        try {
          if (typeof node.stop === "function") node.stop();
          node.disconnect?.();
        } catch {
        }
      }
    }
    stop() {
      this.stopAll();
    }
  };

  // src/core/logger.js
  var STORAGE_KEY = NG.prefix+"summaries";
  function makeSessionId() {
    return globalThis.crypto?.randomUUID?.() ?? `ng-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  }
  function downsample(samples, maximum = 360) {
    if (!Array.isArray(samples) || samples.length <= maximum) return samples ?? [];
    const stride = (samples.length - 1) / (maximum - 1);
    return Array.from({ length: maximum }, (_, index) => samples[Math.round(index * stride)]);
  }
  function loadSessions(storage = NG.store) {
    try {
      const parsed = JSON.parse(storage.getItem(STORAGE_KEY) || "[]");
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }
  function saveSession(session, storage = NG.store) {
    const common={session_id:platformSessionId||session.id,source:platformMode?"platform":source instanceof MockSensorSource?"sim":"sensor"};
    window.ftRecord(session,session.game==="balloon"?
      {...common,game_id:"balloon_flight",quality_ok:!balloonRound.ftBad,target:balloonRound.hoverPressure,tolerance:balloonRound.effectiveTolerance,samples:balloonRound.ftData||[]}:
      {...common,game_id:"rhythm_training",quality_ok:!rhythmState.ftBad,finished:!session.metrics.manualStop,notes:window.ftChart(),on:platformMode?.30:.14,off:platformMode?.15:.065,samples:rhythmState.ftData||[]});
    const sessions2 = loadSessions(storage);
    const compact = {
      ...session,
      id: session.id || makeSessionId(),
      samples: downsample(session.samples)
    };
    const next = [compact, ...sessions2].slice(0, 80);
    try{storage.setItem(STORAGE_KEY, JSON.stringify(next));}catch{showToast("记录空间不足，请导出本局数据");}
    window.dispatchEvent(new CustomEvent("ng-v3-round",{detail:compact}));
    return compact;
  }
  function csvCell(value) {
    const text = value == null ? "" : String(value);
    return `"${text.split('"').join('""')}"`;
  }
  function sessionsToCsv(sessions2) {
    const columns = [
      "id",
      "startedAt",
      "game",
      "score",
      "durationSeconds",
      "accuracy",
      "meanErrorMs",
      "holdScore",
      "releaseScore",
      "landingScore",
      "maxCombo"
    ];
    const rows = sessions2.map(
      (session) => columns.map((column) => {
        if (column in session) return csvCell(session[column]);
        return csvCell(session.metrics?.[column]);
      }).join(",")
    );
    return [columns.join(","), ...rows].join("\n");
  }

  // src/render/balloon-renderer.js
  var TAU = Math.PI * 2;
  function roundedRect(ctx, x, y, width, height, radius) {
    ctx.beginPath();
    ctx.roundRect(x, y, width, height, radius);
  }
  function drawCloud(ctx, x, y, scale, alpha = 1) {
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.fillStyle = "#ffffff";
    ctx.beginPath();
    ctx.ellipse(x, y, 44 * scale, 15 * scale, 0, 0, TAU);
    ctx.ellipse(x - 19 * scale, y - 8 * scale, 24 * scale, 18 * scale, 0, 0, TAU);
    ctx.ellipse(x + 11 * scale, y - 15 * scale, 32 * scale, 23 * scale, 0, 0, TAU);
    ctx.ellipse(x + 41 * scale, y - 5 * scale, 24 * scale, 15 * scale, 0, 0, TAU);
    ctx.fill();
    ctx.restore();
  }
  function drawBalloon(ctx, x, y, scale, pressure, hoverPressure, velocity, stage) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(Math.max(-0.1, Math.min(0.1, -velocity * 0.25)));
    const width = 92 * scale;
    const height = 112 * scale;
    const hit = Math.max(0, pressure - hoverPressure);
    const flame = stage === "landing" ? Math.max(0, pressure - 0.14) : Math.max(0, pressure - 0.32);
    if (flame > 0) {
      const gradient = ctx.createRadialGradient(0, 68 * scale, 2, 0, 68 * scale, 24 * scale);
      gradient.addColorStop(0, "rgba(255, 241, 177, 1)");
      gradient.addColorStop(0.45, "rgba(255, 175, 75, 0.95)");
      gradient.addColorStop(1, "rgba(239, 103, 74, 0)");
      ctx.fillStyle = gradient;
      ctx.beginPath();
      ctx.ellipse(0, 68 * scale, (10 + flame * 17) * scale, (17 + flame * 22) * scale, 0, 0, TAU);
      ctx.fill();
    }
    ctx.shadowColor = "rgba(19, 64, 84, 0.18)";
    ctx.shadowBlur = 22 * scale;
    ctx.shadowOffsetY = 13 * scale;
    const envelope = ctx.createLinearGradient(-width / 2, -height / 2, width / 2, height / 2);
    envelope.addColorStop(0, "#ffd391");
    envelope.addColorStop(0.57, "#f5a06f");
    envelope.addColorStop(1, "#df6c5e");
    ctx.fillStyle = envelope;
    ctx.beginPath();
    ctx.moveTo(0, -height * 0.56);
    ctx.bezierCurveTo(width * 0.5, -height * 0.55, width * 0.58, -height * 0.05, width * 0.22, height * 0.32);
    ctx.bezierCurveTo(width * 0.12, height * 0.43, width * 0.08, height * 0.48, 4 * scale, height * 0.48);
    ctx.lineTo(-4 * scale, height * 0.48);
    ctx.bezierCurveTo(-width * 0.08, height * 0.48, -width * 0.12, height * 0.43, -width * 0.22, height * 0.32);
    ctx.bezierCurveTo(-width * 0.58, -height * 0.05, -width * 0.5, -height * 0.55, 0, -height * 0.56);
    ctx.closePath();
    ctx.fill();
    ctx.shadowColor = "transparent";
    ctx.save();
    ctx.clip();
    ctx.fillStyle = "rgba(255,255,255,0.17)";
    ctx.beginPath();
    ctx.moveTo(-width * 0.14, -height * 0.56);
    ctx.bezierCurveTo(-width * 0.03, -height * 0.15, -width * 0.02, height * 0.21, -6 * scale, height * 0.48);
    ctx.lineTo(10 * scale, height * 0.48);
    ctx.bezierCurveTo(7 * scale, height * 0.18, 4 * scale, -height * 0.17, -width * 0.05, -height * 0.56);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "rgba(113, 62, 54, 0.13)";
    ctx.beginPath();
    ctx.moveTo(width * 0.2, -height * 0.46);
    ctx.bezierCurveTo(width * 0.16, -height * 0.08, width * 0.13, height * 0.2, 8 * scale, height * 0.48);
    ctx.lineTo(width * 0.25, height * 0.36);
    ctx.bezierCurveTo(width * 0.48, height * 0.04, width * 0.44, -height * 0.4, width * 0.2, -height * 0.46);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
    ctx.strokeStyle = "rgba(255,255,255,0.68)";
    ctx.lineWidth = Math.max(1, scale);
    ctx.beginPath();
    ctx.moveTo(-22 * scale, height * 0.45);
    ctx.lineTo(-14 * scale, height * 0.77);
    ctx.moveTo(22 * scale, height * 0.45);
    ctx.lineTo(14 * scale, height * 0.77);
    ctx.stroke();
    roundedRect(ctx, -19 * scale, height * 0.74, 38 * scale, 27 * scale, 5 * scale);
    const basket = ctx.createLinearGradient(0, height * 0.74, 0, height);
    basket.addColorStop(0, "#b9753f");
    basket.addColorStop(1, "#75401f");
    ctx.fillStyle = basket;
    ctx.fill();
    ctx.strokeStyle = "rgba(255, 222, 165, 0.65)";
    ctx.lineWidth = 2 * scale;
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(-13 * scale, height * 0.84);
    ctx.lineTo(13 * scale, height * 0.84);
    ctx.moveTo(-10 * scale, height * 0.92);
    ctx.lineTo(10 * scale, height * 0.92);
    ctx.stroke();
    if (hit > 0) {
      ctx.globalAlpha = Math.min(0.5, 0.15 + hit * 0.6);
      ctx.strokeStyle = "#fff7cf";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(0, 0, width * 0.62 + Math.sin(performance.now() / 180) * 2, 0, TAU);
      ctx.stroke();
    }
    ctx.restore();
  }
  function drawBalloonScene(ctx, width, height, snapshot, frame, elapsed) {
    const sky = ctx.createLinearGradient(0, 0, 0, height);
    sky.addColorStop(0, "#78bfd9");
    sky.addColorStop(0.55, "#b7e0ed");
    sky.addColorStop(1, "#e3f0f3");
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, width, height);
    const sun = ctx.createRadialGradient(width * 0.82, height * 0.19, 2, width * 0.82, height * 0.19, 92);
    sun.addColorStop(0, "rgba(255,246,203,0.95)");
    sun.addColorStop(0.22, "rgba(255,224,158,0.72)");
    sun.addColorStop(1, "rgba(255,224,158,0)");
    ctx.fillStyle = sun;
    ctx.beginPath();
    ctx.arc(width * 0.82, height * 0.19, 92, 0, TAU);
    ctx.fill();
    drawCloud(ctx, elapsed * 11 % (width + 180) - 90, height * 0.2, 0.85, 0.62);
    drawCloud(ctx, width - (elapsed * 7 + 130) % (width + 180), height * 0.34, 0.62, 0.42);
    drawCloud(ctx, (elapsed * 5 + 310) % (width + 180) - 90, height * 0.47, 0.45, 0.36);
    const top = 42;
    const bottom = height - 30;
    const altitudeToY = (altitude2) => bottom - altitude2 * (bottom - top - 18);
    ctx.save();
    ctx.setLineDash([6, 7]);
    ctx.lineWidth = 1;
    ctx.strokeStyle = "rgba(19, 91, 121, 0.35)";
    ctx.fillStyle = "rgba(255,255,255,0.1)";
    const cruiseTop = altitudeToY(0.72);
    const cruiseBottom = altitudeToY(0.56);
    ctx.fillRect(18, cruiseTop, width - 36, cruiseBottom - cruiseTop);
    ctx.beginPath();
    ctx.moveTo(18, cruiseTop);
    ctx.lineTo(width - 18, cruiseTop);
    ctx.moveTo(18, cruiseBottom);
    ctx.lineTo(width - 18, cruiseBottom);
    ctx.stroke();
    ctx.restore();
    ctx.fillStyle = "rgba(19, 69, 92, 0.78)";
    ctx.font = '700 10px "PingFang SC", "Microsoft YaHei", sans-serif';
    ctx.fillText("\u5DE1\u822A\u76EE\u6807\u533A", 29, cruiseTop + 15);
    const horizon = height * 0.77;
    ctx.fillStyle = "#8bc4d4";
    ctx.beginPath();
    ctx.moveTo(0, horizon + 24);
    ctx.bezierCurveTo(width * 0.18, horizon - 23, width * 0.29, horizon + 38, width * 0.46, horizon + 4);
    ctx.bezierCurveTo(width * 0.64, horizon - 30, width * 0.73, horizon + 35, width, horizon - 9);
    ctx.lineTo(width, height);
    ctx.lineTo(0, height);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "#5a9fb6";
    ctx.beginPath();
    ctx.moveTo(0, horizon + 42);
    ctx.bezierCurveTo(width * 0.22, horizon + 8, width * 0.36, horizon + 57, width * 0.55, horizon + 34);
    ctx.bezierCurveTo(width * 0.73, horizon + 13, width * 0.9, horizon + 48, width, horizon + 27);
    ctx.lineTo(width, height);
    ctx.lineTo(0, height);
    ctx.closePath();
    ctx.fill();
    const landingX = width * 0.5;
    const landingY = height - 28;
    ctx.strokeStyle = "rgba(255,255,255,0.8)";
    ctx.fillStyle = "rgba(255,255,255,0.18)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.ellipse(landingX, landingY, Math.min(92, width * 0.12), 14, 0, 0, TAU);
    ctx.fill();
    ctx.stroke();
    ctx.strokeStyle = "rgba(255,255,255,0.45)";
    ctx.setLineDash([5, 5]);
    ctx.beginPath();
    ctx.ellipse(landingX, landingY, Math.min(61, width * 0.08), 8, 0, 0, TAU);
    ctx.stroke();
    ctx.setLineDash([]);
    const altitude = snapshot?.altitude ?? 0.045;
    const pressure = frame?.pressure ?? 0;
    const sway = Math.sin(elapsed * 0.62) * 14 * altitude + (altitude - 0.1) * (snapshot?.velocity ?? 0) * 90;
    const x = Math.max(65, Math.min(width - 65, width * 0.5 + sway));
    const y = altitudeToY(altitude) - 30;
    const scale = Math.max(0.62, Math.min(0.86, width / 760));
    drawBalloon(
      ctx,
      x,
      y,
      scale,
      pressure,
      snapshot?.hoverPressure ?? 0.48,
      snapshot?.velocity ?? 0,
      snapshot?.stage ?? "ready"
    );
    if (!snapshot?.started) {
      ctx.save();
      roundedRect(ctx, width / 2 - 155, 20, 310, 38, 19);
      ctx.fillStyle = "rgba(19, 69, 92, 0.64)";
      ctx.fill();
      ctx.fillStyle = "#effbf7";
      ctx.textAlign = "center";
      ctx.font = '700 11px "PingFang SC", "Microsoft YaHei", sans-serif';
      ctx.fillText("\u70B9\u51FB\u201C\u5F00\u59CB\u8BAD\u7EC3\u201D\uFF0C\u63E1\u4F4F\u5E76\u4FDD\u6301\uFF0C\u518D\u6162\u6162\u677E\u624B", width / 2, 44);
      ctx.restore();
    } else if (snapshot.stage === "launch") {
      ctx.fillStyle = "rgba(19,69,92,0.76)";
      ctx.font = '750 11px "PingFang SC", "Microsoft YaHei", sans-serif';
      ctx.fillText("\u7EE7\u7EED\u52A0\u529B \xB7 \u8BA9\u70ED\u6C14\u7403\u8FDB\u5165\u5DE1\u822A\u9AD8\u5EA6", 28, 28);
    } else if (snapshot.stage === "cruise") {
      ctx.fillStyle = "rgba(19,69,92,0.76)";
      ctx.font = '750 11px "PingFang SC", "Microsoft YaHei", sans-serif';
      ctx.fillText(
        `\u7A33\u4F4F\u538B\u529B \xB7 \u5DE1\u822A\u4FDD\u6301 ${Math.min(snapshot.cruiseElapsed, snapshot.cruiseTarget).toFixed(1)} / ${snapshot.cruiseTarget.toFixed(1)} s`,
        28,
        28
      );
    } else if (snapshot.stage === "landing") {
      ctx.fillStyle = "rgba(19,69,92,0.80)";
      ctx.font = '750 11px "PingFang SC", "Microsoft YaHei", sans-serif';
      ctx.fillText("\u7F13\u6162\u51CF\u5C0F\u63E1\u529B \xB7 \u8BA9\u538B\u529B\u66F2\u7EBF\u5E73\u7A33\u4E0B\u964D", 28, 28);
    }
  }

  // src/render/rhythm-renderer.js
  var TAU2 = Math.PI * 2;
  function glowCircle(ctx, x, y, radius, color) {
    const glow = ctx.createRadialGradient(x, y, 0, x, y, radius * 2.4);
    glow.addColorStop(0, color);
    glow.addColorStop(1, "rgba(80,180,190,0)");
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(x, y, radius * 2.4, 0, TAU2);
    ctx.fill();
  }
  function roundedRect2(ctx, x, y, width, height, radius) {
    ctx.beginPath();
    ctx.roundRect(x, y, width, height, radius);
  }
  function drawRhythmScene(ctx, width, height, state) {
    const bg = ctx.createLinearGradient(0, 0, 0, height);
    bg.addColorStop(0, "#102e40");
    bg.addColorStop(0.55, "#143b4c");
    bg.addColorStop(1, "#0e2635");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, width, height);
    for (let index = 0; index < 32; index += 1) {
      const x = index * 137 % 997 / 997 * width;
      const y = index * 89 % 431 / 431 * height;
      const alpha = 0.12 + index * 17 % 31 / 100;
      ctx.fillStyle = `rgba(178, 227, 232, ${alpha})`;
      ctx.beginPath();
      ctx.arc(x, y, index % 5 === 0 ? 1.5 : 0.8, 0, TAU2);
      ctx.fill();
    }
    const laneX = width / 2;
    const hitY = height - 76;
    const topY = 38;
    const lookAhead = 3.15;
    const pixelsPerSecond = (hitY - topY) / lookAhead;
    const laneGradient = ctx.createLinearGradient(laneX - 76, 0, laneX + 76, 0);
    laneGradient.addColorStop(0, "rgba(9, 30, 42, 0)");
    laneGradient.addColorStop(0.5, "rgba(76, 157, 179, 0.12)");
    laneGradient.addColorStop(1, "rgba(9, 30, 42, 0)");
    ctx.fillStyle = laneGradient;
    ctx.fillRect(laneX - 76, 0, 152, height);
    ctx.strokeStyle = "rgba(165, 225, 230, 0.11)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(laneX, 0);
    ctx.lineTo(laneX, height);
    ctx.stroke();
    const { song, songTime, judge, pressure, feedback } = state;
    if (song && judge) {
      for (let beat = 0; beat <= song.totalBeats; beat += 1) {
        const beatTime = beat * song.beatSeconds;
        const delta = beatTime - songTime;
        if (delta < -0.16 || delta > lookAhead) continue;
        const y = hitY - delta * pixelsPerSecond;
        const alpha = Math.max(0, 1 - Math.max(0, delta) / lookAhead) * 0.2;
        ctx.strokeStyle = `rgba(164, 222, 227, ${alpha})`;
        ctx.lineWidth = beat % 4 === 0 ? 1.4 : 0.7;
        ctx.beginPath();
        ctx.moveTo(laneX - 74, y);
        ctx.lineTo(laneX + 74, y);
        ctx.stroke();
      }
      for (const item of judge.notes.values()) {
        const note = item.note;
        const noteEnd = note.time + note.duration;
        if (songTime - noteEnd > 0.42) continue;
        if (item.finalScore != null && songTime > noteEnd + 0.15) continue;
        const startY = hitY - (note.time - songTime) * pixelsPerSecond;
        if (note.type === "short") {
          if (startY < -35 || startY > height + 35) continue;
          const radius = 21;
          glowCircle(ctx, laneX, startY, 18, "rgba(86, 203, 211, 0.22)");
          const fill = ctx.createLinearGradient(laneX - radius, startY - radius, laneX + radius, startY + radius);
          fill.addColorStop(0, "#88e0df");
          fill.addColorStop(1, "#5596c3");
          ctx.fillStyle = fill;
          ctx.beginPath();
          ctx.arc(laneX, startY, radius, 0, TAU2);
          ctx.fill();
          ctx.strokeStyle = "rgba(255,255,255,0.46)";
          ctx.lineWidth = 3;
          ctx.stroke();
          ctx.fillStyle = "rgba(255,255,255,0.78)";
          ctx.beginPath();
          ctx.arc(laneX - 6, startY - 7, 4, 0, TAU2);
          ctx.fill();
        } else {
          const endY = hitY - (noteEnd - songTime) * pixelsPerSecond;
          if (endY > height + 40 || startY < -55) continue;
          const top = Math.max(topY - 18, endY);
          const bottom = Math.min(hitY + 28, startY);
          if (bottom <= top) continue;
          const fill = ctx.createLinearGradient(0, top, 0, bottom);
          fill.addColorStop(0, "#ffd18f");
          fill.addColorStop(1, "#e97c67");
          ctx.fillStyle = fill;
          roundedRect2(ctx, laneX - 21, top, 42, Math.max(30, bottom - top), 21);
          ctx.fill();
          ctx.strokeStyle = "rgba(255,255,255,0.45)";
          ctx.lineWidth = 2;
          ctx.stroke();
          ctx.fillStyle = "rgba(255,255,255,0.28)";
          roundedRect2(ctx, laneX - 7, top + 9, 6, Math.max(12, bottom - top - 18), 3);
          ctx.fill();
          ctx.fillStyle = "rgba(255,255,255,0.82)";
          ctx.beginPath();
          ctx.arc(laneX, startY, 6, 0, TAU2);
          ctx.fill();
          if (item.started && item.finalScore == null) {
            ctx.fillStyle = "rgba(255, 231, 170, 0.26)";
            roundedRect2(ctx, laneX - 28, top - 5, 56, bottom - top + 10, 28);
            ctx.fill();
          }
        }
      }
    }
    const pressurePulse = 1 + Math.max(0, pressure - 0.2) * 0.22;
    glowCircle(ctx, laneX, hitY, 30 * pressurePulse, `rgba(94, 202, 207, ${0.18 + pressure * 0.18})`);
    ctx.strokeStyle = "rgba(191, 241, 241, 0.72)";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(laneX, hitY, 39 * pressurePulse, 0, TAU2);
    ctx.stroke();
    ctx.strokeStyle = "rgba(255,255,255,0.16)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(laneX, hitY, 52, 0, TAU2);
    ctx.stroke();
    ctx.fillStyle = "rgba(224, 244, 245, 0.75)";
    ctx.textAlign = "center";
    ctx.font = '700 9px "PingFang SC", "Microsoft YaHei", sans-serif';
    ctx.fillText("\u63E1\u7D27 / \u677E\u5F00\u52A8\u4F5C\u8BC6\u522B\u7EBF", laneX, hitY + 64);
    if (songTime < 0 && song) {
      const beatsLeft = Math.max(1, Math.ceil(-songTime / song.beatSeconds));
      ctx.save();
      ctx.fillStyle = "rgba(10, 31, 43, 0.58)";
      ctx.beginPath();
      ctx.arc(laneX, hitY - 130, 67, 0, TAU2);
      ctx.fill();
      ctx.strokeStyle = "rgba(255, 208, 137, 0.74)";
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.arc(laneX, hitY - 130, 58, -Math.PI / 2, -Math.PI / 2 + TAU2 * (1 - -songTime % song.beatSeconds / song.beatSeconds));
      ctx.stroke();
      ctx.fillStyle = "#fff2d4";
      ctx.font = "700 44px Georgia, serif";
      ctx.fillText(String(beatsLeft), laneX, hitY - 116);
      ctx.font = '700 10px "PingFang SC", "Microsoft YaHei", sans-serif';
      ctx.fillText("\u9884\u5907\u62CD", laneX, hitY - 94);
      ctx.restore();
    }
    if (feedback) {
      const age = performance.now() - feedback.at;
      if (age < 900) {
        const alpha = Math.max(0, 1 - age / 900);
        ctx.save();
        ctx.globalAlpha = alpha;
        ctx.textAlign = "center";
        ctx.fillStyle = feedback.color || "#ffe0a5";
        ctx.font = '800 24px "PingFang SC", "Microsoft YaHei", sans-serif';
        ctx.fillText(feedback.text, laneX, hitY - 94 - age * 0.025);
        if (feedback.detail) {
          ctx.fillStyle = "rgba(230, 246, 247, 0.8)";
          ctx.font = '600 10px "PingFang SC", "Microsoft YaHei", sans-serif';
          ctx.fillText(feedback.detail, laneX, hitY - 72 - age * 0.025);
        }
        ctx.restore();
      }
    }
    if (state.active && song && songTime >= -0.1) {
      const progress = Math.max(0, Math.min(1, songTime / song.totalSeconds));
      ctx.fillStyle = "rgba(255,255,255,0.1)";
      roundedRect2(ctx, 25, 23, width * 0.27, 4, 2);
      ctx.fill();
      ctx.fillStyle = "#f5bd73";
      roundedRect2(ctx, 25, 23, width * 0.27 * progress, 4, 2);
      ctx.fill();
      ctx.fillStyle = "rgba(223,244,245,0.78)";
      ctx.textAlign = "left";
      ctx.font = '700 9px "PingFang SC", "Microsoft YaHei", sans-serif';
      ctx.fillText(`${song.bpm} BPM \xB7 \u63E1\u7D27\u548C\u677E\u5F00\u90FD\u7531\u538B\u529B\u4F20\u611F\u5668\u8BC6\u522B`, 25, 43);
    }
  }

  // src/platform/platformClient.js
  var PlatformApiError = class extends Error {
    constructor(message, status = 0, detail = "") {
      super(message);
      this.name = "PlatformApiError";
      this.status = status;
      this.detail = detail;
    }
  };
  function normalizeBaseUrl(baseUrl) {
    if (baseUrl) return baseUrl.replace(/\/+$/, "");
    if (typeof window !== "undefined" && /^https?:$/.test(window.location.protocol)) {
      return window.location.origin;
    }
    throw new PlatformApiError("Platform API requires an http(s) page origin.");
  }
  function readPlatformSessionId(locationLike = globalThis.location) {
    try {
      return new URL(locationLike.href).searchParams.get("session_id");
    } catch {
      return null;
    }
  }
  var PlatformClient = class {
    constructor({
      sessionId,
      baseUrl = "",
      fetchImpl = globalThis.fetch?.bind(globalThis),
      timeoutMs = 12e3
    }) {
      if (!sessionId) throw new PlatformApiError("Missing platform session_id.");
      if (typeof fetchImpl !== "function") throw new PlatformApiError("fetch is unavailable.");
      this.sessionId = sessionId;
      this.baseUrl = normalizeBaseUrl(baseUrl);
      this.fetchImpl = fetchImpl;
      this.timeoutMs = timeoutMs;
    }
    async request(path, { method = "GET", body, timeoutMs = this.timeoutMs } = {}) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), timeoutMs);
      try {
        const response = await this.fetchImpl(`${this.baseUrl}${path}`, {
          method,
          credentials: "same-origin",
          headers: body === void 0 ? void 0 : { "Content-Type": "application/json" },
          body: body === void 0 ? void 0 : JSON.stringify(body),
          signal: controller.signal
        });
        const contentType = response.headers?.get?.("content-type") || "";
        const data = contentType.includes("json") ? await response.json() : await response.text();
        if (!response.ok) {
          const detail = typeof data === "string" ? data : data?.detail ? typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail) : JSON.stringify(data);
          throw new PlatformApiError(`Platform request failed (${response.status}).`, response.status, detail);
        }
        return data;
      } catch (error) {
        if (error instanceof PlatformApiError) throw error;
        if (error?.name === "AbortError") {
          throw new PlatformApiError("Platform request timed out.");
        }
        throw new PlatformApiError(error?.message || "Platform request failed.");
      } finally {
        clearTimeout(timer);
      }
    }
    async createSession({ userId, gameId }) {
      return this.request("/api/games/sessions", {
        method: "POST",
        body: { user_id: userId, game_id: gameId }
      });
    }
    async getConfig() {
      return this.request(`/api/games/config/${encodeURIComponent(this.sessionId)}`);
    }
    async action(action) {
      if (!["start", "pause", "resume", "exit"].includes(action)) {
        throw new PlatformApiError(`Unsupported game action: ${action}`);
      }
      return this.request(
        `/api/games/sessions/${encodeURIComponent(this.sessionId)}/${action}`,
        { method: "POST", body: {} }
      );
    }
    async submitResult({ userId, gameId, score, durationSeconds, accuracyPct }) {
      const payload = {
        session_id: this.sessionId,
        user_id: userId,
        game_id: gameId,
        score: Math.round(score),
        duration_s: Number(durationSeconds),
        accuracy_pct: Number(accuracyPct)
      };
      return this.request("/api/games/results", {
        method: "POST",
        body: payload,
        timeoutMs: 2e4
      });
    }
    getWebSocketUrl() {
      let url;
      try {
        url = new URL(this.baseUrl);
      } catch {
        throw new PlatformApiError("Cannot derive the WebSocket address from the page origin.");
      }
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      url.pathname = "/ws/sensors";
      url.search = "";
      url.hash = "";
      url.searchParams.set("session_id", this.sessionId);
      return url.toString();
    }
  };

  // src/platform/PlatformSensorSource.js
  var PlatformSensorSource = class {
    constructor(client, { connectionTimeoutMs = 5e3, onStateChange, onDisconnect } = {}) {
      this.kind = "platform";
      this.client = client;
      this.connectionTimeoutMs = connectionTimeoutMs;
      this.onStateChange = onStateChange;
      this.onDisconnect = onDisconnect;
      this.socket = null;
      this.status = "idle";
      this.state = "ready";
      this.latest = null;
      this.pendingEvents = [];
      this.seenSequences = /* @__PURE__ */ new Set();
      this.frameCount = 0;
      this.droppedFrames = 0;
    }
    async connect() {
      if (typeof WebSocket === "undefined") {
        throw new PlatformApiError("This browser does not support WebSocket.");
      }
      const url = this.client.getWebSocketUrl();
      this.status = "connecting";
      this.socket = new WebSocket(url);
      await new Promise((resolve, reject) => {
        let settled = false;
        const timer = setTimeout(() => {
          if (settled) return;
          settled = true;
          this.status = "disconnected";
          this.socket?.close();
          reject(new PlatformApiError("Platform sensor WebSocket timed out."));
        }, this.connectionTimeoutMs);
        this.socket.addEventListener("open", () => {
          if (settled) return;
          settled = true;
          clearTimeout(timer);
          this.status = "connected";
          resolve();
        });
        this.socket.addEventListener("error", () => {
          if (settled) return;
          settled = true;
          clearTimeout(timer);
          this.status = "disconnected";
          reject(new PlatformApiError("Platform sensor WebSocket could not connect."));
        });
        this.socket.addEventListener("message", (event) => this.receive(event.data));
        this.socket.addEventListener("close", () => {
          if (this.status === "closed") return;
          if (this.status !== "disconnected") {
            this.status = "disconnected";
            this.state = "disconnected";
            this.onStateChange?.("disconnected");
            this.onDisconnect?.();
          }
        });
      });
      return this;
    }
    receive(rawData) {
      let message;
      try {
        message = JSON.parse(rawData);
      } catch {
        return;
      }
      const pressure = Number(
        message.normalized_force ?? (Number.isFinite(Number(message.grip)) ? Number(message.grip) / 100 : NaN)
      );
      if (!Number.isFinite(pressure)) return;
      const seq = message.seq;
      const duplicate = seq != null && this.seenSequences.has(seq);
      if (duplicate) {
        this.droppedFrames += 1;
        return;
      }
      if (seq != null) {
        this.seenSequences.add(seq);
        if (this.seenSequences.size > 256) {
          const oldest = this.seenSequences.values().next().value;
          this.seenSequences.delete(oldest);
        }
      }
      const receivedAt = performance.now() / 1e3;
      const state = typeof message.state === "string" ? message.state : this.state;
      if(state==='playing')NG.rec.sensor(message,pressure);
      const previousState = this.state;
      this.state = state;
      if (message.grip_event) {
        this.pendingEvents.push({
          type: "onset",
          t: receivedAt,
          pressure: clamp(pressure),
          source: "platform"
        });
      }
      if (message.release_event) {
        this.pendingEvents.push({
          type: "release",
          t: receivedAt,
          pressure: clamp(pressure),
          source: "platform"
        });
      }
      this.latest = {
        pressure: clamp(pressure),
        grip: Number.isFinite(Number(message.grip)) ? Number(message.grip) : clamp(pressure) * 100,
        emg: Number.isFinite(Number(message.emg)) ? Number(message.emg) : 0,
        hallPct: message.hall_pct ?? null,
        hallRaw: message.hall_raw ?? null,
        fsrRaw: message.fsr_raw ?? null,
        timestampMs: message.timestamp_ms ?? null,
        deviceTimeMs: message.time_ms ?? null,
        seq: seq ?? null,
        sensorSeq: message.sensor_seq ?? null,
        receivedAt
      };
      this.frameCount += 1;
      if (state !== previousState) this.onStateChange?.(state);
    }
    sample(nowSeconds) {
      const events = this.pendingEvents.splice(0);
      if (!this.latest) {
        return {
          t: nowSeconds,
          pressure: 0,
          emg: 0,
          quality: 0,
          platformEvents: events,
          state: this.state
        };
      }
      const age = Math.max(0, nowSeconds - this.latest.receivedAt);
      const freshness = clamp(1 - age / 0.35);
      const transportQuality = this.status === "connected" ? 1 : 0;
      return {
        t: nowSeconds,
        pressure: this.latest.pressure,
        emg: this.latest.emg,
        quality: freshness * transportQuality,
        platformEvents: events,
        state: this.state,
        timestampMs: this.latest.timestampMs,
        seq: this.latest.seq
      };
    }
    overrideStateFromAction(state) {
      if (typeof state === "string") this.state = state;
    }
    setTarget() {
    }
    setKey() {
    }
    reset() {
    }
    close() {
      this.status = "closed";
      this.state = "closed";
      if (this.socket && this.socket.readyState < WebSocket.CLOSING) {
        this.socket.close(1e3, "game closed");
      }
    }
  };

  // src/main.js
  var $ = (selector) => document.querySelector(selector);
  var $$ = (selector) => [...document.querySelectorAll(selector)];
  var TOLERANCE_KEY = NG.prefix+"tolerance";
  var MIN_BALLOON_TOLERANCE = 0.1;
  var MAX_BALLOON_TOLERANCE = 0.18;
  var platformSessionId = readPlatformSessionId();
  var platformMode = Boolean(platformSessionId);
  var source = platformMode ? null : createSensorSource();
  var platformClient = null;
  var platformConfig = null;
  var platformState = null;
  var platformReady = false;
  var platformDisconnectHandled = false;
  var platformPendingResult = null;
  var platformActionInFlight = false;
  var replayInFlight = false;
  var processor = new SignalProcessor();
  var audio = new AudioEngine();
  var pressureSlider = $("#pressure-slider");
  var mobilePressure = $("#mobile-pressure");
  var rhythmPressure = $("#rhythm-pressure");
  var pulseButton = $("#pulse-button");
  var currentView = "home";
  var sessions = loadSessions();
  var balloonRound = new BalloonRound({
    tolerance: clamp(Number(NG.store.getItem(TOLERANCE_KEY)) || 0.14, MIN_BALLOON_TOLERANCE, MAX_BALLOON_TOLERANCE)
  });
  var balloonRunning = false;
  var balloonSaved = false;
  var rhythmState = {
    active: false,
    finished: false,
    song: null,
    judge: null,
    startPerf: 0,
    durationMs: 0,
    feedback: null,
    samples: [],
    latencyMs: 0
  };
  var resultAgainAction = null;
  var previousFrameSeconds = performance.now() / 1e3;
  var toastTimer = null;
  var pulseActive = false;
  var viewMeta = {
    home: ["NEUROGRIP / OVERVIEW", "\u8BAD\u7EC3\u6982\u89C8"],
    balloon: ["NEUROGRIP / BALLOON FLIGHT", "\u70ED\u6C14\u7403\u5EB7\u590D\u6E38\u620F"],
    rhythm: ["NEUROGRIP / RHYTHM TRAINING", "\u97F3\u4E50\u8282\u594F\u5EB7\u590D\u6E38\u620F"],
    logs: ["NEUROGRIP / SESSION HISTORY", "\u8BAD\u7EC3\u8BB0\u5F55"]
  };
  var phaseLabels = {
    idle: "\u9759\u606F",
    rising: "\u52A0\u529B",
    holding: "\u4FDD\u6301",
    relaxing: "\u677E\u529B",
    signal: "\u4FE1\u53F7\u5F31"
  };
  var motionLabels = {
    idle: "\u5E73\u7A33",
    rising: "\u538B\u529B\u4E0A\u5347",
    holding: "\u538B\u529B\u7A33\u5B9A",
    relaxing: "\u538B\u529B\u4E0B\u964D",
    signal: "\u8BF7\u68C0\u67E5\u63A5\u89E6"
  };
  function showToast(message) {
    const toast = $("#toast");
    toast.textContent = message;
    toast.classList.add("show");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => toast.classList.remove("show"), 2600);
  }
  function platformErrorText(error) {
    if (error?.status === 409) return "\u5F53\u524D\u672A\u6821\u51C6\u3001\u4FE1\u53F7\u65E0\u6548\u6216\u4F1A\u8BDD\u72B6\u6001\u4E0D\u5141\u8BB8\u8BE5\u64CD\u4F5C\u3002";
    if (error?.status === 422) return "\u5E73\u53F0\u62D2\u7EDD\u4E86\u8BF7\u6C42\uFF0C\u8BF7\u68C0\u67E5\u4F1A\u8BDD\u548C\u6570\u636E\u5B57\u6BB5\u3002";
    if (error?.status === 404) return "\u5E73\u53F0\u627E\u4E0D\u5230\u5F53\u524D\u4F1A\u8BDD\uFF0C\u8BF7\u8FD4\u56DE Games \u91CD\u65B0\u521B\u5EFA\u3002";
    return error?.message || "\u5E73\u53F0\u8FDE\u63A5\u53D1\u751F\u9519\u8BEF\u3002";
  }
  function syncPlatformControls() {
    if (!platformMode) return;
    if (replayInFlight || (["finished","exited"].includes(platformState) && window.requestNextRound)) {
      for (const id of ["#balloon-start", "#rhythm-start", "#result-again"]) {
        $(id).disabled = replayInFlight;
        $(id).textContent = replayInFlight ? "正在准备…" : "再来一局";
      }
      for (const id of ["#balloon-reset", "#rhythm-stop"]) {
        $(id).disabled = replayInFlight;
        $(id).textContent = "查看记录";
      }
      return;
    }
    const unavailable = !platformReady || ["finished", "exited", "disconnected", "closed"].includes(platformState);
    const primaryLabel = platformState === "playing" ? "\u6682\u505C\u8BAD\u7EC3" : platformState === "paused" ? "\u7EE7\u7EED\u8BAD\u7EC3" : platformState === "finished" ? "\u5DF2\u5B8C\u6210\u5E76\u4FDD\u5B58" : platformState === "exited" ? "\u5DF2\u9000\u51FA" : "\u5F00\u59CB\u8BAD\u7EC3";
    $("#balloon-start").textContent = primaryLabel;
    $("#rhythm-start").textContent = primaryLabel;
    $("#balloon-start").disabled = unavailable;
    $("#rhythm-start").disabled = unavailable;
    $("#balloon-reset").textContent = platformMode ? "\u9000\u51FA\u672C\u5C40" : "\u91CD\u7F6E";
    $("#rhythm-stop").textContent = platformMode ? "\u9000\u51FA\u672C\u5C40" : "\u505C\u6B62";
    $("#balloon-reset").disabled = !platformReady || ["finished", "exited", "disconnected", "closed"].includes(platformState);
    $("#rhythm-stop").disabled = !platformReady || ["finished", "exited", "disconnected", "closed"].includes(platformState);
    if (platformMode) {
      pulseButton.disabled = true;
      pressureSlider.disabled = true;
      mobilePressure.disabled = true;
      rhythmPressure.disabled = true;
    }
    if (platformState === "paused") {
      $("#balloon-status").textContent = "\u5DF2\u6682\u505C";
      $("#rhythm-status").textContent = "\u5DF2\u6682\u505C";
    }
  }
  function pausePlatformGame() {
    if (currentView === "balloon" && balloonRunning) {
      balloonRound.lastTime = performance.now() / 1e3;
    }
    if (currentView === "rhythm" && rhythmState.active && !rhythmState.finished) {
      rhythmState.pausedAtTime = clamp(rhythmTime(), 0, rhythmState.song.totalSeconds);
      rhythmState.feedback = null;
      audio.stop();
    }
  }
  async function resumePlatformGame() {
    if (currentView === "balloon" && balloonRunning) {
      balloonRound.lastTime = performance.now() / 1e3;
      return;
    }
    if (currentView === "rhythm" && rhythmState.active && !rhythmState.finished) {
      const offset = rhythmState.pausedAtTime ?? 0;
      const timing = await safeSong(rhythmState.song, { startOffset: offset, countInBeats: 0 });
      rhythmState.startPerf = timing.songStartPerf - offset * 1e3;
      rhythmState.pausedAtTime = null;
      rhythmState.latencyMs = timing.outputLatencyMs;
    }
  }
  async function handleExternalPlatformState(nextState) {
    if (!platformReady || platformActionInFlight || nextState === platformState) return;
    const previous = platformState;
    if (nextState === "paused" && previous === "playing") {
      platformState = nextState;
      pausePlatformGame();
    } else if (nextState === "playing" && previous === "paused") {
      platformState = nextState;
      try {
        await resumePlatformGame();
      } catch (error) {
        showToast(platformErrorText(error));
      }
    } else if (["finished", "exited"].includes(nextState)) {
      platformState = nextState;
      NG.rec.interrupt("platform_end");
      platformReady = false;
      audio.stop();
    } else {
      platformState = nextState;
    }
    syncPlatformControls();
  }
  function handlePlatformDisconnect() {
    if (platformDisconnectHandled) return;
    platformDisconnectHandled = true;
    platformReady = false;
    platformState = "disconnected"; NG.rec.interrupt("disconnect");
    if (currentView === "rhythm" && rhythmState.active && !rhythmState.finished) {
      rhythmState.pausedAtTime = clamp(rhythmTime(), 0, rhythmState.song.totalSeconds);
    }
    audio.stop();
    $("#balloon-status").textContent = "\u8FDE\u63A5\u5DF2\u65AD\u5F00";
    $("#rhythm-status").textContent = "\u8FDE\u63A5\u5DF2\u65AD\u5F00";
    if (typeof source?.setKey === "function") source?.setKey?.("up", false);
    showToast("\u5E73\u53F0\u4F20\u611F\u5668\u8FDE\u63A5\u5DF2\u65AD\u5F00\u3002\u672C\u5C40\u4E0D\u518D\u8BA1\u5206\uFF0C\u8BF7\u8FD4\u56DE\u5E73\u53F0\u91CD\u65B0\u5F00\u5C40\u3002");
    syncPlatformControls();
  }
  async function initializePlatformMode() {
    syncPlatformControls();
    $("#source-label").textContent = "\u5E73\u53F0\u8FDE\u63A5\u4E2D";
    try {
      platformClient = new PlatformClient({ sessionId: platformSessionId });
      platformConfig = NG.config?.session_id===platformSessionId ? NG.config : await platformClient.getConfig();
      if('platform:'+platformConfig.user_id!==NG.owner) throw new Error('重开档案不匹配');
      const expectedGame = new URLSearchParams(location.search).get('game');
      if (expectedGame && platformConfig.game_id !== expectedGame) {
        throw new Error(`\u5E73\u53F0\u4F1A\u8BDD\u5C5E\u4E8E ${platformConfig.game_id}\uFF0C\u4F46\u6253\u5F00\u7684\u662F ${expectedGame}\u3002`);
      }
      if (platformConfig.state !== "ready") {
        throw new Error("\u8BE5\u4F1A\u8BDD\u4E0D\u662F ready \u72B6\u6001\uFF0C\u8BF7\u8FD4\u56DE\u5E73\u53F0\u91CD\u65B0\u521B\u5EFA\u3002");
      }
      platformState = platformConfig.state;
      source = new PlatformSensorSource(platformClient, {
        onStateChange: (state) => {
          void handleExternalPlatformState(state);
        },
        onDisconnect: handlePlatformDisconnect
      });
      await source.connect();
      platformReady = true;
      platformDisconnectHandled = false;
      const gameView = platformConfig.game_id === "balloon_flight" ? "balloon" : "rhythm";
      switchView(gameView);
      syncPlatformControls();
      showToast("\u5E73\u53F0\u4F20\u611F\u5668\u5DF2\u8FDE\u63A5\uFF0C\u7B49\u5F85\u5F00\u59CB\u8BAD\u7EC3");
    } catch (error) {
      platformReady = false;
      platformState = "disconnected"; NG.rec.interrupt("disconnect");
      source?.close?.();
      $("#page-title").textContent = "\u5E73\u53F0\u8FDE\u63A5\u5931\u8D25";
      $("#balloon-status").textContent = "\u79BB\u7EBF";
      $("#rhythm-status").textContent = "\u79BB\u7EBF";
      showToast(platformErrorText(error));
      syncPlatformControls();
    }
  }
  async function runPlatformAction(action) {
    if (!platformReady) {
      showToast("\u5E73\u53F0\u5C1A\u672A\u8FDE\u63A5\u6216\u672C\u5C40\u5DF2\u7ECF\u7ED3\u675F\u3002");
      return null;
    }
    platformActionInFlight = true;
    try {
      const result = await platformClient.action(action);
      source.overrideStateFromAction(result.state);
      return result.state;
    } catch (error) {
      showToast(platformErrorText(error));
      return null;
    } finally {
      platformActionInFlight = false;
    }
  }
  async function replayPlatformRound() {
    if (replayInFlight || !["finished","exited"].includes(platformState) || !window.requestNextRound) return;
    replayInFlight = true;
    syncPlatformControls();
    try {
      platformSessionId = await window.requestNextRound();
      $("#result-dialog").close();
      platformState = null;
      await initializePlatformMode();
      if (platformReady) await handlePlatformPrimary(platformConfig.game_id);
    } catch (error) {
      showToast(error.message);
    } finally {
      replayInFlight = false;
      syncPlatformControls();
    }
  }
  async function handlePlatformPrimary(gameId) {
    if (["finished","exited"].includes(platformState)) return replayPlatformRound();
    if (!platformReady) {
      showToast("\u5E73\u53F0\u5C1A\u672A\u8FDE\u63A5\u6216\u672C\u5C40\u5DF2\u7ECF\u7ED3\u675F\u3002");
      return;
    }
    let action = null;
    if (platformState === "ready") action = "start";
    else if (platformState === "playing") action = "pause";
    else if (platformState === "paused") action = "resume";
    if (!action) return;
    const nextState = await runPlatformAction(action);
    if (!nextState) return;
    platformState = nextState;
    if (action === "start") {
      if (gameId === "balloon_flight") startBalloon();
      else await startRhythm();
    } else if (action === "pause") {
      pausePlatformGame();
    } else if (action === "resume") {
      await resumePlatformGame();
    }
    syncPlatformControls();
  }
  async function exitPlatformSession(gameId) {
    if (["finished","exited"].includes(platformState) && window.requestNextRound) {
      $("#result-logs").click();
      return;
    }
    if (!platformReady || !["ready", "playing", "paused"].includes(platformState)) return;
    if (platformState === "playing") pausePlatformGame();
    const nextState = await runPlatformAction("exit");
    if (!nextState) return;
    platformState = nextState;
    NG.rec.interrupt("exit");
    platformReady = false;
    audio.stop();
    balloonRunning = false;
    rhythmState.active = false;
    rhythmState.finished = true;
    source?.close?.();
    syncPlatformControls();
    showToast(`${gameId === "balloon_flight" ? "\u70ED\u6C14\u7403" : "\u8282\u594F"}\u4F1A\u8BDD\u5DF2\u9000\u51FA\uFF0C\u672A\u63D0\u4EA4\u6210\u7EE9`);
  }
  async function submitPlatformResult({ score, durationSeconds, accuracyPct }) {
    if (!platformMode || !platformClient || !platformConfig) return;
    platformPendingResult = {
      score: Math.round(clamp(Number(score) || 0, 0, 1e9)),
      durationSeconds: Math.max(0.05, Number(durationSeconds) || 0.05),
      accuracyPct: clamp(Number(accuracyPct) || 0, 0, 100)
    };
    $("#result-again").disabled = true;
    $("#result-again").textContent = "\u6B63\u5728\u63D0\u4EA4\u2026";
    try {
      await platformClient.submitResult({
        userId: platformConfig.user_id,
        gameId: platformConfig.game_id,
        ...platformPendingResult
      });
      platformPendingResult = null;
      platformState = "finished";
        window.dispatchEvent(new Event("ng-round-saved"));
      platformReady = false;
      source?.overrideStateFromAction?.("finished");
      source?.close?.();
      $("#result-subtitle").textContent += " \u6210\u7EE9\u5DF2\u63D0\u4EA4\u5230\u5E73\u53F0\u3002";
      $("#result-again").textContent = window.requestNextRound ? "再来一局" : "返回平台";
      $("#result-again").disabled = false;
      resultAgainAction = window.requestNextRound ? replayPlatformRound : null;
      showToast("\u6210\u7EE9\u5DF2\u6210\u529F\u63D0\u4EA4\u5230\u5E73\u53F0");
    } catch (error) {
      $("#result-subtitle").textContent = "\u6E38\u620F\u7ED3\u679C\u5DF2\u751F\u6210\uFF0C\u4F46\u5E73\u53F0\u63D0\u4EA4\u5931\u8D25\u3002\u53EF\u70B9\u51FB\u201C\u91CD\u8BD5\u63D0\u4EA4\u201D\u3002";
      $("#result-again").textContent = "\u91CD\u8BD5\u63D0\u4EA4";
      $("#result-again").disabled = false;
      const retry = () => {
        void submitPlatformResult({
          score: platformPendingResult.score,
          durationSeconds: platformPendingResult.durationSeconds,
          accuracyPct: platformPendingResult.accuracyPct
        });
      };
      retry.keepDialogOpen = true;
      resultAgainAction = retry;
      showToast(`\u5E73\u53F0\u63D0\u4EA4\u5931\u8D25\uFF1A${platformErrorText(error)}`);
    }
    syncPlatformControls();
  }
  function switchView(view) {
    if (!viewMeta[view]) return;
    if (currentView === "rhythm" && view !== "rhythm" && rhythmState.active) {
      abortRhythm();
    }
    if(currentView==="balloon" && view!=="balloon" && balloonRunning) resetBalloon();
    currentView = view;
    document.querySelectorAll(".nav-item[data-view]").forEach(el=>{if(el.dataset.view===view)el.setAttribute('aria-current','page');else el.removeAttribute('aria-current')})
    $$(".view").forEach((section) => section.classList.toggle("active", section.id === `view-${view}`));
    $$("[data-view]").forEach((button) => button.classList.toggle("active", button.dataset.view === view && button.classList.contains("nav-item")));
    $("#page-eyebrow").textContent = viewMeta[view][0];
    $("#page-title").textContent = viewMeta[view][1];
    $("#page-title").focus({preventScroll:true});window.scrollTo(0,0);
    if (view === "home") renderHome();
    if (view === "logs") renderLogs();
  }
  function syncPressureInputs(value) {
    const percent = Math.round(clamp(value) * 100);
    pressureSlider.value = String(value);
    mobilePressure.value = String(value);
    rhythmPressure.value = String(value);
    $("#slider-output").textContent = `${percent}%`;
    $("#mobile-pressure-output").textContent = `${percent}%`;
    $("#rhythm-pressure-output").textContent = `${percent}%`;
  }
  function setSimulatedPressure(value) {
    if (!(source instanceof MockSensorSource)) return;
    clearPulseUi();
    source.cancelPulse();
    source.setTarget(value);
    syncPressureInputs(value);
  }
  function clearPulseUi() {
    pulseActive = false;
    pulseButton.classList.remove("is-active");
  }
  function beginPulse() {
    if (!(source instanceof MockSensorSource) || pulseActive) return;
    source.setPulse(true);
    pulseActive = true;
    pulseButton.classList.add("is-active");
  }
  function endPulse() {
    if (!(source instanceof MockSensorSource) || !pulseActive) return;
    source.setPulse(false);
    clearPulseUi();
  }
  function bindSimulator() {
    [pressureSlider, mobilePressure, rhythmPressure].forEach((input) => {
      input.addEventListener("input", () => setSimulatedPressure(Number(input.value)));
    });
    const ignoredTag = (target) => target?.closest?.("input,textarea,select,button,a,summary,dialog,[contenteditable]");
    window.addEventListener("keydown", (event) => {
      if (ignoredTag(event.target) || event.ctrlKey || event.metaKey || event.altKey) return;
      if (!["balloon", "rhythm", "home"].includes(currentView)) return;
      if (event.code === "Space") {
        beginPulse();
        event.preventDefault();
        return;
      }
      const key = event.key.toLowerCase();
      if (["arrowup", "w"].includes(key)) {
        source?.setKey?.("up", true);
        event.preventDefault();
      }
      if (["arrowdown", "s"].includes(key)) {
        source?.setKey?.("down", true);
        event.preventDefault();
      }
    });
    window.addEventListener("keyup", (event) => {
      if (event.code === "Space") {
        endPulse();
        return;
      }
      const key = event.key.toLowerCase();
      if (["arrowup", "w"].includes(key)) source?.setKey?.("up", false);
      if (["arrowdown", "s"].includes(key)) source?.setKey?.("down", false);
    });
    window.addEventListener("blur", () => {
      endPulse();
      source?.setKey?.("up", false);
      source?.setKey?.("down", false);
    });
    pulseButton.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      pulseButton.setPointerCapture?.(event.pointerId);
      beginPulse();
    });
    ["pointerup", "pointercancel", "lostpointercapture"].forEach((name) => {
      pulseButton.addEventListener(name, (event) => {
        event.preventDefault();
        endPulse();
      });
    });
    pulseButton.addEventListener("keydown", (event) => {
      if (event.code === "Enter" || event.code === "Space") {
        event.preventDefault();
        beginPulse();
      }
    });
    pulseButton.addEventListener("keyup", (event) => {
      if (event.code === "Enter" || event.code === "Space") {
        event.preventDefault();
        endPulse();
      }
    });
  }
  function updateSharedUI(frame, nowSeconds) {
    if (source instanceof MockSensorSource) {
      const target = source.target;
      if (Math.abs(Number(pressureSlider.value) - target) > 4e-3) syncPressureInputs(target);
    }
    const percent = Math.round(frame.pressure * 100);
    const quality = Math.round(frame.quality * 100);
    const phase = phaseLabels[frame.phase] || "\u9759\u606F";
    $("#sidebar-pressure").textContent = `${percent}%`;
    $("#sidebar-pressure-bar").style.width = `${percent}%`;
    $("#sidebar-quality").textContent = `${quality}%`;
    $("#hero-pressure").textContent = frame.pressure.toFixed(2);
    $("#dashboard-pressure").textContent = frame.pressure.toFixed(2);
    $("#dashboard-pressure-fill").style.width = `${percent}%`;
    $("#dashboard-phase").textContent = phase;
    $("#dashboard-rate").textContent = `${frame.rate >= 0 ? "+" : ""}${frame.rate.toFixed(2)}`;
    $("#dashboard-motion").textContent = motionLabels[frame.phase] || "\u5F85\u68C0\u6D4B";
    const sourceLabel = $("#source-label");
    if (source?.kind === "platform") {
      const platformStatus = {
        connecting: "\u5E73\u53F0\u8FDE\u63A5\u4E2D",
        connected: platformState === "playing" ? "\u5E73\u53F0\u4F20\u611F\u5668\xB7\u8BAD\u7EC3\u4E2D" : platformState === "paused" ? "\u5E73\u53F0\u4F20\u611F\u5668\xB7\u5DF2\u6682\u505C" : "\u5E73\u53F0\u4F20\u611F\u5668\xB7\u5DF2\u8FDE\u63A5",
        disconnected: "\u5E73\u53F0\u8FDE\u63A5\u5DF2\u65AD\u5F00",
        closed: "\u5E73\u53F0\u8FDE\u63A5\u5DF2\u5173\u95ED"
      };
      sourceLabel.textContent = platformStatus[source.status] || "\u5E73\u53F0\u4F20\u611F\u5668";
    } else if (source?.kind === "websocket") {
      const status = source.status === "connected" ? "WebSocket\u5DF2\u8FDE\u63A5" : source.status === "connecting" ? "\u6B63\u5728\u8FDE\u63A5\u786C\u4EF6" : "\u786C\u4EF6\u672A\u8FDE\u63A5";
      sourceLabel.textContent = status;
    } else {
      sourceLabel.textContent = "\u6A21\u62DF\u4F20\u611F\u5668";
    }
    if (currentView === "balloon") updateBalloonHud(frame);
    if (currentView === "rhythm") updateRhythmLiveHud(frame);
  }
  function updateBalloonHud(frame) {
    const snapshot = balloonRound.snapshot();
    const stage = snapshot.stage;
    const stageLabels = {
      ready: "\u672A\u5F00\u59CB",
      launch: "\u6B63\u5728\u5347\u7A7A",
      cruise: "\u4FDD\u6301\u5DE1\u822A",
      landing: "\u7F13\u6162\u964D\u843D",
      complete: "\u8BAD\u7EC3\u5B8C\u6210"
    };
    $("#balloon-status").textContent = platformMode && platformState === "disconnected" ? "\u8FDE\u63A5\u5DF2\u65AD\u5F00" : platformMode && platformState === "paused" ? "\u5DF2\u6682\u505C" : balloonRunning ? stageLabels[stage] : snapshot.complete ? "\u8BAD\u7EC3\u5B8C\u6210" : "\u672A\u5F00\u59CB";
    $("#balloon-pressure").textContent = `${Math.round(frame.pressure * 100)}%`;
    $("#balloon-pressure-bar").style.width = `${frame.pressure * 100}%`;
    const low = Math.max(0, snapshot.hoverPressure - snapshot.recognitionTolerance) * 100;
    const high = Math.min(1, snapshot.hoverPressure + snapshot.recognitionTolerance) * 100;
    $("#balloon-target-label").textContent = `\u76EE\u6807\u533A ${Math.round(low)}%\u2013${Math.round(high)}%`;
    $("#balloon-target-band").style.left = `${low}%`;
    $("#balloon-target-band").style.width = `${high - low}%`;
    $("#balloon-hold-progress").textContent = `${Math.min(snapshot.cruiseElapsed, snapshot.cruiseTarget).toFixed(1)} / ${snapshot.cruiseTarget.toFixed(1)} s`;
    $("#balloon-hold-bar").style.width = `${clamp(snapshot.cruiseElapsed / snapshot.cruiseTarget) * 100}%`;
    $("#balloon-live-score").textContent = snapshot.metrics ? `${snapshot.metrics.total}` : snapshot.started ? "\u8FDB\u884C\u4E2D" : "\u2014";
    const order = ["ready", "launch", "cruise", "complete"];
    const currentIndex = order.indexOf(stage);
    $$("#balloon-stages .stage").forEach((item, index) => {
      item.classList.toggle("active", index === currentIndex && (balloonRunning || stage === "complete"));
      item.classList.toggle("done", currentIndex > index);
    });
    const tips = {
      ready: "\u70B9\u51FB\u201C\u5F00\u59CB\u8BAD\u7EC3\u201D\uFF0C\u6309\u4F4F Space \u6216\u201C\u6A21\u62DF\u63E1\u7D27\u201D\u6309\u94AE\u8BA9\u70ED\u6C14\u7403\u5347\u7A7A",
      launch: "\u7EE7\u7EED\u6309\u4F4F\u8BA9\u70ED\u6C14\u7403\u5347\u7A7A\uFF1B\u63A5\u8FD1\u5DE1\u822A\u533A\u57DF\u540E\uFF0C\u7528\u6ED1\u6746\u628A\u538B\u529B\u964D\u5230\u76EE\u6807\u533A",
      cruise: "\u628A\u538B\u529B\u4FDD\u6301\u5728\u9EC4\u8272\u76EE\u6807\u533A\uFF0C\u5B8C\u6210\u4E09\u79D2\u5DE1\u822A",
      complete: "\u5DE1\u822A\u6EE1\u4E09\u79D2\uFF0C\u5DF2\u81EA\u52A8\u751F\u6210\u5F97\u5206"
    };
    $("#balloon-tip").textContent = tips[stage] || tips.ready;
    if (!platformMode) {
      $("#balloon-start").textContent = snapshot.started && !snapshot.complete ? "\u91CD\u65B0\u5F00\u59CB" : "\u5F00\u59CB\u8BAD\u7EC3";
    }
  }
  function beginCurve(game){
    NG.rec.begin(game,platformMode?'platform':source instanceof MockSensorSource?'sim':'sensor',platformSessionId,makeSessionId())
  }
  function startBalloon() {
    beginCurve('balloon_flight');
    $("#balloon-canvas").focus();
    clearPulseUi();
    if (source instanceof MockSensorSource) {
      source.reset();
      syncPressureInputs(0);
    }
    processor.reset();
    audio.stop();
    balloonRound = new BalloonRound({
      tolerance: clamp(Number(NG.store.getItem(TOLERANCE_KEY)) || 0.14, MIN_BALLOON_TOLERANCE, MAX_BALLOON_TOLERANCE)
    });
    balloonRunning = true;
    balloonSaved = false;
    balloonRound.start(performance.now() / 1e3);
    $("#result-dialog").close();
    $("#balloon-tip").textContent = platformMode ? "\u5E73\u53F0\u8BAD\u7EC3\u8FDB\u884C\u4E2D\uFF1A\u63E1\u538B\u6570\u636E\u6765\u81EA\u5DF2\u6821\u51C6\u7684\u63E1\u529B\u7403" : "\u6309\u4F4F Space \u6A21\u62DF\u63E1\u7D27\uFF1B\u6ED1\u6746\u53EF\u7528\u4E8E\u66F4\u7F13\u6162\u5730\u8C03\u8282\u538B\u529B";
  }
  function resetBalloon() {
    NG.rec.interrupt("reset");
    balloonRunning = false;
    balloonSaved = false;
    balloonRound.reset();
    processor.reset();
    clearPulseUi();
    if (source instanceof MockSensorSource) {
      source.reset();
      syncPressureInputs(0);
    }
    showToast("\u70ED\u6C14\u7403\u8BAD\u7EC3\u5DF2\u91CD\u7F6E");
  }
  function finishBalloon() {
    if (balloonSaved || !balloonRound.metrics) return;
    balloonSaved = true;
    balloonRunning = false;
    if (source instanceof MockSensorSource) {
      clearPulseUi();
      source.setTarget(0);
      syncPressureInputs(0);
    }
    audio.stop();
    const metrics = balloonRound.metrics;
    const feedback = balloonRound.feedback();
    const previousTolerance = balloonRound.tolerance;
    let nextTolerance = previousTolerance;
    if (metrics.total >= 85) nextTolerance = Math.max(MIN_BALLOON_TOLERANCE, previousTolerance - 0.02);
    else if (metrics.total < 60) nextTolerance = Math.min(MAX_BALLOON_TOLERANCE, previousTolerance + 0.02);
    NG.store.setItem(TOLERANCE_KEY,String(nextTolerance));
    if(nextTolerance!==previousTolerance) NG.store.setItem(NG.prefix+"lastChange",JSON.stringify({before:previousTolerance,after:nextTolerance,direction:nextTolerance<previousTolerance?"narrow":"wide",at:new Date().toISOString()}));
    metrics.targetTolerance = Number(nextTolerance.toFixed(2));
    const baseTime = balloonRound.samples[0]?.t ?? performance.now() / 1e3;
    const samples = balloonRound.samples.map((sample) => ({
      t: Number((sample.t - baseTime).toFixed(3)),
      pressure: Number(sample.pressure.toFixed(4)),
      altitude: Number(sample.altitude.toFixed(4)),
      stage: sample.stage
    }));
    const session = saveSession({
      id: makeSessionId(),
      startedAt: (/* @__PURE__ */ new Date()).toISOString(),
      game: "balloon",
      gameLabel: "\u70ED\u6C14\u7403\u5EB7\u590D\u6E38\u620F",
      score: metrics.total,
      durationSeconds: metrics.duration,
      metrics,
      feedback,
      samples
    });
    sessions = loadSessions();
    renderHome();
    renderLogs();
    showResult(session);
    if (platformMode) {
      void submitPlatformResult({
        score: metrics.total,
        durationSeconds: Math.max(0.05, metrics.duration),
        accuracyPct: metrics.holdScore
      });
    }
  }
  function colorForScore(score) {
    if (score >= 80) return "#83e1c1";
    if (score >= 48) return "#ffd08a";
    return "#ff9c8c";
  }
  function showResult(session) {
    window.ftShow(session);
    const isBalloon = session.game === "balloon";
    const metrics = session.metrics || {};
    const cruiseResult = isBalloon && metrics.completion === "cruise";
    $("#result-eyebrow").textContent = cruiseResult ? "BALLOON FLIGHT \xB7 CRUISE COMPLETE" : isBalloon ? "BALLOON FLIGHT \xB7 COMPLETE" : "RHYTHM TRAINING \xB7 COMPLETE";
    $("#result-title").textContent = cruiseResult ? "\u4E09\u79D2\u5DE1\u822A\u5B8C\u6210\uFF0C\u6210\u7EE9\u5DF2\u751F\u6210" : isBalloon ? "\u8FD9\u6B21\u70ED\u6C14\u7403\u843D\u5730\u4E86" : "\u8FD9\u4E00\u8F6E\u8282\u594F\u8BAD\u7EC3\u5B8C\u6210";
    $("#result-subtitle").textContent = cruiseResult ? session.score >= 85 ? "\u5DE1\u822A\u538B\u529B\u7A33\u5B9A\uFF0C\u7CFB\u7EDF\u5DF2\u81EA\u52A8\u8BA1\u5206\u5E76\u7565\u5FAE\u6536\u7A84\u4E0B\u4E00\u6B21\u76EE\u6807\u3002" : session.score >= 60 ? "\u5DF2\u5B8C\u6210\u4E09\u79D2\u5DE1\u822A\uFF0C\u7CFB\u7EDF\u5DF2\u81EA\u52A8\u4FDD\u5B58\u6210\u7EE9\uFF1B\u53EF\u4F9D\u636E\u66F2\u7EBF\u51CF\u5C11\u76EE\u6807\u533A\u8FB9\u7F18\u6CE2\u52A8\u3002" : "\u5DF2\u5B8C\u6210\u4E09\u79D2\u5DE1\u822A\uFF0C\u7ED3\u679C\u5DF2\u81EA\u52A8\u4FDD\u5B58\uFF1B\u4E0B\u4E00\u6B21\u53EF\u5148\u8BA9\u538B\u529B\u66F4\u63A5\u8FD1\u76EE\u6807\u533A\u4E2D\u95F4\u3002" : session.score >= 85 ? "\u8868\u73B0\u7A33\u5B9A\u3002\u7CFB\u7EDF\u4F1A\u7565\u5FAE\u6536\u7A84\u4E0B\u4E00\u6B21\u7684\u76EE\u6807\u8303\u56F4\u3002" : session.score >= 60 ? "\u52A8\u4F5C\u5DF2\u7ECF\u5F62\u6210\u53EF\u8FA8\u8BA4\u7684\u6A21\u5F0F\uFF0C\u53EF\u4EE5\u4F9D\u636E\u4E0B\u65B9\u66F2\u7EBF\u7EE7\u7EED\u8C03\u6574\u3002" : "\u8FD9\u4E00\u8F6E\u5148\u5EFA\u7ACB\u57FA\u7EBF\uFF0C\u4E0B\u4E00\u6B21\u628A\u52A8\u4F5C\u653E\u6162\u4E00\u4E9B\u3002";
    $("#result-score").textContent = String(session.score);
    $("#result-score-label").textContent = cruiseResult ? "\u5DE1\u822A\u5F97\u5206" : "\u7EFC\u5408\u5F97\u5206";
    $("#result-score-ring").style.setProperty("--score", `${clamp(session.score, 0, 100)}%`);
    const metricPairs = isBalloon ? cruiseResult ? [
      ["\u5DE1\u822A\u4FDD\u6301", metrics.holdScore],
      ["\u5DE1\u822A\u65F6\u957F", `${metrics.holdSeconds ?? 0} s`],
      ["\u76EE\u6807\u533A\u4E2D\u5FC3", `${Math.round((metrics.hoverPressure ?? 0.5) * 100)}%`],
      ["\u8BC6\u522B\u5BBD\u5BB9\u8303\u56F4", `\xB1${Math.round((metrics.recognitionTolerance ?? 0.175) * 100)}%`],
      ["\u5B8C\u6210\u65B9\u5F0F", "\u6EE13\u79D2\u81EA\u52A8\u8BA1\u5206"],
      ["\u4E0B\u6B21\u76EE\u6807", `\xB1${metrics.targetTolerance ?? balloonRound.tolerance}`]
    ] : [
      ["\u5DE1\u822A\u4FDD\u6301", metrics.holdScore],
      ["\u677E\u624B\u5E73\u6ED1\u5EA6", metrics.releaseScore],
      ["\u843D\u5730\u7A33\u5B9A\u5EA6", metrics.landingScore],
      ["\u677E\u624B\u901F\u5EA6", metrics.releaseRate != null ? `${metrics.releaseRate}/s` : "\u2014"],
      ["\u677E\u624B\u7528\u65F6", `${metrics.releaseSeconds ?? "\u2014"} s`],
      ["\u4E0B\u6B21\u76EE\u6807\u533A", `\xB1${metrics.targetTolerance ?? balloonRound.tolerance}`]
    ] : [
      ["\u8282\u594F\u51C6\u786E\u7387", `${metrics.accuracy ?? 0}%`],
      ["\u5E73\u5747\u65F6\u95F4\u8BEF\u5DEE", metrics.meanErrorMs != null ? `${metrics.meanErrorMs} ms` : "\u2014"],
      ["\u957F\u97F3\u4FDD\u6301", metrics.holdStability != null ? metrics.holdStability : "\u2014"],
      ["\u6700\u9AD8\u8FDE\u51FB", metrics.maxCombo ?? 0],
      ["\u8BC6\u522B\u97F3\u7B26", `${metrics.judged ?? 0}/${metrics.total ?? 0}`],
      ["\u97F3\u9891\u5EF6\u8FDF\u4F30\u8BA1", `${metrics.outputLatencyMs ?? 0} ms`]
    ];
    $("#result-metrics").innerHTML = metricPairs.map(([label, value]) => `<div><span>${label}</span><strong>${value ?? "\u2014"}</strong></div>`).join("");
    $("#curve-legend").textContent = cruiseResult ? "\u538B\u529B\u66F2\u7EBF \xB7 \u9EC4\u8272\u4E3A\u5DE1\u822A\u8BC6\u522B\u533A\u95F4" : isBalloon ? "\u538B\u529B\u66F2\u7EBF \xB7 \u9EC4\u8272\u4E3A\u76EE\u6807\u538B\u529B\u533A\u95F4" : "\u52A8\u4F5C\u538B\u529B \xB7 \u9EC4\u8272\u4E3A\u63E1\u529B\u53C2\u8003\u533A\u95F4";
    const list = $("#result-feedback");
    list.replaceChildren(
      ...(session.feedback || ["\u672C\u8F6E\u5DF2\u5B8C\u6210\u3002"]).map((text) => {
        const item = document.createElement("li");
        item.textContent = text;
        return item;
      })
    );
    if (platformMode) {
      resultAgainAction = null;
      $("#result-again").textContent = "\u6B63\u5728\u63D0\u4EA4\u2026";
      $("#result-again").disabled = true;
    } else {
      $("#result-again").textContent = "\u518D\u7EC3\u4E00\u6B21";
      $("#result-again").disabled = false;
      resultAgainAction = () => {
        switchView(isBalloon ? "balloon" : "rhythm");
        if (isBalloon) startBalloon();
        else startRhythm();
      };
    }
    const dialog = $("#result-dialog");
    if (!dialog.open) dialog.showModal();
    requestAnimationFrame(
      () => drawResultCurve(session.samples || [], isBalloon ? {
        low: (isBalloon ? balloonRound.hoverPressure : 0.32) - (isBalloon ? balloonRound.effectiveTolerance : 0),
        high: (isBalloon ? balloonRound.hoverPressure : 0.32) + (isBalloon ? balloonRound.effectiveTolerance : 0.32)
      } : { low: 0.32, high: 0.64 })
    );
  }
  function prepareCanvas(canvas) {
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) return null;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const pixelWidth = Math.round(rect.width * dpr);
    const pixelHeight = Math.round(rect.height * dpr);
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
      canvas.width = pixelWidth;
      canvas.height = pixelHeight;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, width: rect.width, height: rect.height };
  }
  function drawResultCurve(samples, band) {
    const canvas = $("#result-curve");
    const prepared = prepareCanvas(canvas);
    if (!prepared) return;
    const { ctx, width, height } = prepared;
    ctx.clearRect(0, 0, width, height);
    const left = 28;
    const right = width - 12;
    const top = 12;
    const bottom = height - 20;
    const yFor = (value) => bottom - clamp(value) * (bottom - top);
    ctx.save();
    ctx.fillStyle = "rgba(243, 190, 99, 0.23)";
    ctx.fillRect(left, yFor(band.high), right - left, Math.max(2, yFor(band.low) - yFor(band.high)));
    ctx.strokeStyle = "rgba(68, 99, 92, 0.14)";
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i += 1) {
      const y = top + (bottom - top) * i / 4;
      ctx.beginPath();
      ctx.moveTo(left, y);
      ctx.lineTo(right, y);
      ctx.stroke();
    }
    if (samples.length > 1) {
      const firstTime = samples[0].t;
      const lastTime = samples[samples.length - 1].t || firstTime + 1;
      const xFor = (time) => left + (time - firstTime) / Math.max(1e-3, lastTime - firstTime) * (right - left);
      const gradient = ctx.createLinearGradient(left, 0, right, 0);
      gradient.addColorStop(0, "#3aa991");
      gradient.addColorStop(1, "#ef8a67");
      ctx.strokeStyle = gradient;
      ctx.lineWidth = 3;
      ctx.lineJoin = "round";
      ctx.beginPath();
      samples.forEach((sample, index) => {
        const x = xFor(sample.t);
        const y = yFor(sample.pressure);
        if (index === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
      const last = samples[samples.length - 1];
      ctx.fillStyle = "#ef8a67";
      ctx.beginPath();
      ctx.arc(xFor(last.t), yFor(last.pressure), 4, 0, Math.PI * 2);
      ctx.fill();
    } else {
      ctx.fillStyle = "#82938f";
      ctx.font = '11px "PingFang SC", "Microsoft YaHei", sans-serif';
      ctx.fillText("\u672C\u8F6E\u6CA1\u6709\u53EF\u7528\u7684\u538B\u529B\u6837\u672C", left, height / 2);
    }
    ctx.restore();
  }
  async function startRhythm() {
    if(rhythmState.active)abortRhythm();
    beginCurve('rhythm_training');
    $("#rhythm-canvas").focus();
    $("#result-dialog").close();
    clearPulseUi();
    if (source instanceof MockSensorSource) {
      source.reset();
      syncPressureInputs(0);
    }
    processor.reset();
    const song = createRhythmSong(72, 4);
    const judge = new RhythmJudge(song);
    rhythmState = {
      active: true,
      finished: false,
      song,
      judge,
      startPerf: 0,
      durationMs: 0,
      feedback: null,
      samples: [],
      latencyMs: 0,
      pausedAtTime: null
    };
    $("#rhythm-status").textContent = "\u51C6\u5907";
    $("#rhythm-tip").textContent = "\u56DB\u62CD\u9884\u5907\u62CD\u540E\u5F00\u59CB\u3002\u77ED\u97F3\u7B26\u5408\u62CD\u63E1\u7D27\uFF0C\u957F\u97F3\u7B26\u4FDD\u6301\u5728\u62CD\u5C3E\u677E\u5F00\u3002";
    try {
      const timing = await safeSong(song);
      if(!rhythmState.active||rhythmState.song!==song)return;
      rhythmState.startPerf = timing.songStartPerf;
      rhythmState.durationMs = timing.totalDurationMs;
      rhythmState.latencyMs = timing.outputLatencyMs;
      $("#rhythm-clock").textContent = `${song.bpm} BPM \xB7 ${timing.outputLatencyMs}ms`;
    } catch (error) {
      rhythmState.active = false;
      $("#rhythm-status").textContent = "\u97F3\u9891\u4E0D\u53EF\u7528";
      showToast(error.message || "\u65E0\u6CD5\u542F\u52A8Web Audio\uFF0C\u8BF7\u68C0\u67E5\u6D4F\u89C8\u5668\u6743\u9650");
    }
  }
  function rhythmTime() {
    if (rhythmState.pausedAtTime != null) return rhythmState.pausedAtTime;
    return (performance.now() - rhythmState.startPerf) / 1e3;
  }
  function handleRhythmEvent(event, songTime, pressure) {
    if (!rhythmState.active || !rhythmState.judge) return;
    const results = event.type === "onset" ? rhythmState.judge.onset(songTime, pressure) : event.type === "release" ? rhythmState.judge.release(songTime, pressure) : [];
    const judgment = results.filter(Boolean).at(-1);
    if (!judgment) return;
    const detail = judgment.noteType === "long" ? `\u677E\u624B\u8BEF\u5DEE ${Math.round((judgment.timingError || 0) * 1e3)} ms \xB7 \u4FDD\u6301\u7A33\u5B9A\u5EA6 ${judgment.stability ?? "\u2014"}` : `\u8D77\u59CB\u8BEF\u5DEE ${Math.round((judgment.timingError || 0) * 1e3)} ms`;
    rhythmState.feedback = {
      at: performance.now(),
      text: `${judgment.label} \xB7 ${judgment.score}`,
      detail,
      color: colorForScore(judgment.score)
    };
  }
  function rhythmLiveMetrics() {
    if (!rhythmState.judge) return {};
    const states = [...rhythmState.judge.notes.values()].filter((state) => state.finalScore != null);
    const score = states.length ? states.reduce((sum, state) => sum + state.finalScore, 0) / states.length : 0;
    const errors = states.map((state) => state.timingError).filter(Number.isFinite);
    const hold = states.map((state) => state.stability).filter(Number.isFinite);
    const accurate = states.filter((state) => state.finalScore >= 48).length;
    return {
      score: Math.round(score),
      accuracy: states.length ? Math.round(accurate / states.length * 100) : null,
      errorMs: errors.length ? Math.round(errors.reduce((sum, value) => sum + Math.abs(value), 0) / errors.length * 1e3) : null,
      hold: hold.length ? Math.round(hold.reduce((sum, value) => sum + value, 0) / hold.length) : null,
      combo: rhythmState.judge.combo,
      judged: states.length
    };
  }
  function updateRhythmLiveHud(frame) {
    if (!rhythmState.active) return;
    if (platformMode && platformState !== "playing") return;
    const live = rhythmLiveMetrics();
    $("#rhythm-score").textContent = String(live.score ?? 0);
    $("#rhythm-combo").textContent = String(live.combo ?? 0);
    $("#rhythm-accuracy").textContent = live.accuracy == null ? "\u2014" : `${live.accuracy}%`;
    $("#rhythm-error").textContent = live.errorMs == null ? "\u2014" : `${live.errorMs} ms`;
    $("#rhythm-hold").textContent = live.hold == null ? "\u2014" : String(live.hold);
    const time = rhythmTime();
    $("#rhythm-status").textContent = time < 0 ? "\u9884\u5907\u62CD" : time >= rhythmState.song.totalSeconds ? "\u6536\u5C3E" : "\u8FDB\u884C\u4E2D";
    $("#rhythm-tip").textContent = frame.phase === "signal" ? "\u4FE1\u53F7\u8D28\u91CF\u4E0D\u8DB3\uFF0C\u8BF7\u68C0\u67E5\u4F20\u611F\u5668\u63A5\u89E6" : time < 0 ? "\u8DDF\u968F\u56DB\u62CD\u9884\u5907\u62CD\uFF0C\u51C6\u5907\u8FDB\u5165\u97F3\u4E50" : "\u8DDF\u968F\u97F3\u7B26\u5B8C\u6210\u63E1\u7D27\u3001\u4FDD\u6301\u4E0E\u677E\u5F00";
  }
  function finishRhythm(manual = false) {
    if (!rhythmState.active || rhythmState.finished) return;
    const songTime = rhythmTime();
    rhythmState.judge.finish(songTime);
    rhythmState.finished = true;
    rhythmState.active = false;
    audio.stop();
    const results = rhythmState.judge.results(songTime);
    const feedback = rhythmState.judge.feedback();
    const metrics = {
      ...results,
      bpm: rhythmState.song.bpm,
      outputLatencyMs: rhythmState.latencyMs,
      manualStop: manual
    };
    const samples = rhythmState.samples.map((sample) => ({
      t: Number(sample.t.toFixed(3)),
      pressure: Number(sample.pressure.toFixed(4))
    }));
    const session = saveSession({
      id: makeSessionId(),
      startedAt: (/* @__PURE__ */ new Date()).toISOString(),
      game: "rhythm",
      gameLabel: "\u97F3\u4E50\u8282\u594F\u5EB7\u590D\u6E38\u620F",
      score: results.score,
      durationSeconds: Number(Math.max(0, Math.min(songTime, rhythmState.song.totalSeconds)).toFixed(1)),
      metrics,
      feedback,
      samples
    });
    sessions = loadSessions();
    renderHome();
    renderLogs();
    $("#rhythm-status").textContent = manual ? "\u5DF2\u505C\u6B62" : "\u8BAD\u7EC3\u5B8C\u6210";
    $("#rhythm-tip").textContent = "\u672C\u8F6E\u5DF2\u5B8C\u6210\uFF0C\u7ED3\u679C\u5DF2\u4FDD\u5B58";
    if (source instanceof MockSensorSource) {
      clearPulseUi();
      source.setTarget(0);
      syncPressureInputs(0);
    }
    if (!manual || results.judged > 0) showResult(session);
    else showToast("\u8BAD\u7EC3\u5DF2\u505C\u6B62");
    if (platformMode && !manual) {
      void submitPlatformResult({
        score: results.score,
        durationSeconds: Math.max(0.05, Math.min(songTime, rhythmState.song.totalSeconds)),
        accuracyPct: results.accuracy
      });
    }
  }
  async function safeSong(song,options) {
    try {
      if(window.AudioContext||window.webkitAudioContext)return await audio.playSong(song,options);
    } catch {audio.stop()}
    showToast('音频不可用，已切换至视觉节拍');
    return {songStartPerf:performance.now()+(options?0:4000*song.beatSeconds),totalDurationMs:1000*song.totalSeconds,outputLatencyMs:0};
  }
  function stopRhythm(manual = true) {
    if (rhythmState.active) {
      finishRhythm(manual);
    } else {
      audio.stop();
      $("#rhythm-status").textContent = "\u672A\u5F00\u59CB";
    }
  }
  function abortRhythm() {
    NG.rec.interrupt("exit");
    rhythmState.active = false;
    rhythmState.finished = true;
    audio.stop();
    if (source instanceof MockSensorSource) {
      clearPulseUi();
      source.setTarget(0);
      syncPressureInputs(0);
    }
    $("#rhythm-status").textContent = "\u5DF2\u79BB\u5F00\u8BAD\u7EC3";
    $("#rhythm-tip").textContent = "\u672C\u8F6E\u672A\u4FDD\u5B58\u3002\u70B9\u51FB\u201C\u5F00\u59CB\u8BAD\u7EC3\u201D\u53EF\u4EE5\u91CD\u65B0\u5F00\u59CB\u3002";
  }
  function formatDate(value) {
    const date = new Date(value);
    return new Intl.DateTimeFormat("zh-CN", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false
    }).format(date);
  }
  function detailSummary(session) {
    const metrics = session.metrics || {};
    if (session.game === "balloon") {
      return `\u4FDD\u6301 ${metrics.holdScore ?? "\u2014"} \xB7 \u677E\u624B ${metrics.releaseScore ?? "\u2014"} \xB7 \u843D\u5730 ${metrics.landingScore ?? "\u2014"}`;
    }
    return `\u51C6\u786E\u7387 ${metrics.accuracy ?? "\u2014"}% \xB7 \u8BEF\u5DEE ${metrics.meanErrorMs ?? "\u2014"} ms \xB7 \u8FDE\u51FB ${metrics.maxCombo ?? "\u2014"}`;
  }
  function makeTableButton(session) {
    const button = document.createElement("button");
    button.className = "table-action";
    button.dataset.sessionId = session.id;
    button.textContent = "\u67E5\u770B";
    return button;
  }
  function renderLogs() {
    const tbody = $("#session-table");
    const balloonCount = sessions.filter((session) => session.game === "balloon").length;
    const rhythmCount = sessions.filter((session) => session.game === "rhythm").length;
    $("#logs-count").textContent = String(sessions.length);
    $("#logs-balloon-count").textContent = String(balloonCount);
    $("#logs-rhythm-count").textContent = String(rhythmCount);
    $("#logs-last-score").textContent = sessions[0] ? String(sessions[0].score) : "\u2014";
    if (!sessions.length) {
      tbody.innerHTML = '<tr><td colspan="6"><div class="empty-state">\u8FD8\u6CA1\u6709\u8BAD\u7EC3\u8BB0\u5F55\u3002\u5B8C\u6210\u4EFB\u4E00\u6E38\u620F\u540E\uFF0C\u7ED3\u679C\u4F1A\u51FA\u73B0\u5728\u8FD9\u91CC\u3002</div></td></tr>';
      return;
    }
    tbody.replaceChildren(
      ...sessions.slice(0, 30).map((session) => {
        const row = document.createElement("tr");
        const cells = [
          formatDate(session.startedAt),
          session.gameLabel || (session.game === "balloon" ? "\u70ED\u6C14\u7403\u5EB7\u590D\u6E38\u620F" : "\u97F3\u4E50\u8282\u594F\u5EB7\u590D\u6E38\u620F"),
          session.score,
          `${Math.round(session.durationSeconds || 0)} \u79D2`,
          detailSummary(session)
        ];
        cells.forEach((value, index) => {
          const cell = document.createElement("td");
          if (index === 2) {
            const badge = document.createElement("span");
            badge.className = "score-badge";
            badge.textContent = String(value);
            cell.append(badge);
          } else if (index === 1) {
            const strong = document.createElement("strong");
            strong.textContent = String(value);
            cell.append(strong);
          } else {
            cell.textContent = String(value);
          }
          row.append(cell);
        });
        const action = document.createElement("td");
        action.append(makeTableButton(session));
        row.append(action);
        return row;
      })
    );
  }
  function renderHome() {
    sessions = loadSessions();
    const now = /* @__PURE__ */ new Date();
    const today = sessions.filter((session) => {
      const date = new Date(session.startedAt);
      return date.getFullYear() === now.getFullYear() && date.getMonth() === now.getMonth() && date.getDate() === now.getDate();
    }).length;
    $("#today-count").textContent = String(today);
  }
  function download(filename, content, type) {
    const blob = new Blob([content], { type });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(link.href);
  }
  function bindControls() {
    $$("[data-view]").forEach((button) => button.addEventListener("click", () => switchView(button.dataset.view)));
    $("#balloon-start").addEventListener("click", () => {
      if (platformMode) void handlePlatformPrimary("balloon_flight");
      else startBalloon();
    });
    $("#balloon-reset").addEventListener("click", () => {
      if (platformMode) void exitPlatformSession("balloon_flight");
      else resetBalloon();
    });
    $("#rhythm-start").addEventListener("click", () => {
      if (platformMode) void handlePlatformPrimary("rhythm_training");
      else void startRhythm();
    });
    $("#rhythm-stop").addEventListener("click", () => {
      if (platformMode) void exitPlatformSession("rhythm_training");
      else stopRhythm(true);
    });
    $("#sim-help-button").addEventListener("click", () => $("#sim-dialog").showModal());
    $("#sim-close").addEventListener("click", () => $("#sim-dialog").close());
    $("#result-close").addEventListener("click", () => $("#result-dialog").close());
    $("#result-logs").addEventListener("click", () => {
      $("#result-dialog").close();
      switchView("logs");
    });
    $("#result-again").addEventListener("click", () => {
      const action = resultAgainAction;
      if (!action?.keepDialogOpen) $("#result-dialog").close();
      action?.();
    });
    $("#session-table").addEventListener("click", (event) => {
      const button = event.target.closest("[data-session-id]");
      if (!button) return;
      const session = sessions.find((item) => item.id === button.dataset.sessionId);
      if (session) showResult(session);
    });
    $("#export-csv").addEventListener("click", () => {
      if (!sessions.length) return showToast("\u8FD8\u6CA1\u6709\u53EF\u5BFC\u51FA\u7684\u8BAD\u7EC3\u8BB0\u5F55");
      download(`neurogrip-sessions-${Date.now()}.csv`, sessionsToCsv(sessions), "text/csv;charset=utf-8");
      showToast("CSV\u5DF2\u5BFC\u51FA");
    });
    $("#export-json").addEventListener("click", () => {
      if (!sessions.length) return showToast("\u8FD8\u6CA1\u6709\u53EF\u5BFC\u51FA\u7684\u8BAD\u7EC3\u8BB0\u5F55");
      download(`neurogrip-sessions-${Date.now()}.json`, JSON.stringify(sessions, null, 2), "application/json");
      showToast("JSON\u5DF2\u5BFC\u51FA");
    });
  }
  function animateFrame() {
    const nowSeconds = performance.now() / 1e3;
    const dt = Math.min(0.05, Math.max(1e-3, nowSeconds - previousFrameSeconds));
    previousFrameSeconds = nowSeconds;
    if (!source) {
      requestAnimationFrame(animateFrame);
      return;
    }
    const raw = source.sample(nowSeconds, dt);
    const frame = processor.push(raw);
    if (raw.platformEvents) {
      frame.events = raw.platformEvents;
      frame.phase = raw.quality < 0.55 ? "signal" : raw.platformEvents.some((event) => event.type === "onset") ? "rising" : raw.platformEvents.some((event) => event.type === "release") ? "relaxing" : frame.rate > 0.05 ? "rising" : frame.rate < -0.05 ? "relaxing" : "holding";
    }
    updateSharedUI(frame, nowSeconds);
    if (currentView === "balloon") {
      const canvas = $("#balloon-canvas");
      const prepared = prepareCanvas(canvas);
      if (prepared) {
        let snapshot = balloonRound.snapshot();
        if (balloonRound.started && !balloonRound.complete) {
          if (platformMode && platformState !== "playing") {
            balloonRound.lastTime = nowSeconds;
          } else {
            NG.rec.sample(nowSeconds*1000,frame.pressure,frame.quality);
            snapshot = balloonRound.update(nowSeconds, frame.pressure, frame.quality);
            if (balloonRound.complete) finishBalloon();
          }
        }
        drawBalloonScene(prepared.ctx, prepared.width, prepared.height, snapshot, frame, nowSeconds);
      }
    } else if (currentView === "rhythm") {
      const canvas = $("#rhythm-canvas");
      const prepared = prepareCanvas(canvas);
      if (rhythmState.active && rhythmState.startPerf>0) {
        const time = rhythmTime();
        const acceptingInput = !platformMode || platformState === "playing";
        if(acceptingInput && rhythmState.startPerf>0)NG.rec.sample(nowSeconds*1000,platformMode?raw.pressure:frame.pressure,frame.quality);
        if (acceptingInput && time>=-0.40 && rhythmState.startPerf>0) {
          const a=rhythmState.ftData??=[];
          if(frame.quality<0.55)rhythmState.ftBad=true;
          const p=platformMode?raw.pressure:frame.pressure;
          if(!platformMode||raw.seq==null||raw.seq!==rhythmState.ftSeq){
            a.push([time*1000,p]);rhythmState.ftSeq=raw.seq;
          }
        }
        if (acceptingInput && time >= 0) {
          rhythmState.judge.update(time, frame.pressure);
          rhythmState.samples.push({ t: time, pressure: frame.pressure });
        }
        if (acceptingInput) frame.events.forEach((event) => handleRhythmEvent(event, time, frame.pressure));
        if (acceptingInput && time >= rhythmState.song.totalSeconds + 0.38) finishRhythm(false);
      }
      if (prepared) {
        drawRhythmScene(prepared.ctx, prepared.width, prepared.height, {
          song: rhythmState.song,
          songTime: rhythmState.active ? rhythmTime() : 0,
          judge: rhythmState.judge,
          pressure: frame.pressure,
          feedback: rhythmState.feedback,
          active: rhythmState.active
        });
      }
    }
    requestAnimationFrame(animateFrame);
  }
  window.ftChart=()=>createRhythmSong(72,4).notes.map(n=>({at:n.time*1000,duration:n.duration*1000}));
  bindControls();
  for (const canvas of document.querySelectorAll('#balloon-canvas,#rhythm-canvas'))canvas.tabIndex=0;
  bindSimulator();
  renderHome();
  renderLogs();
  if (platformMode) {
    void initializePlatformMode();
  } else {
    if(document.body.classList.contains('report-only')) switchView('logs')
    else switchView(new URLSearchParams(location.search).get('game')==='rhythm_training'?'rhythm':'balloon')
  }
  requestAnimationFrame(animateFrame);
  window.addEventListener("beforeunload", () => {
    audio.stop();
    if (typeof source?.close === "function") source.close();
  });
})();
