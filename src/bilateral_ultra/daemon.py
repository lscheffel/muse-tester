from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bilateral_ultra.envelope import EnvelopeValidationError, parse_unit

GENESIS_PREV_HASH = "0" * 64
ALLOWED_PARTICIPANTS: frozenset[str] = frozenset({"gemini", "gpt", "dexter"})
SAFE_ACT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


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


def _write_exclusive(path: Path, content: str) -> None:
    """Atomically create a new file; clean up partial file if write fails."""
    with path.open("x", encoding="utf-8") as fh:
        try:
            fh.write(content)
        except Exception:
            path.unlink(missing_ok=True)
            raise


def compute_act_hash(payload_without_hash: dict[str, Any]) -> str:
    """Compute deterministic SHA-256 hash for an act payload."""
    return hashlib.sha256(_canonical_json(payload_without_hash).encode("utf-8")).hexdigest()


def load_chain(atos_dir: Path) -> list[ActRecord]:
    """Load, verify hashes/sequence/uniqueness, and order acts from genesis."""
    if not atos_dir.exists():
        return []

    by_prev: dict[str, ActRecord] = {}
    seen_ids: set[str] = set()
    for path in sorted(atos_dir.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        record = ActRecord(**raw)
        if record.act_id in seen_ids:
            raise ValueError(f"Duplicate act_id in ledger: {record.act_id}")
        seen_ids.add(record.act_id)

        payload_without_hash = asdict(record)
        payload_without_hash.pop("act_hash")
        expected_hash = compute_act_hash(payload_without_hash)
        if record.act_hash != expected_hash:
            raise ValueError(
                f"Tampered act detected for {record.act_id}: "
                f"expected {expected_hash}, got {record.act_hash}"
            )

        if record.prev_hash in by_prev:
            raise ValueError(f"Fork detected in ledger at prev_hash={record.prev_hash}")
        by_prev[record.prev_hash] = record

    if not by_prev:
        return []

    ordered: list[ActRecord] = []
    cursor = GENESIS_PREV_HASH
    expected_seq = 1
    while cursor in by_prev:
        current = by_prev.pop(cursor)
        if current.seq != expected_seq:
            raise ValueError(
                f"Invalid sequence for {current.act_id}: "
                f"expected {expected_seq}, got {current.seq}"
            )
        ordered.append(current)
        cursor = current.act_hash
        expected_seq += 1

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
    rendered = json.dumps(index_payload, indent=2, ensure_ascii=False) + "\n"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=index_path.parent,
            prefix=".indice.",
            suffix=".tmp",
            delete=False,
        ) as tmp_fh:
            tmp_path = Path(tmp_fh.name)
            tmp_fh.write(rendered)
        os.replace(tmp_path, index_path)
    except Exception:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise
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
    if not SAFE_ACT_ID_RE.match(resolved_act_id):
        raise ValueError(f"Unsafe act_id: {resolved_act_id!r}")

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
    try:
        _write_exclusive(
            target_file,
            json.dumps(asdict(record), indent=2, ensure_ascii=False) + "\n",
        )
    except FileExistsError as exc:
        raise FileExistsError(f"Refusing to overwrite existing act: {target_file}") from exc

    try:
        regenerate_index(atos_dir, index_path)
    except Exception:
        target_file.unlink(missing_ok=True)
        raise
    return record


def _write_unique_defect(inbox: Path, original_name: str, content: str) -> Path:
    inbox.mkdir(parents=True, exist_ok=True)
    while True:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        suffix = uuid.uuid4().hex[:8]
        candidate = inbox / f"DEFECT-{stamp}-{suffix}-{original_name}"
        try:
            _write_exclusive(candidate, content)
            return candidate
        except FileExistsError:
            continue


def _return_defect(
    *,
    inbox: Path,
    unit_file: Path,
    raw_text: str,
    defect_msg: str,
    atos_dir: Path,
    index_path: Path,
    emissor_name: str,
    ciclo: str,
    unit_id: str,
) -> ActRecord:
    returned_file = _write_unique_defect(
        inbox,
        unit_file.name,
        f"[DEFECT] {defect_msg}\n\n{raw_text}",
    )
    try:
        act = append_act(
            atos_dir,
            index_path,
            kind="defect",
            ciclo=ciclo,
            emissor=emissor_name,
            receptor=emissor_name,
            unit_id=unit_id,
            defect=defect_msg,
        )
    except Exception:
        returned_file.unlink(missing_ok=True)
        raise
    unit_file.unlink()
    return act


def process_once(
    bilateral_root: Path,
    allowed_participants: frozenset[str] = ALLOWED_PARTICIPANTS,
) -> list[ActRecord]:
    """Scan portas/*/porta-saida, validate units, route or return defects, and log acts."""
    portas_dir = bilateral_root / "portas"
    atos_dir = bilateral_root / "ledger" / "atos"
    index_path = bilateral_root / "ledger" / "indice.json"
    recorded: list[ActRecord] = []

    if not portas_dir.exists():
        return recorded

    for model_dir in sorted(p for p in portas_dir.iterdir() if p.is_dir()):
        emissor_name = model_dir.name
        if emissor_name not in allowed_participants:
            continue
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
                recorded.append(
                    _return_defect(
                        inbox=inbox,
                        unit_file=unit_file,
                        raw_text=raw_text,
                        defect_msg=str(exc),
                        atos_dir=atos_dir,
                        index_path=index_path,
                        emissor_name=emissor_name,
                        ciclo="unknown",
                        unit_id=unit_file.stem,
                    )
                )
                continue

            if envelope.emissor != emissor_name:
                recorded.append(
                    _return_defect(
                        inbox=inbox,
                        unit_file=unit_file,
                        raw_text=raw_text,
                        defect_msg=(
                            f"Emissor mismatch: declared '{envelope.emissor}' "
                            f"in porta-saida '{emissor_name}'"
                        ),
                        atos_dir=atos_dir,
                        index_path=index_path,
                        emissor_name=emissor_name,
                        ciclo=envelope.ciclo,
                        unit_id=envelope.id,
                    )
                )
                continue

            if envelope.receptor not in allowed_participants:
                recorded.append(
                    _return_defect(
                        inbox=inbox,
                        unit_file=unit_file,
                        raw_text=raw_text,
                        defect_msg=f"Invalid or disallowed receptor: '{envelope.receptor}'",
                        atos_dir=atos_dir,
                        index_path=index_path,
                        emissor_name=emissor_name,
                        ciclo=envelope.ciclo,
                        unit_id=envelope.id,
                    )
                )
                continue

            receptor_inbox = portas_dir / envelope.receptor / "porta-entrada"
            receptor_inbox.mkdir(parents=True, exist_ok=True)
            dest_file = receptor_inbox / unit_file.name
            try:
                _write_exclusive(dest_file, raw_text)
            except FileExistsError:
                recorded.append(
                    _return_defect(
                        inbox=inbox,
                        unit_file=unit_file,
                        raw_text=raw_text,
                        defect_msg=(
                            f"Destination collision: '{unit_file.name}' already exists "
                            f"in '{envelope.receptor}/porta-entrada'"
                        ),
                        atos_dir=atos_dir,
                        index_path=index_path,
                        emissor_name=emissor_name,
                        ciclo=envelope.ciclo,
                        unit_id=envelope.id,
                    )
                )
                continue
            try:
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
            except Exception:
                dest_file.unlink(missing_ok=True)
                raise
            unit_file.unlink()
            recorded.append(act)

    return recorded
