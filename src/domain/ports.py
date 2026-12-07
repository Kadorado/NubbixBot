"""Puertos (interfaces) de la arquitectura hexagonal.

Usamos typing.Protocol (tipado estructural): un adapter cumple el puerto si tiene
los métodos correctos, sin heredar de nada. Mantiene la arquitectura liviana.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from src.domain.models import LLMRequest, LLMResponse
from src.domain.prompts import PromptTemplate, RepairPrompt, Taxonomy


class LLMProvider(Protocol):
    """Cualquier proveedor de LLM (OpenAI, Anthropic, mock...)."""

    name: str
    model: str

    def complete(self, request: LLMRequest) -> LLMResponse:
        """Hace UN intento de llamada.

        Debe lanzar TransientProviderError o PermanentProviderError ante fallas.
        Los reintentos NO son responsabilidad del adapter (ver application/llm_gateway.py).
        """
        ...


class MetricsSink(Protocol):
    """Destino de las métricas (en este proyecto: un archivo JSONL append-only)."""

    def record(self, record: dict[str, Any]) -> None: ...


class PromptRepository(Protocol):
    """Origen de los prompts versionados (en este proyecto: prompts/*.yaml)."""

    def get(self, prompt_id: str) -> PromptTemplate: ...

    def list_ids(self) -> list[str]: ...

    def taxonomy(self) -> Taxonomy: ...

    def repair_prompt(self) -> RepairPrompt: ...


@dataclass(frozen=True)
class ModerationResult:
    flagged: bool
    categories: list[str] = field(default_factory=list)


class Moderator(Protocol):
    """Moderación de contenido (entrada y salida). Implementaciones: OpenAI, heurística local."""

    name: str

    def check(self, text: str) -> ModerationResult: ...
