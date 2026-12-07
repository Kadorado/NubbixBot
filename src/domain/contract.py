"""Contrato de salida del servicio: {answer, confidence, category, actions}.

Es la interfaz pública: quien consuma el servicio depende de esta forma, así que NO cambia
entre versiones de prompt ni de proveedor. Se define con Pydantic, que da a la vez:
  - validación en runtime de lo que devuelve el LLM,
  - el JSON Schema publicable (python -m src.main --schema),
  - tipos claros para el resto del código.
"""
from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

Category = Literal["billing", "technical", "account", "other"]
CATEGORIES: tuple[str, ...] = get_args(Category)

MAX_ACTIONS = 4
MAX_ANSWER_CHARS = 1000


class TriageResponse(BaseModel):
    model_config = ConfigDict(
        # Claves extra que agregue el modelo (p.ej. "reasoning") se descartan: no rompen el
        # contrato y no justifican un reintento. Lo que sale del servicio son SOLO estas 4 claves.
        extra="ignore",
        str_strip_whitespace=True,
        json_schema_extra={
            "example": {
                "answer": "Vamos a revisar tu historial de cobros para identificar el cargo duplicado.",
                "confidence": 0.93,
                "category": "billing",
                "actions": ["review_billing_history", "request_refund_review"],
            }
        },
    )

    answer: str = Field(
        min_length=1, max_length=MAX_ANSWER_CHARS,
        description="Respuesta propuesta para el cliente, en español.",
    )
    confidence: float = Field(
        ge=0.0, le=1.0,
        description="Confianza del modelo en la clasificación (0 a 1).",
    )
    category: Category = Field(description="Categoría del ticket.")
    actions: list[str] = Field(
        min_length=1, max_length=MAX_ACTIONS,
        description="Acciones sugeridas para el agente humano (códigos del catálogo).",
    )

    @field_validator("actions")
    @classmethod
    def _actions_in_catalog(cls, actions: list[str], info: ValidationInfo) -> list[str]:
        """Valida contra el catálogo de config/taxonomy.yaml, que llega por `context`
        (el catálogo es dato de configuración, no se hardcodea en el contrato)."""
        actions = list(dict.fromkeys(a.strip() for a in actions))  # sin duplicados, mismo orden
        allowed = (info.context or {}).get("allowed_actions")
        if allowed is not None:
            unknown = [a for a in actions if a not in allowed]
            if unknown:
                raise ValueError(f"acciones fuera del catálogo: {unknown}")
        return actions


# Respuesta segura cuando no se puede obtener una salida válida (JSON inválido tras todos los
# reintentos o proveedor caído). Cumple el contrato, así el consumidor nunca recibe basura:
# confianza 0 + escalado a humano = "esto lo tiene que mirar una persona".
FALLBACK_RESPONSE = TriageResponse(
    answer="Recibimos tu consulta. Un agente de soporte la revisará y te responderá a la brevedad.",
    confidence=0.0,
    category="other",
    actions=["escalate_to_human"],
)

# Respuesta cuando el guardrail de entrada bloquea la consulta (injection, jailbreak, moderación,
# vacía o demasiado larga). No revela qué regla se activó: eso le daría pistas al atacante.
BLOCKED_INPUT_RESPONSE = TriageResponse(
    answer=("Solo puedo ayudarte con consultas de soporte de Nubbix. Si tienes un problema con tu "
            "cuenta, la facturación o el sistema, cuéntanos y te ayudamos."),
    confidence=0.0,
    category="other",
    actions=["flag_security_review", "escalate_to_human"],
)
