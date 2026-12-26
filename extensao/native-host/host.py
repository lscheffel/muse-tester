#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import struct
import sys
from pathlib import Path
from typing import Any, BinaryIO

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from bilateral_ultra.daemon import (
    ALLOWED_PARTICIPANTS,
    _write_exclusive,
    process_once,
)
from bilateral_ultra.envelope import EnvelopeValidationError, parse_unit

SAFE_UNIT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
DEFAULT_ALLOWED_EXTENSIONS: frozenset[str] = frozenset(
    filter(None, os.environ.get("BILATERAL_ALLOWED_EXTENSION_IDS", "").split(","))
)


def read_native_message(stdin: BinaryIO) -> dict[str, Any] | None:
    """Read a 4-byte length-prefixed JSON message from stdin."""
    raw_len = stdin.read(4)
    if not raw_len or len(raw_len) < 4:
        return None
    msg_len = struct.unpack("<I", raw_len)[0]
    raw_msg = stdin.read(msg_len)
    if len(raw_msg) < msg_len:
        return None
    return json.loads(raw_msg.decode("utf-8"))


def write_native_message(stdout: BinaryIO, payload: dict[str, Any]) -> None:
    """Write a 4-byte length-prefixed JSON message to stdout."""
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    stdout.write(struct.pack("<I", len(encoded)))
    stdout.write(encoded)
    stdout.flush()


def handle_message(
    payload: dict[str, Any],
    *,
    bilateral_root: Path,
    allowed_extension_ids: frozenset[str] = DEFAULT_ALLOWED_EXTENSIONS,
) -> dict[str, Any]:
    """Validate extension origin (fail-closed) and unit envelope, write to gpt/porta-saida, and run daemon."""
    if not allowed_extension_ids:
        return {
            "ok": False,
            "code": "not_configured",
            "error": "Allowlist not configured (BILATERAL_ALLOWED_EXTENSION_IDS is empty); failing closed",
        }

    ext_id = payload.get("extension_id")
    if ext_id not in allowed_extension_ids:
        return {"ok": False, "code": "unauthorized", "error": f"Unauthorized extension_id: {ext_id!r}"}

    if payload.get("type") == "PING":
        return {"ok": True, "kind": "pong", "bilateral_root": str(bilateral_root)}

    unit_text = payload.get("unit_text")
    if not isinstance(unit_text, str) or not unit_text.strip():
        return {"ok": False, "error": "Missing or empty unit_text"}

    try:
        envelope, _ = parse_unit(unit_text)
    except EnvelopeValidationError as exc:
        return {"ok": False, "error": f"Envelope validation failed: {exc}"}

    if envelope.emissor != "gpt":
        return {
            "ok": False,
            "error": f"Origin mismatch: expected emissor 'gpt', got {envelope.emissor!r}",
        }

    if not SAFE_UNIT_ID_RE.match(envelope.id):
        return {"ok": False, "error": f"Unsafe unit id: {envelope.id!r}"}

    if envelope.receptor not in ALLOWED_PARTICIPANTS:
        return {
            "ok": False,
            "error": f"Invalid or disallowed receptor: {envelope.receptor!r}",
        }

    outbox = bilateral_root / "portas" / "gpt" / "porta-saida"
    outbox.mkdir(parents=True, exist_ok=True)
    target_file = outbox / f"{envelope.id}.txt"
    try:
        _write_exclusive(target_file, unit_text)
    except FileExistsError:
        return {
            "ok": True,
            "duplicate": True,
            "unit_id": envelope.id,
            "kind": "duplicate",
            "act_id": None,
            "defect": None,
        }

    acts = process_once(bilateral_root)
    matched = next((a for a in acts if a.unit_id == envelope.id), None)
    return {
        "ok": True,
        "duplicate": False,
        "unit_id": envelope.id,
        "kind": matched.kind if matched else "transport",
        "act_id": matched.act_id if matched else None,
        "defect": matched.defect if matched else None,
    }


def main() -> int:
    bilateral_root = REPO_ROOT / ".bilateral"
    msg = read_native_message(sys.stdin.buffer)
    if msg is None:
        return 0
    response = handle_message(msg, bilateral_root=bilateral_root)
    write_native_message(sys.stdout.buffer, response)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
