"""Modelos del dominio para hablar con un LLM, independientes del proveedor.

El dominio no importa SDKs (openai, anthropic) ni nada de adapters/:
así cambiar de proveedor no toca la lógica de negocio.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ChatTurn:
    role: Literal["assistant", "user"]
    content: str


@dataclass(frozen=True)
class LLMRequest:
    """Lo que la aplicación le pide a cualquier proveedor."""

    system: str
    user: str
    max_output_tokens: int = 600
    # None = no enviar el parámetro y usar el default del modelo.
    # Algunos modelos (p.ej. Claude Haiku 5.5, la familia GPT-5) rechazan temperature != default.
    temperature: float | None = None
    # Turnos posteriores al primer mensaje del usuario. Se usan en el reintento por salida
    # inválida: (assistant: respuesta inválida) → (user: error de validación + pedido de corrección).
    followups: tuple[ChatTurn, ...] = ()

    def conversation(self) -> list[dict[str, str]]:
        """Mensajes en el formato {role, content} que aceptan ambos proveedores (sin el system)."""
        return [{"role": "user", "content": self.user}] + [
            {"role": t.role, "content": t.content} for t in self.followups
        ]


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int
    completion_tokens: int

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass(frozen=True)
class LLMResponse:
    """Respuesta normalizada: mismo formato venga de OpenAI, Anthropic o el mock."""

    text: str
    provider: str
    model: str
    usage: TokenUsage
    latency_s: float  # latencia del intento exitoso (sin contar reintentos)
    stop_reason: str | None = None
