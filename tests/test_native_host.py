from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
NATIVE_HOST_DIR = REPO_ROOT / "extensao" / "native-host"
if str(NATIVE_HOST_DIR) not in sys.path:
    sys.path.insert(0, str(NATIVE_HOST_DIR))

from host import handle_message

from bilateral_ultra.daemon import load_chain
from bilateral_ultra.envelope import CLOSING_SEAL


def _setup_portas(root: Path) -> None:
    for model in ("gemini", "gpt", "dexter"):
        (root / "portas" / model / "porta-entrada").mkdir(parents=True, exist_ok=True)
        (root / "portas" / model / "porta-saida").mkdir(parents=True, exist_ok=True)


def _make_unit(
    *,
    unit_id: str = "u-gpt-001",
    emissor: str = "gpt",
    receptor: str = "gemini",
    commit_sha: str = "57f4cb59e02175661c5dbcac04a46f7cbe6958af",
    diff_sha256: str = "d301a16d32d34c19814893dd7c115e73591b3a8f49a45c3776d4588dbec4a25c",
) -> str:
    payload = {
        "id": unit_id,
        "ciclo": "ciclo-real-003",
        "emissor": emissor,
        "receptor": receptor,
        "papel": "adjudicador",
        "codigo_ref": {
            "schema_version": 1,
            "repo": "lscheffel/muse-tester",
            "commit_sha": commit_sha,
            "diff_sha256": diff_sha256,
            "paths": ["extensao/manifest.json"],
        },
        "decisao": "Adjudicated",
        "acao_esperada": "prosseguir",
        "evidencia": "pytest",
        "risco": "baixo",
        "estado": "pronta",
    }
    return f"{json.dumps(payload)}\n{CLOSING_SEAL}\nParecer ok."


def test_valid_gpt_unit_delivered_and_processed(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    res = handle_message(
        {"extension_id": "ext-123", "unit_text": _make_unit()},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )

    assert res["ok"] is True
    assert res["kind"] == "transport"
    assert (tmp_path / "portas" / "gemini" / "porta-entrada" / "u-gpt-001.txt").exists()
    assert len(load_chain(tmp_path / "ledger" / "atos")) == 1


def test_unauthorized_extension_id_rejected(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    res = handle_message(
        {"extension_id": "evil-ext", "unit_text": _make_unit()},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )
    assert res["ok"] is False
    assert "Unauthorized" in res["error"]


def test_empty_allowlist_fails_closed(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    res = handle_message(
        {"extension_id": "ext-123", "unit_text": _make_unit()},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset(),
    )
    assert res["ok"] is False
    assert res["code"] == "not_configured"


def test_ping_health_check_ok_and_fail_closed(tmp_path: Path) -> None:
    res_fail = handle_message(
        {"type": "PING", "extension_id": "ext-123"},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset(),
    )
    assert res_fail["ok"] is False
    assert res_fail["code"] == "not_configured"

    res_ok = handle_message(
        {"type": "PING", "extension_id": "ext-123"},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )
    assert res_ok["ok"] is True
    assert res_ok["kind"] == "pong"


def test_emissor_not_gpt_rejected(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    res = handle_message(
        {"extension_id": "ext-123", "unit_text": _make_unit(emissor="gemini")},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )
    assert res["ok"] is False
    assert "Origin mismatch" in res["error"]


def test_missing_seal_rejected(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    res = handle_message(
        {"extension_id": "ext-123", "unit_text": '{"id": "u-1"}'},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )
    assert res["ok"] is False
    assert "Envelope validation failed" in res["error"]


def test_nested_envelope_rejected(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    nested = f'{{"envelope": {{"id": "u-1"}}}}\n{CLOSING_SEAL}\nBody'
    res = handle_message(
        {"extension_id": "ext-123", "unit_text": nested},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )
    assert res["ok"] is False
    assert "Missing required field" in res["error"]


def test_id_traversal_rejected(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    res = handle_message(
        {"extension_id": "ext-123", "unit_text": _make_unit(unit_id="../escape")},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )
    assert res["ok"] is False
    assert "Unsafe unit id" in res["error"]


def test_receptor_traversal_rejected(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    res = handle_message(
        {"extension_id": "ext-123", "unit_text": _make_unit(receptor="../gemini")},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )
    assert res["ok"] is False
    assert "disallowed receptor" in res["error"]


def test_abbreviated_hash_rejected(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    res = handle_message(
        {"extension_id": "ext-123", "unit_text": _make_unit(commit_sha="57f4cb59")},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )
    assert res["ok"] is False
    assert "commit_sha" in res["error"]


def test_destination_collision_handled_as_defect(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    (tmp_path / "portas" / "gemini" / "porta-entrada" / "u-gpt-001.txt").write_text(
        "existing", encoding="utf-8"
    )
    res = handle_message(
        {"extension_id": "ext-123", "unit_text": _make_unit()},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )
    assert res["ok"] is True
    assert res["kind"] == "defect"
    assert "Destination collision" in res["defect"]


def test_duplicate_recapture_idempotent(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    unit = _make_unit()
    res1 = handle_message(
        {"extension_id": "ext-123", "unit_text": unit},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )
    assert res1["ok"] is True
    assert res1["duplicate"] is False

    # Re-create in porta-saida to simulate host-level duplicate if storage were cleared
    (tmp_path / "portas" / "gpt" / "porta-saida" / "u-gpt-001.txt").write_text(
        unit, encoding="utf-8"
    )
    res2 = handle_message(
        {"extension_id": "ext-123", "unit_text": unit},
        bilateral_root=tmp_path,
        allowed_extension_ids=frozenset({"ext-123"}),
    )
    assert res2["ok"] is True
    assert res2["duplicate"] is True
    assert len(load_chain(tmp_path / "ledger" / "atos")) == 1
