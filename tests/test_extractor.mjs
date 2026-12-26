import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const {
  CLOSING_SEAL,
  findAssistantBlocks,
  extractAssistantText,
  hasSealOutsideUserBubble,
  extractCandidateUnit,
  detectMissingSealCandidate,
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

test("service_worker distinguishes rejeitada/defeito/capturada and serializes concurrent captures", async () => {
  const store = {};
  let nativeCalls = 0;
  let nextNativeResponse = { ok: false, error: "bad_envelope" };

  globalThis.chrome = {
    runtime: {
      id: "ext-test",
      onMessage: { addListener: () => {} },
      sendNativeMessage: async () => {
        nativeCalls += 1;
        return nextNativeResponse;
      }
    },
    storage: {
      local: {
        get: async (k) => ({ [k]: store[k] }),
        set: async (obj) => Object.assign(store, obj)
      }
    }
  };

  const { handleCaptureUnit, handlePingHost } = require("../extensao/service_worker.js");

  // 1. Rejection does NOT persist hash and returns 'rejeitada'
  const rej = await handleCaptureUnit({
    unitId: "u-1",
    unitText: makeUnitText(),
    contentHash: "hash-1"
  });
  assert.equal(rej.status, "rejeitada");
  assert.equal(store.captured_hashes_v1, undefined);

  // 2. Concurrent capture for same hash serializes and sends only 1 native call
  nextNativeResponse = { ok: true, kind: "transport", act_id: "ato-0002" };
  const [c1, c2] = await Promise.all([
    handleCaptureUnit({ unitId: "u-1", unitText: makeUnitText(), contentHash: "hash-1" }),
    handleCaptureUnit({ unitId: "u-1", unitText: makeUnitText(), contentHash: "hash-1" })
  ]);
  assert.equal(nativeCalls, 2); // 1 from rej + 1 from concurrent pair
  assert.deepEqual([c1.status, c2.status].sort(), ["capturada", "duplicada"]);

  // 3. Ping host reports not_configured when host returns code=not_configured
  nextNativeResponse = { ok: false, code: "not_configured", error: "empty" };
  const ping = await handlePingHost();
  assert.equal(ping.status, "nao_configurado");
});

test("extractCandidateUnit tolerates markdown json fence around envelope", () => {
  const unit = makeUnitText();
  const [jsonPart, ...rest] = unit.split(`\n${CLOSING_SEAL}`);
  const fenced = `\`\`\`json\n${jsonPart}\n\`\`\`\n${CLOSING_SEAL}${rest.join("")}`;
  const res = extractCandidateUnit(fenced);
  assert.ok(res);
  assert.equal(res.unitId, "u-dom-001");
});

test("findAssistantBlocks uses layered selector data-conversation-role and integrates with tracker", () => {
  const unit = makeUnitText();
  const fakeDoc = {
    querySelectorAll(sel) {
      if (sel === '[data-conversation-role="assistant"]') {
        return [{ getAttribute: () => "turn-1", innerText: unit }];
      }
      return [];
    }
  };

  const blocks = findAssistantBlocks(fakeDoc);
  assert.equal(blocks.length, 1);

  const tracker = createStabilityTracker();
  const first = tracker.checkStable("turn-1", blocks[0].innerText);
  assert.equal(first.stable, false);
  assert.equal(first.reason, "streaming_or_changed");

  const second = tracker.checkStable("turn-1", blocks[0].innerText);
  assert.equal(second.stable, true);
  assert.equal(second.candidate.unitId, "u-dom-001");
});

test("findAssistantBlocks returns empty when no selector matches", () => {
  const emptyDoc = { querySelectorAll: () => [] };
  assert.deepEqual(findAssistantBlocks(emptyDoc), []);
});

test("extractAssistantText climbs from 14-char label to turn ancestor and ignores user bubble", () => {
  const assistantUnit = makeUnitText({ id: "u-assistant-001" });
  const userUnit = makeUnitText({ id: "u-user-fake" });

  const turnEl = {
    innerText: `ChatGPT disse:\n${assistantUnit}`,
    closest: (sel) => (sel === "[data-turn-key]" ? turnEl : null)
  };
  const labelEl = {
    innerText: "ChatGPT disse:",
    closest: (sel) => (sel === "[data-turn-key]" ? turnEl : null)
  };
  const userEl = {
    innerText: userUnit,
    closest: (sel) => (sel === '[data-user-message-bubble="true"]' ? userEl : null)
  };

  assert.equal(extractAssistantText(userEl), "");
  const extracted = extractAssistantText(labelEl);
  const candidate = extractCandidateUnit(extracted);
  assert.ok(candidate);
  assert.equal(candidate.unitId, "u-assistant-001");
});

test("hasSealOutsideUserBubble ignores seal inside user bubble", () => {
  const userUnit = makeUnitText({ id: "u-user-fake" });
  const docOnlyUser = {
    body: { innerText: userUnit },
    querySelectorAll: (sel) =>
      sel === '[data-user-message-bubble="true"]' ? [{ innerText: userUnit }] : []
  };
  assert.equal(hasSealOutsideUserBubble(docOnlyUser), false);
});

test("detectMissingSealCandidate names defect without capturing and late seal captures", () => {
  const fullUnit = makeUnitText({ id: "u-late-001" });
  const withoutSeal = fullUnit.split(`\n${CLOSING_SEAL}`)[0];

  assert.equal(extractCandidateUnit(withoutSeal), null);
  const missing = detectMissingSealCandidate(withoutSeal);
  assert.deepEqual(missing, { unitId: "u-late-001" });

  const tracker = createStabilityTracker();
  assert.equal(tracker.checkStable("k1", withoutSeal).reason, "streaming_or_changed");
  assert.equal(tracker.checkStable("k1", withoutSeal).reason, "no_valid_candidate");

  // Late seal arrives
  assert.equal(tracker.checkStable("k1", fullUnit).reason, "streaming_or_changed");
  const stable = tracker.checkStable("k1", fullUnit);
  assert.equal(stable.stable, true);
  assert.equal(stable.candidate.unitId, "u-late-001");
  tracker.markCaptured(stable.contentHash);

  const dup = tracker.checkStable("k1", fullUnit);
  assert.equal(dup.stable, false);
  assert.equal(dup.reason, "duplicate");
  assert.equal(dup.unitId, "u-late-001");
});
