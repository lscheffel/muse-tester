from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bilateral_ultra.envelope import EnvelopeValidationError, parse_unit

GENESIS_PREV_HASH = "0" * 64


@dataclass(frozen=True, slots=True)
class ActRecord:
    """Chained ledger act stored in .bilateral/ledger/atos/."""

    act_id: str
    seq: int
    prev_hash: str
    act_hash: str
    timestamp: str
    kind: str
    ciclo: str
    emissor: str
    receptor: str
    unit_id: str
    defect: str | None = None
    refs: dict[str, Any] | None = None


def _canonical_json(data: dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_act_hash(payload_without_hash: dict[str, Any]) -> str:
    """Compute deterministic SHA-256 hash for an act payload."""
    return hashlib.sha256(_canonical_json(payload_without_hash).encode("utf-8")).hexdigest()


def load_chain(atos_dir: Path) -> list[ActRecord]:
    """Load and order all acts by walking prev_hash -> act_hash links from genesis."""
    if not atos_dir.exists():
        return []

    by_prev: dict[str, ActRecord] = {}
    for path in atos_dir.glob("*.json"):
        raw = json.loads(path.read_text(encoding="utf-8"))
        record = ActRecord(**raw)
        if record.prev_hash in by_prev:
            raise ValueError(f"Fork detected in ledger at prev_hash={record.prev_hash}")
        by_prev[record.prev_hash] = record

    if not by_prev:
        return []

    ordered: list[ActRecord] = []
    cursor = GENESIS_PREV_HASH
    while cursor in by_prev:
        current = by_prev.pop(cursor)
        ordered.append(current)
        cursor = current.act_hash

    if by_prev:
        raise ValueError("Disconnected acts found in ledger")

    return ordered


def regenerate_index(atos_dir: Path, index_path: Path) -> list[ActRecord]:
    """Regenerate ledger/indice.json in exact chain order."""
    chain = load_chain(atos_dir)
    index_payload = {
        "schema_version": 1,
        "count": len(chain),
        "tip_hash": chain[-1].act_hash if chain else GENESIS_PREV_HASH,
        "acts": [
            {
                "seq": act.seq,
                "act_id": act.act_id,
                "kind": act.kind,
                "ciclo": act.ciclo,
                "emissor": act.emissor,
                "receptor": act.receptor,
                "unit_id": act.unit_id,
                "prev_hash": act.prev_hash,
                "act_hash": act.act_hash,
                "timestamp": act.timestamp,
                "defect": act.defect,
            }
            for act in chain
        ],
    }
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(
        json.dumps(index_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return chain


def append_act(
    atos_dir: Path,
    index_path: Path,
    *,
    kind: str,
    ciclo: str,
    emissor: str,
    receptor: str,
    unit_id: str,
    defect: str | None = None,
    refs: dict[str, Any] | None = None,
    act_id: str | None = None,
) -> ActRecord:
    """Append a new act linked to the current chain tip and regenerate indice.json."""
    atos_dir.mkdir(parents=True, exist_ok=True)
    chain = load_chain(atos_dir)
    prev_hash = chain[-1].act_hash if chain else GENESIS_PREV_HASH
    seq = len(chain) + 1
    timestamp = datetime.now(UTC).isoformat()
    resolved_act_id = act_id or f"ato-{seq:04d}-{kind}"

    body: dict[str, Any] = {
        "act_id": resolved_act_id,
        "seq": seq,
        "prev_hash": prev_hash,
        "timestamp": timestamp,
        "kind": kind,
        "ciclo": ciclo,
        "emissor": emissor,
        "receptor": receptor,
        "unit_id": unit_id,
        "defect": defect,
        "refs": refs,
    }
    act_hash = compute_act_hash(body)
    record = ActRecord(act_hash=act_hash, **body)

    target_file = atos_dir / f"{resolved_act_id}.json"
    target_file.write_text(
        json.dumps(asdict(record), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    regenerate_index(atos_dir, index_path)
    return record


def process_once(bilateral_root: Path) -> list[ActRecord]:
    """Scan portas/*/porta-saida, validate units, route or return defects, and log acts."""
    portas_dir = bilateral_root / "portas"
    atos_dir = bilateral_root / "ledger" / "atos"
    index_path = bilateral_root / "ledger" / "indice.json"
    recorded: list[ActRecord] = []

    if not portas_dir.exists():
        return recorded

    for model_dir in sorted(p for p in portas_dir.iterdir() if p.is_dir()):
        emissor_name = model_dir.name
        outbox = model_dir / "porta-saida"
        inbox = model_dir / "porta-entrada"
        if not outbox.exists():
            continue

        for unit_file in sorted(
            f for f in outbox.iterdir() if f.is_file() and not f.name.startswith(".")
        ):
            raw_text = unit_file.read_text(encoding="utf-8")
            try:
                envelope, _ = parse_unit(raw_text)
            except EnvelopeValidationError as exc:
                defect_msg = str(exc)
                inbox.mkdir(parents=True, exist_ok=True)
                returned_file = inbox / f"DEFECT-{unit_file.name}"
                returned_file.write_text(
                    f"[DEFECT] {defect_msg}\n\n{raw_text}",
                    encoding="utf-8",
                )
                unit_file.unlink()
                act = append_act(
                    atos_dir,
                    index_path,
                    kind="defect",
                    ciclo="unknown",
                    emissor=emissor_name,
                    receptor=emissor_name,
                    unit_id=unit_file.stem,
                    defect=defect_msg,
                )
                recorded.append(act)
                continue

            receptor_inbox = portas_dir / envelope.receptor / "porta-entrada"
            receptor_inbox.mkdir(parents=True, exist_ok=True)
            (receptor_inbox / unit_file.name).write_text(raw_text, encoding="utf-8")
            unit_file.unlink()

            act = append_act(
                atos_dir,
                index_path,
                kind="transport",
                ciclo=envelope.ciclo,
                emissor=envelope.emissor,
                receptor=envelope.receptor,
                unit_id=envelope.id,
                refs={
                    "commit_sha": envelope.codigo_ref.commit_sha,
                    "diff_sha256": envelope.codigo_ref.diff_sha256,
                },
            )
            recorded.append(act)

    return recorded
