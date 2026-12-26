from __future__ import annotations

import json
from pathlib import Path
from typing import Self
from unittest.mock import patch

import pytest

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
    returned_files = list((tmp_path / "portas" / "gemini" / "porta-entrada").glob("DEFECT-*-bad.txt"))
    assert len(returned_files) == 1
    assert "[DEFECT]" in returned_files[0].read_text(encoding="utf-8")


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


@pytest.mark.parametrize("bad_receptor", ["../gpt", "claude", "/tmp/evil"])
def test_malicious_or_unknown_receptor_rejected(tmp_path: Path, bad_receptor: str) -> None:
    _setup_portas(tmp_path)
    outbox_file = tmp_path / "portas" / "gemini" / "porta-saida" / "u-bad-rec.txt"
    outbox_file.write_text(_make_valid_unit(receptor=bad_receptor), encoding="utf-8")

    acts = process_once(tmp_path)

    assert len(acts) == 1
    assert acts[0].kind == "defect"
    assert acts[0].defect is not None
    assert "receptor" in acts[0].defect
    assert not outbox_file.exists()
    returned = list((tmp_path / "portas" / "gemini" / "porta-entrada").glob("DEFECT-*-u-bad-rec.txt"))
    assert len(returned) == 1


def test_divergent_emissor_rejected(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    outbox_file = tmp_path / "portas" / "gemini" / "porta-saida" / "u-spoof.txt"
    outbox_file.write_text(_make_valid_unit(emissor="gpt", receptor="dexter"), encoding="utf-8")

    acts = process_once(tmp_path)

    assert len(acts) == 1
    assert acts[0].kind == "defect"
    assert acts[0].defect is not None
    assert "Emissor mismatch" in acts[0].defect
    assert not outbox_file.exists()
    assert not (tmp_path / "portas" / "dexter" / "porta-entrada" / "u-spoof.txt").exists()


def test_tampered_act_hash_rejected_by_load_chain(tmp_path: Path) -> None:
    atos_dir = tmp_path / "ledger" / "atos"
    index_path = tmp_path / "ledger" / "indice.json"
    append_act(
        atos_dir,
        index_path,
        kind="genesis",
        ciclo="ciclo-real-002",
        emissor="dexter",
        receptor="all",
        unit_id="g-1",
        act_id="ato-0001",
    )

    act_file = atos_dir / "ato-0001.json"
    tampered = json.loads(act_file.read_text(encoding="utf-8"))
    tampered["unit_id"] = "tampered-id"
    act_file.write_text(json.dumps(tampered), encoding="utf-8")

    with pytest.raises(ValueError, match="Tampered act detected"):
        load_chain(atos_dir)


def test_act_id_collision_does_not_overwrite(tmp_path: Path) -> None:
    atos_dir = tmp_path / "ledger" / "atos"
    index_path = tmp_path / "ledger" / "indice.json"
    append_act(
        atos_dir,
        index_path,
        kind="genesis",
        ciclo="ciclo-real-002",
        emissor="dexter",
        receptor="all",
        unit_id="g-1",
        act_id="ato-fixed",
    )

    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        append_act(
            atos_dir,
            index_path,
            kind="transport",
            ciclo="ciclo-real-002",
            emissor="gemini",
            receptor="gpt",
            unit_id="u-2",
            act_id="ato-fixed",
        )


def test_ledger_persistence_failure_preserves_unit(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    outbox_file = tmp_path / "portas" / "gemini" / "porta-saida" / "bad.txt"
    outbox_file.write_text('{"id": "bad"}', encoding="utf-8")

    with (
        patch("bilateral_ultra.daemon.append_act", side_effect=OSError("disk full")),
        pytest.raises(OSError, match="disk full"),
    ):
        process_once(tmp_path)

    assert outbox_file.exists()
    assert list((tmp_path / "portas" / "gemini" / "porta-entrada").glob("DEFECT-*")) == []


def test_destination_collision_returns_defect_without_overwriting(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    existing_dest = tmp_path / "portas" / "gpt" / "porta-entrada" / "u-001.txt"
    existing_dest.write_text("existing-unit-content", encoding="utf-8")

    outbox_file = tmp_path / "portas" / "gemini" / "porta-saida" / "u-001.txt"
    outbox_file.write_text(_make_valid_unit(), encoding="utf-8")

    acts = process_once(tmp_path)

    assert len(acts) == 1
    assert acts[0].kind == "defect"
    assert acts[0].defect is not None
    assert "Destination collision" in acts[0].defect
    assert existing_dest.read_text(encoding="utf-8") == "existing-unit-content"
    assert not outbox_file.exists()
    returned = list((tmp_path / "portas" / "gemini" / "porta-entrada").glob("DEFECT-*-u-001.txt"))
    assert len(returned) == 1


def test_transport_ledger_failure_rolls_back_orphan_and_retry_is_idempotent(
    tmp_path: Path,
) -> None:
    _setup_portas(tmp_path)
    outbox_file = tmp_path / "portas" / "gemini" / "porta-saida" / "u-001.txt"
    outbox_file.write_text(_make_valid_unit(), encoding="utf-8")

    with (
        patch("bilateral_ultra.daemon.append_act", side_effect=OSError("disk full")),
        pytest.raises(OSError, match="disk full"),
    ):
        process_once(tmp_path)

    dest_file = tmp_path / "portas" / "gpt" / "porta-entrada" / "u-001.txt"
    assert outbox_file.exists()
    assert not dest_file.exists()

    acts = process_once(tmp_path)
    assert len(acts) == 1
    assert acts[0].kind == "transport"
    assert not outbox_file.exists()
    assert dest_file.exists()

    acts_again = process_once(tmp_path)
    assert acts_again == []
    assert len(load_chain(tmp_path / "ledger" / "atos")) == 1


def test_unsafe_act_id_rejected(tmp_path: Path) -> None:
    atos_dir = tmp_path / "ledger" / "atos"
    index_path = tmp_path / "ledger" / "indice.json"

    with pytest.raises(ValueError, match="Unsafe act_id"):
        append_act(
            atos_dir,
            index_path,
            kind="genesis",
            ciclo="ciclo-real-002",
            emissor="dexter",
            receptor="all",
            unit_id="g-1",
            act_id="../escape",
        )


def test_disallowed_emissor_dir_ignored(tmp_path: Path) -> None:
    _setup_portas(tmp_path)
    rogue_outbox = tmp_path / "portas" / "rogue" / "porta-saida"
    rogue_outbox.mkdir(parents=True, exist_ok=True)
    (rogue_outbox / "u-rogue.txt").write_text(
        _make_valid_unit(emissor="rogue", receptor="gpt"),
        encoding="utf-8",
    )

    acts = process_once(tmp_path)

    assert acts == []
    assert not (tmp_path / "portas" / "gpt" / "porta-entrada" / "u-rogue.txt").exists()


def test_index_regeneration_failure_rolls_back_act_and_dest_and_retry_converges(
    tmp_path: Path,
) -> None:
    _setup_portas(tmp_path)
    outbox_file = tmp_path / "portas" / "gemini" / "porta-saida" / "u-001.txt"
    outbox_file.write_text(_make_valid_unit(), encoding="utf-8")

    with (
        patch("bilateral_ultra.daemon.regenerate_index", side_effect=OSError("index write error")),
        pytest.raises(OSError, match="index write error"),
    ):
        process_once(tmp_path)

    atos_dir = tmp_path / "ledger" / "atos"
    dest_file = tmp_path / "portas" / "gpt" / "porta-entrada" / "u-001.txt"
    assert outbox_file.exists()
    assert not dest_file.exists()
    assert list(atos_dir.glob("*.json")) == []
    assert not (tmp_path / "ledger" / "indice.json").exists()

    acts = process_once(tmp_path)
    assert len(acts) == 1
    assert acts[0].kind == "transport"
    assert not outbox_file.exists()
    assert dest_file.exists()
    assert len(load_chain(atos_dir)) == 1
    index_data = json.loads((tmp_path / "ledger" / "indice.json").read_text(encoding="utf-8"))
    assert index_data["count"] == 1


def test_real_write_failure_in_regenerate_index_preserves_previous_index(
    tmp_path: Path,
) -> None:
    _setup_portas(tmp_path)
    atos_dir = tmp_path / "ledger" / "atos"
    index_path = tmp_path / "ledger" / "indice.json"

    append_act(
        atos_dir,
        index_path,
        kind="genesis",
        ciclo="ciclo-real-002",
        emissor="dexter",
        receptor="all",
        unit_id="g-1",
        act_id="ato-0001-genesis",
    )
    previous_index = index_path.read_text(encoding="utf-8")

    outbox_file = tmp_path / "portas" / "gemini" / "porta-saida" / "u-001.txt"
    outbox_file.write_text(_make_valid_unit(), encoding="utf-8")

    with (
        patch("bilateral_ultra.daemon.os.replace", side_effect=OSError("replace failed")),
        pytest.raises(OSError, match="replace failed"),
    ):
        process_once(tmp_path)

    assert index_path.read_text(encoding="utf-8") == previous_index
    assert list(index_path.parent.glob(".indice.*.tmp")) == []
    assert outbox_file.exists()
    assert not (tmp_path / "portas" / "gpt" / "porta-entrada" / "u-001.txt").exists()
    assert len(list(atos_dir.glob("*.json"))) == 1

    acts = process_once(tmp_path)
    assert len(acts) == 1
    assert len(load_chain(atos_dir)) == 2
    assert json.loads(index_path.read_text(encoding="utf-8"))["count"] == 2


def test_real_write_failure_in_write_exclusive_cleans_partial(tmp_path: Path) -> None:
    from bilateral_ultra.daemon import _write_exclusive

    target = tmp_path / "partial.txt"
    real_open = Path.open

    class _FailingWriter:
        def __init__(self, inner: object) -> None:
            self._inner = inner

        def write(self, data: str) -> int:
            raise OSError("disk write error")

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            self._inner.__exit__(*args)  # type: ignore[attr-defined]

    def _failing_open(self: Path, *args: object, **kwargs: object) -> object:
        fh = real_open(self, *args, **kwargs)  # type: ignore[arg-type]
        return _FailingWriter(fh)

    with (
        patch.object(Path, "open", _failing_open),
        pytest.raises(OSError, match="disk write error"),
    ):
        _write_exclusive(target, "hello")

    assert not target.exists()
