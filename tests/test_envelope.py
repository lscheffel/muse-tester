from __future__ import annotations

import json

import pytest

from bilateral_ultra.envelope import (
    CLOSING_SEAL,
    CodeRef,
    Envelope,
    EnvelopeValidationError,
    parse_unit,
)


def _valid_payload() -> dict[str, object]:
    return {
        "id": "unidade-real-001",
        "ciclo": "ciclo-real-001",
        "emissor": "gemini",
        "receptor": "gpt",
        "papel": "executor",
        "codigo_ref": {
            "schema_version": 1,
            "repo": "lscheffel/muse-tester",
            "commit_sha": "40f0427791cac972147a5705b22e8b37a705929e",
            "diff_sha256": "deadbeef" * 8,
            "paths": ["src/bilateral_ultra/envelope.py"],
        },
        "decisao": "Implemented envelope validator",
        "acao_esperada": "adjudicar sobre commit e hash",
        "evidencia": "4 passed",
        "risco": "low",
        "estado": "pronta",
    }


def test_valid_unit_passes() -> None:
    unit_text = f"{json.dumps(_valid_payload())}\n{CLOSING_SEAL}\nParecer final."
    envelope, body = parse_unit(unit_text)

    assert isinstance(envelope, Envelope)
    assert isinstance(envelope.codigo_ref, CodeRef)
    assert envelope.id == "unidade-real-001"
    assert envelope.estado == "pronta"
    assert envelope.codigo_ref.schema_version == 1
    assert envelope.codigo_ref.repo == "lscheffel/muse-tester"
    assert body == "Parecer final."


def test_missing_seal_fails() -> None:
    unit_text = json.dumps(_valid_payload())
    with pytest.raises(EnvelopeValidationError, match=CLOSING_SEAL):
        parse_unit(unit_text)


@pytest.mark.parametrize(
    "missing_field",
    [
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
        "estado",
    ],
)
def test_missing_field_fails_naming_field(missing_field: str) -> None:
    payload = _valid_payload()
    del payload[missing_field]
    unit_text = f"{json.dumps(payload)}\n{CLOSING_SEAL}\nBody"

    with pytest.raises(EnvelopeValidationError, match=missing_field):
        parse_unit(unit_text)


def test_textual_codigo_ref_fails() -> None:
    payload = _valid_payload()
    payload["codigo_ref"] = "lscheffel/muse-tester@e33df0d"
    unit_text = f"{json.dumps(payload)}\n{CLOSING_SEAL}\nBody"

    with pytest.raises(EnvelopeValidationError, match="codigo_ref"):
        parse_unit(unit_text)


def test_invalid_estado_fails() -> None:
    payload = _valid_payload()
    payload["estado"] = "rascunho"
    unit_text = f"{json.dumps(payload)}\n{CLOSING_SEAL}\nBody"

    with pytest.raises(EnvelopeValidationError, match="estado"):
        parse_unit(unit_text)


def test_invalid_json_fails() -> None:
    unit_text = f"{{not valid json\n{CLOSING_SEAL}\nBody"

    with pytest.raises(EnvelopeValidationError, match="Invalid JSON"):
        parse_unit(unit_text)


def test_invalid_commit_sha_format_fails() -> None:
    payload = _valid_payload()
    codigo_ref = dict(payload["codigo_ref"])  # type: ignore[arg-type]
    codigo_ref["commit_sha"] = "40f0427"
    payload["codigo_ref"] = codigo_ref
    unit_text = f"{json.dumps(payload)}\n{CLOSING_SEAL}\nBody"

    with pytest.raises(EnvelopeValidationError, match="commit_sha"):
        parse_unit(unit_text)


def test_invalid_diff_sha256_format_fails() -> None:
    payload = _valid_payload()
    codigo_ref = dict(payload["codigo_ref"])  # type: ignore[arg-type]
    codigo_ref["diff_sha256"] = "not-a-64-hex-digest"
    payload["codigo_ref"] = codigo_ref
    unit_text = f"{json.dumps(payload)}\n{CLOSING_SEAL}\nBody"

    with pytest.raises(EnvelopeValidationError, match="diff_sha256"):
        parse_unit(unit_text)
