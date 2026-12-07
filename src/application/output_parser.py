"""Convierte el texto crudo del LLM en un TriageResponse validado.

Dos etapas, cada una con su error legible (ese mensaje se le devuelve al modelo al reintentar):
  1. Extraer un objeto JSON del texto (tolerante a ```json ... ``` y texto alrededor).
  2. Validarlo contra el contrato Pydantic + catálogo de acciones.

Principio: tolerante con la forma (fences, espacios, claves extra), estricto con el contenido
(tipos, rangos, categorías y acciones válidas).
"""
from __future__ import annotations

import json
import re
from collections.abc import Collection

from pydantic import ValidationError

from src.domain.contract import TriageResponse

_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


class OutputParseError(Exception):
    """La salida del LLM no cumple el contrato. El mensaje es apto para mostrárselo al modelo."""


def parse_triage_output(text: str, allowed_actions: Collection[str]) -> TriageResponse:
    data = _extract_json_object(text)
    try:
        return TriageResponse.model_validate(data, context={"allowed_actions": allowed_actions})
    except ValidationError as err:
        raise OutputParseError(_summarize_validation_error(err)) from err


def _extract_json_object(text: str) -> dict:
    candidate = (text or "").strip()
    if not candidate:
        raise OutputParseError("la respuesta está vacía")

    fenced = _FENCE_RE.match(candidate)
    if fenced:
        candidate = fenced.group(1)

    # Si hay texto antes/después ("Aquí está el JSON: {...}"), tomar del primer '{' al último '}'.
    if not candidate.startswith("{"):
        start, end = candidate.find("{"), candidate.rfind("}")
        if start == -1 or end <= start:
            raise OutputParseError("no se encontró un objeto JSON en la respuesta")
        candidate = candidate[start:end + 1]

    try:
        data = json.loads(candidate)
    except json.JSONDecodeError as err:
        raise OutputParseError(f"JSON inválido: {err.msg} (línea {err.lineno}, columna {err.colno})") from err

    if not isinstance(data, dict):
        raise OutputParseError(f"se esperaba un objeto JSON, se recibió {type(data).__name__}")
    return data


def _summarize_validation_error(err: ValidationError) -> str:
    parts = []
    for e in err.errors():
        field = ".".join(str(p) for p in e["loc"]) or "(raíz)"
        parts.append(f"{field}: {e['msg']}")
    return "; ".join(parts)
