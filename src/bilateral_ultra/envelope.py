from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

CLOSING_SEAL = "---SELO-FECHAMENTO---"
HEX_40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX_64_RE = re.compile(r"^[0-9a-f]{64}$")

REQUIRED_ENVELOPE_FIELDS: tuple[str, ...] = (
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
)

REQUIRED_CODE_REF_FIELDS: tuple[str, ...] = (
    "schema_version",
    "repo",
    "commit_sha",
    "diff_sha256",
    "paths",
)


class EnvelopeValidationError(ValueError):
    """Raised when a Bilateral Ultra unit fails structural or semantic validation."""


@dataclass(frozen=True, slots=True)
class CodeRef:
    """Verifiable code reference attached to a Bilateral Ultra envelope."""

    schema_version: int
    repo: str
    commit_sha: str
    diff_sha256: str
    paths: list[str]


@dataclass(frozen=True, slots=True)
class Envelope:
    """Bilateral Ultra handoff envelope."""

    id: str
    ciclo: str
    emissor: str
    receptor: str
    papel: str
    codigo_ref: CodeRef
    decisao: str
    acao_esperada: str
    evidencia: str
    risco: str
    estado: str


def _parse_code_ref(raw: Any) -> CodeRef:
    if not isinstance(raw, dict):
        raise EnvelopeValidationError(
            f"Incomplete or invalid codigo_ref: expected object, got {type(raw).__name__}"
        )

    for field_name in REQUIRED_CODE_REF_FIELDS:
        if field_name not in raw:
            raise EnvelopeValidationError(
                f"Incomplete codigo_ref: missing field '{field_name}'"
            )

    schema_version = raw["schema_version"]
    if not isinstance(schema_version, int) or isinstance(schema_version, bool):
        raise EnvelopeValidationError(
            "Incomplete or invalid codigo_ref: 'schema_version' must be an integer"
        )

    for str_field in ("repo", "commit_sha", "diff_sha256"):
        val = raw[str_field]
        if not isinstance(val, str) or not val.strip():
            raise EnvelopeValidationError(
                f"Incomplete or invalid codigo_ref: '{str_field}' must be a non-empty string"
            )

    if not HEX_40_RE.match(raw["commit_sha"]):
        raise EnvelopeValidationError(
            "Invalid codigo_ref: 'commit_sha' must be a 40-character lowercase hex SHA-1"
        )

    if not HEX_64_RE.match(raw["diff_sha256"]):
        raise EnvelopeValidationError(
            "Invalid codigo_ref: 'diff_sha256' must be a 64-character lowercase hex SHA-256"
        )

    paths = raw["paths"]
    if not isinstance(paths, list) or not all(
        isinstance(p, str) and p.strip() for p in paths
    ):
        raise EnvelopeValidationError(
            "Incomplete or invalid codigo_ref: 'paths' must be a list of non-empty strings"
        )

    return CodeRef(
        schema_version=schema_version,
        repo=raw["repo"],
        commit_sha=raw["commit_sha"],
        diff_sha256=raw["diff_sha256"],
        paths=list(paths),
    )


def parse_unit(texto: str) -> tuple[Envelope, str]:
    """Split a Bilateral Ultra unit by ---SELO-FECHAMENTO--- and validate its envelope."""
    if CLOSING_SEAL not in texto:
        raise EnvelopeValidationError(
            f"Missing closing seal: '{CLOSING_SEAL}' not found"
        )

    raw_json, body = texto.split(CLOSING_SEAL, maxsplit=1)

    try:
        payload = json.loads(raw_json.strip())
    except json.JSONDecodeError as exc:
        raise EnvelopeValidationError(f"Invalid JSON in envelope: {exc}") from exc

    if not isinstance(payload, dict):
        raise EnvelopeValidationError(
            f"Invalid JSON in envelope: expected object, got {type(payload).__name__}"
        )

    for field_name in REQUIRED_ENVELOPE_FIELDS:
        if field_name not in payload:
            raise EnvelopeValidationError(f"Missing required field: '{field_name}'")

    estado = payload["estado"]
    if estado != "pronta":
        raise EnvelopeValidationError(
            f"Invalid estado: expected 'pronta', got {estado!r}"
        )

    code_ref = _parse_code_ref(payload["codigo_ref"])

    envelope = Envelope(
        id=str(payload["id"]),
        ciclo=str(payload["ciclo"]),
        emissor=str(payload["emissor"]),
        receptor=str(payload["receptor"]),
        papel=str(payload["papel"]),
        codigo_ref=code_ref,
        decisao=str(payload["decisao"]),
        acao_esperada=str(payload["acao_esperada"]),
        evidencia=str(payload["evidencia"]),
        risco=str(payload["risco"]),
        estado=str(estado),
    )

    return envelope, body.strip()
