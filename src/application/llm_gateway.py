"""LLMGateway: el único punto por donde la aplicación llama a un LLM.

Envuelve a cualquier LLMProvider y agrega lo que pide el objetivo 1:
- Errores: reintenta los transitorios con backoff y falla rápido ante los permanentes.
- Latencia: mide la duración total (con reintentos) y la del intento exitoso.
- Costo: calcula el costo en USD con la tabla de precios.
- Observabilidad: escribe una línea "llm_call" en el MetricsSink por cada llamada (exitosa o no).
  Un request del usuario puede generar varias llamadas (reintentos por salida inválida): todas
  comparten request_id, y TriageService escribe además una línea resumen "triage_request".
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from src.application.retry import RetryPolicy
from src.domain.errors import PermanentProviderError, ProviderError, TransientProviderError
from src.domain.models import LLMRequest, LLMResponse
from src.domain.ports import LLMProvider, MetricsSink
from src.domain.pricing import ModelPrice, estimate_cost_usd

PriceLookup = Callable[[str, str], ModelPrice | None]


@dataclass(frozen=True)
class GatewayResult:
    response: LLMResponse
    cost_usd: float | None
    attempts: int
    total_latency_s: float
    request_id: str


class LLMGateway:
    def __init__(
        self,
        provider: LLMProvider,
        price_lookup: PriceLookup,
        metrics: MetricsSink,
        retry_policy: RetryPolicy = RetryPolicy(),
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._provider = provider
        self._price_lookup = price_lookup
        self._metrics = metrics
        self._retry = retry_policy
        self._sleep = sleep

    @property
    def provider_name(self) -> str:
        return self._provider.name

    @property
    def model(self) -> str:
        return self._provider.model

    def complete(
        self,
        request: LLMRequest,
        *,
        request_id: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> GatewayResult:
        """Llama al proveedor con reintentos. `context` se agrega a la línea de métricas
        (p.ej. prompt_version, categoría predicha) para que las capas superiores la enriquezcan."""
        request_id = request_id or uuid.uuid4().hex[:12]
        price = self._price_lookup(self._provider.name, self._provider.model)
        started = time.perf_counter()
        attempt = 0

        while True:
            attempt += 1
            try:
                response = self._provider.complete(request)
            except TransientProviderError as err:
                if attempt < self._retry.max_attempts:
                    self._sleep(self._retry.delay_for(attempt))
                    continue
                self._record_failure(request_id, err, attempt, started, price, context)
                raise
            except PermanentProviderError as err:
                self._record_failure(request_id, err, attempt, started, price, context)
                raise

            total_latency = time.perf_counter() - started
            cost = estimate_cost_usd(response.usage, price) if price else None
            self._metrics.record(
                self._base_record(request_id, attempt, total_latency, price, context)
                | {
                    "status": "ok",
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                    "total_tokens": response.usage.total_tokens,
                    "provider_latency_s": round(response.latency_s, 4),
                    "cost_usd": cost,
                    "stop_reason": response.stop_reason,
                }
            )
            return GatewayResult(response, cost, attempt, total_latency, request_id)

    # --- helpers de métricas ---------------------------------------------------

    def _base_record(self, request_id, attempts, latency_s, price, context) -> dict[str, Any]:
        return {
            "event": "llm_call",
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "request_id": request_id,
            "provider": self._provider.name,
            "model": self._provider.model,
            "attempts": attempts,
            "latency_s": round(latency_s, 4),
            # Precios usados en el cálculo: permiten auditar/recalcular cost_usd.
            "pricing_usd_per_mtok": (
                {"input": price.input_per_mtok, "output": price.output_per_mtok} if price else None
            ),
            **(context or {}),
        }

    def _record_failure(self, request_id, err: ProviderError, attempts, started, price, context):
        self._metrics.record(
            self._base_record(request_id, attempts, time.perf_counter() - started, price, context)
            | {
                "status": "error",
                "error_type": type(err).__name__,
                "error_status_code": err.status_code,
                "error_message": str(err)[:300],
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "cost_usd": 0.0,
            }
        )
