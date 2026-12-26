(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.BilateralExtractor = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const CLOSING_SEAL = "---SELO-FECHAMENTO---";
  const ASSISTANT_SELECTORS = [
    '[data-conversation-role="assistant"]',
    '[data-message-author-role="assistant"]',
    '[data-local-conversation-final-assistant="true"]'
  ];
  const REQUIRED_FIELDS = [
    "id",
    "ciclo",
    "emissor",
    "receptor",
    "papel",
    "codigo_ref",
    "decisao",
    "acao_esperada",
    "evidencia",
    "risco",
    "estado"
  ];

  function extractCandidateUnit(rawText) {
    if (typeof rawText !== "string") return null;
    const sealIndex = rawText.indexOf(CLOSING_SEAL);
    if (sealIndex === -1) return null;

    const beforeSeal = rawText.slice(0, sealIndex).trim();
    const cleanedBeforeSeal = beforeSeal
      .replace(/```(?:json)?\s*([\s\S]*?)\s*```/gi, "$1")
      .trim();
    const firstBrace = cleanedBeforeSeal.indexOf("{");
    if (firstBrace === -1) return null;

    const jsonSlice = cleanedBeforeSeal.slice(firstBrace);
    let parsed;
    try {
      parsed = JSON.parse(jsonSlice);
    } catch {
      return null;
    }

    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return null;
    }

    for (const field of REQUIRED_FIELDS) {
      if (!(field in parsed)) {
        return null;
      }
    }

    if (typeof parsed.id !== "string" || !parsed.id.trim()) {
      return null;
    }

    const afterSeal = rawText.slice(sealIndex);
    const unitText = `${jsonSlice}\n${afterSeal}`.trim();
    return {
      unitText,
      unitId: parsed.id,
      emissor: parsed.emissor,
      estado: parsed.estado
    };
  }

  function simpleHash(text) {
    let h1 = 0xdeadbeef ^ text.length;
    let h2 = 0x41c6ce57 ^ text.length;
    for (let i = 0; i < text.length; i++) {
      const ch = text.charCodeAt(i);
      h1 = Math.imul(h1 ^ ch, 2654435761);
      h2 = Math.imul(h2 ^ ch, 1597334677);
    }
    h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
    h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
    return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(16).padStart(14, "0");
  }

  function createStabilityTracker() {
    const lastSeen = new Map();
    const capturedHashes = new Set();

    return {
      checkStable(key, text) {
        const prev = lastSeen.get(key);
        lastSeen.set(key, text);
        if (prev !== text) {
          return { stable: false, reason: "streaming_or_changed" };
        }
        const candidate = extractCandidateUnit(text);
        if (!candidate) {
          return { stable: false, reason: "no_valid_candidate" };
        }
        const contentHash = simpleHash(candidate.unitText);
        if (capturedHashes.has(contentHash)) {
          return { stable: false, reason: "duplicate", contentHash };
        }
        return { stable: true, candidate, contentHash };
      },
      markCaptured(contentHash) {
        capturedHashes.add(contentHash);
      }
    };
  }

  function findAssistantBlocks(doc) {
    if (!doc || typeof doc.querySelectorAll !== "function") return [];
    for (const selector of ASSISTANT_SELECTORS) {
      const nodes = doc.querySelectorAll(selector);
      if (nodes && nodes.length > 0) {
        return Array.from(nodes);
      }
    }
    return [];
  }

  return {
    CLOSING_SEAL,
    ASSISTANT_SELECTORS,
    REQUIRED_FIELDS,
    findAssistantBlocks,
    extractCandidateUnit,
    simpleHash,
    createStabilityTracker
  };
});
