import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const {
  CLOSING_SEAL,
  extractCandidateUnit,
  createStabilityTracker
} = require("../extensao/extractor.js");

function makeUnitText(overrides = {}) {
  const payload = {
    id: "u-dom-001",
    ciclo: "ciclo-real-003",
    emissor: "gpt",
    receptor: "gemini",
    papel: "adjudicador",
    codigo_ref: {
      schema_version: 1,
      repo: "lscheffel/muse-tester",
      commit_sha: "57f4cb59e02175661c5dbcac04a46f7cbe6958af",
      diff_sha256: "d301a16d32d34c19814893dd7c115e73591b3a8f49a45c3776d4588dbec4a25c",
      paths: ["extensao/manifest.json"]
    },
    decisao: "ok",
    acao_esperada: "prosseguir",
    evidencia: "node --test",
    risco: "baixo",
    estado: "pronta",
    ...overrides
  };
  return `${JSON.stringify(payload)}\n${CLOSING_SEAL}\nParecer.`;
}

test("extractCandidateUnit accepts valid 11-field unit with seal", () => {
  const res = extractCandidateUnit(makeUnitText());
  assert.ok(res);
  assert.equal(res.unitId, "u-dom-001");
});

test("extractCandidateUnit rejects missing seal and nested envelope", () => {
  assert.equal(extractCandidateUnit('{"id":"x"}'), null);
  assert.equal(
    extractCandidateUnit(`{"envelope":{"id":"x"}}\n${CLOSING_SEAL}\nBody`),
    null
  );
});

test("createStabilityTracker requires two identical readings and deduplicates", () => {
  const tracker = createStabilityTracker();
  const text = makeUnitText();

  const r1 = tracker.checkStable("msg-1", text);
  assert.equal(r1.stable, false);
  assert.equal(r1.reason, "streaming_or_changed");

  const r2 = tracker.checkStable("msg-1", text);
  assert.equal(r2.stable, true);
  tracker.markCaptured(r2.contentHash);

  const r3 = tracker.checkStable("msg-1", text);
  assert.equal(r3.stable, false);
  assert.equal(r3.reason, "duplicate");
});
