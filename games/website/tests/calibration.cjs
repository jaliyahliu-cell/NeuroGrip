const assert = require("node:assert/strict");
const { calculateThresholds, simulateProfile, summarizePhase } = require("../games/shared/calibration-core.js");

const phases = simulateProfile("Test-User");
const result = calculateThresholds(phases);
assert.equal(result.valid, true, result.error);
const t = result.thresholds;
assert.ok(t.rest < t.start);
assert.ok(t.start > t.release);
assert.ok(t.light < t.targetCenter);
assert.ok(t.targetCenter < t.strong);
assert.ok(t.workingLow <= t.targetCenter && t.targetCenter <= t.workingHigh);
assert.ok(t.comfortableMax <= 100);
assert.ok(t.quality > 60);
assert.ok(summarizePhase(phases.rest).sd < 3);

const invalid = calculateThresholds({
  rest: Array(20).fill(20),
  light: Array(20).fill(18),
  normal: Array(20).fill(50),
  strong: Array(20).fill(80),
  release: Array(20).fill(19),
});
assert.equal(invalid.valid, false);
assert.match(invalid.error, /逐级增加/);

console.log(`PASS | calibration thresholds: rest ${t.rest}, start ${t.start}, center ${t.targetCenter}, release ${t.release}, quality ${t.quality}`);
