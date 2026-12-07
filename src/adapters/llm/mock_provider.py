"""Proveedor simulado: no hace llamadas de red ni gasta tokens.

Sirve para probar el flujo end-to-end (CLI → gateway → métricas) y, más adelante,
el parseo/validación del contrato. Es determinístico: misma consulta = misma respuesta.

Simula también:
- tokens (≈ 1 token cada 4 caracteres, como estimación aproximada),
- latencia (MOCK_LATENCY_S),
- fallas transitorias en las primeras N llamadas (MOCK_FAIL_FIRST_N) para ver los reintentos de API,
- salidas inválidas en las primeras N respuestas (MOCK_INVALID_OUTPUT_FIRST_N) para ver los
  reintentos por parseo. Rota entre varios tipos de error reales de LLMs (ver _INVALID_OUTPUTS).
"""
from __future__ import annotations

import json
import time

from src.domain.errors import TransientProviderError
from src.domain.models import LLMRequest, LLMResponse, TokenUsage

# Palabras clave → categoría. Es un clasificador de juguete, NO la solución:
# la clasificación real la hace el LLM.
_KEYWORDS: dict[str, tuple[str, ...]] = {
    "billing": ("factura", "cobr", "pago", "reintegr", "reembols", "suscripci", "tarjeta"),
    "technical": ("error", "caíd", "cayó", "no funciona", "integraci", "sincroniz", "dashboard", "500"),
    "account": ("usuario", "contraseña", "email", "permiso", "cuenta", "acceso", "administrador"),
}

# Códigos del catálogo de config/taxonomy.yaml.
_ACTIONS = {
    "billing": ["review_billing_history", "escalate_to_billing"],
    "technical": ["check_service_status", "collect_error_details"],
    "account": ["verify_account_ownership", "manage_users_and_permissions"],
    "other": ["request_more_information"],
}


# Errores típicos de un LLM al producir JSON, en el orden en que el mock los devuelve.
_INVALID_OUTPUTS = (
    'Claro, aquí está la clasificación: {"answer": "Revisaremos tu caso", "category": "billing"',  # JSON cortado
    '{"answer": "Revisaremos tu caso", "confidence": 1.7, "category": "billing", "actions": ["review_billing_history"]}',  # fuera de rango
    '{"answer": "Revisaremos tu caso", "confidence": 0.8, "category": "facturacion", "actions": ["llamar_al_cliente"]}',  # categoría/acción inválidas
)


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class MockProvider:
    name = "mock"

    def __init__(self, model: str = "mock-1", latency_s: float = 0.05, fail_first_n: int = 0,
                 invalid_output_first_n: int = 0):
        self.model = model
        self._latency_s = latency_s
        self._fail_remaining = fail_first_n
        self._invalid_remaining = invalid_output_first_n
        self._invalid_served = 0

    def complete(self, request: LLMRequest) -> LLMResponse:
        started = time.perf_counter()
        time.sleep(self._latency_s)

        if self._fail_remaining > 0:
            self._fail_remaining -= 1
            raise TransientProviderError("mock: 503 simulado", provider=self.name, status_code=503)

        if self._invalid_remaining > 0:
            self._invalid_remaining -= 1
            text = _INVALID_OUTPUTS[self._invalid_served % len(_INVALID_OUTPUTS)]
            self._invalid_served += 1
            return self._response(request, text, started)

        category = self._classify(request.user)
        text = json.dumps(
            {
                "answer": f"[mock] Recibimos tu consulta de tipo '{category}'. Un agente la revisará.",
                "confidence": 0.5,
                "category": category,
                "actions": _ACTIONS[category],
            },
            ensure_ascii=False,
        )
        return self._response(request, text, started)

    def _response(self, request: LLMRequest, text: str, started: float) -> LLMResponse:
        prompt_text = request.system + "".join(m["content"] for m in request.conversation())
        usage = TokenUsage(
            prompt_tokens=_estimate_tokens(prompt_text),
            completion_tokens=_estimate_tokens(text),
        )
        return LLMResponse(
            text=text,
            provider=self.name,
            model=self.model,
            usage=usage,
            latency_s=time.perf_counter() - started,
            stop_reason="end_turn",
        )

    @staticmethod
    def _classify(query: str) -> str:
        lowered = query.lower()
        for category, words in _KEYWORDS.items():
            if any(word in lowered for word in words):
                return category
        return "other"
