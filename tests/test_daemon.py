from __future__ import annotations

import json
from pathlib import Path

from bilateral_ultra.daemon import (
    GENESIS_PREV_HASH,
    append_act,
    load_chain,
    process_once,
    regenerate_index,
)
from bilateral_ultra.envelope import CLOSING_SEAL


def _make_valid_unit(
    *,
    unit_id: str = "u-001",
    emissor: str = "gemini",
    receptor: str = "gpt",
) -> str:
    payload = {
        "id": unit_id,
        "ciclo": "ciclo-real-002",
        "emissor": emissor,
        "receptor": receptor,
        "papel": "executor",
        "codigo_ref": {
            "schema_version": 1,
            "repo": "lscheffel/muse-tester",
            "commit_sha": "d121d990c390d4975178df24e6d6e000ea53a2a3",
            "diff_sha256": "d4bd30d950ca8ed952a70a1911fc40cf1659f73144a23e8a6ee8372f32e4d739",
            "paths": ["src/bilateral_ultra/daemon.py"],
        },
        "decisao": "Transport test",
        "acao_esperada": "adjudicar",
        "evidencia": "pytest",
        "risco": "baixo",
        "estado": "pronta",
    }
    return f"{json.dumps(payload)}\n{CLOSING_SEAL}\nParecer ok."


def _setup_portas(root: Path) -> None:
    for model in ("gemini", "gpt"):
        (root / "portas" / model / "porta-entrada").mkdir(parents=True, exist_ok=True)
        (root / "portas" / model / "porta-saida").mkdir(parents=True, exist_ok=True)


def test_valid_transport(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    outbox_file = tmp_path / "portas" / "gemini" / "porta-saida" / "u-001.txt"
    outbox_file.write_text(_make_valid_unit(), encoding="utf-8")

    acts = process_once(tmp_path)

    assert len(acts) == 1
    assert acts[0].kind == "transport"
    assert acts[0].emissor == "gemini"
    assert acts[0].receptor == "gpt"
    assert not outbox_file.exists()
    assert (tmp_path / "portas" / "gpt" / "porta-entrada" / "u-001.txt").exists()


def test_defect_without_seal_returned_to_sender(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    outbox_file = tmp_path / "portas" / "gemini" / "porta-saida" / "bad.txt"
    outbox_file.write_text('{"id": "bad"}', encoding="utf-8")

    acts = process_once(tmp_path)

    assert len(acts) == 1
    assert acts[0].kind == "defect"
    assert acts[0].defect is not None
    assert CLOSING_SEAL in acts[0].defect
    assert not outbox_file.exists()
    assert not (tmp_path / "portas" / "gpt" / "porta-entrada" / "bad.txt").exists()
    returned = tmp_path / "portas" / "gemini" / "porta-entrada" / "DEFECT-bad.txt"
    assert returned.exists()
    assert "[DEFECT]" in returned.read_text(encoding="utf-8")


def test_chain_three_acts_and_index_order(tmp_path: Path) -> None:
    atos_dir = tmp_path / "ledger" / "atos"
    index_path = tmp_path / "ledger" / "indice.json"

    a1 = append_act(
        atos_dir,
        index_path,
        kind="genesis",
        ciclo="ciclo-real-001",
        emissor="dexter",
        receptor="all",
        unit_id="genesis",
        act_id="zzz-first",
    )
    a2 = append_act(
        atos_dir,
        index_path,
        kind="transport",
        ciclo="ciclo-real-002",
        emissor="gemini",
        receptor="gpt",
        unit_id="u-001",
        act_id="aaa-second",
    )
    a3 = append_act(
        atos_dir,
        index_path,
        kind="transport",
        ciclo="ciclo-real-002",
        emissor="gpt",
        receptor="gemini",
        unit_id="u-002",
        act_id="mmm-third",
    )

    assert a1.prev_hash == GENESIS_PREV_HASH
    assert a2.prev_hash == a1.act_hash
    assert a3.prev_hash == a2.act_hash

    chain = load_chain(atos_dir)
    assert [a.act_id for a in chain] == ["zzz-first", "aaa-second", "mmm-third"]

    regenerate_index(atos_dir, index_path)
    index_data = json.loads(index_path.read_text(encoding="utf-8"))
    assert index_data["count"] == 3
    assert index_data["tip_hash"] == a3.act_hash
    assert [a["act_id"] for a in index_data["acts"]] == [
        "zzz-first",
        "aaa-second",
        "mmm-third",
    ]
