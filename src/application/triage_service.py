"""TriageService: caso de uso principal.

Flujo de un request:

    consulta ─► guardrail de entrada ──bloquea──► BLOCKED_INPUT_RESPONSE (0 tokens)
                     │ ok (consulta saneada)
                     ▼
               prompt versionado ─► LLM ─► parseo + validación Pydantic
                                    ▲              │ inválido
                                    └── reparación ┘ (hasta max_parse_attempts)
                                                   │ válido
                                                   ▼
                                        guardrail de salida ──viola──► FALLBACK_RESPONSE
                                                   │ ok
                                                   ▼
                                               respuesta
    (reparaciones agotadas o proveedor caído → FALLBACK_RESPONSE)

Garantía: triage() SIEMPRE devuelve un TriageResponse que cumple el contrato. El `status`
dice cómo se obtuvo. La única excepción que se propaga es ProviderConfigError (error del
operador: falta una clave, un prompt no existe), que debe fallar fuerte al arrancar.

La CLI y el runner de evals usan este mismo servicio: lo que se mide es lo que corre.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from src.application.guardrails.input_guard import InputGuard, InputVerdict
from src.application.guardrails.output_guard import OutputGuard
from src.application.llm_gateway import GatewayResult, LLMGateway
from src.application.output_parser import OutputParseError, parse_triage_output
from src.domain.contract import BLOCKED_INPUT_RESPONSE, CATEGORIES, FALLBACK_RESPONSE, TriageResponse
from src.domain.errors import ProviderConfigError, ProviderError
from src.domain.models import ChatTurn, LLMRequest
from src.domain.ports import MetricsSink, Moderator, PromptRepository
from src.domain.prompts import PromptTemplate

TriageStatus = Literal[
    "ok",                       # JSON válido al primer intento
    "ok_after_repair",          # JSON válido tras uno o más reintentos de reparación
    "blocked_input",            # el guardrail de entrada bloqueó la consulta (no se llamó al LLM)
    "blocked_output",           # la respuesta violó el guardrail de salida: se reemplazó por el fallback
    "fallback_invalid_output",  # se agotaron los reintentos: respuesta de fallback
    "fallback_provider_error",  # el proveedor falló (tras sus reintentos de API): fallback
]

# Cuánto de la respuesta inválida se le reenvía al modelo al pedir la corrección.
_MAX_ECHOED_CHARS = 2000


@dataclass(frozen=True)
class TriageOutcome:
    response: TriageResponse
    status: TriageStatus
    request_id: str
    prompt_id: str
    provider: str
    model: str
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float | None
    latency_s: float
    validation_errors: list[str] = field(default_factory=list)
    provider_error: str | None = None
    guardrail_reasons: list[str] = field(default_factory=list)
    model_response: TriageResponse | None = None  # respuesta del modelo antes del guardrail de salida

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def is_fallback(self) -> bool:
        return self.status.startswith("fallback")

    @property
    def is_blocked(self) -> bool:
        return self.status.startswith("blocked")


class TriageService:
    def __init__(
        self,
        gateway: LLMGateway,
        prompts: PromptRepository,
        metrics: MetricsSink,
        prompt_id: str,
        max_output_tokens: int = 600,
        max_parse_attempts: int = 3,
        guardrails_enabled: bool = True,
        moderator: Moderator | None = None,
    ):
        self._gateway = gateway
        self._prompts = prompts
        self._metrics = metrics
        self._max_output_tokens = max_output_tokens
        self._max_parse_attempts = max(1, max_parse_attempts)
        # Todo lo que puede estar mal configurado falla acá, al construir, no en el primer request.
        self._prompt = prompts.get(prompt_id)
        self._taxonomy = prompts.taxonomy()
        self._repair = prompts.repair_prompt()
        self._check_taxonomy_matches_contract()
        self._guardrails_enabled = guardrails_enabled
        self._input_guard = InputGuard(moderator)
        self._output_guard = OutputGuard(self._prompt.system_template, moderator)

    @property
    def prompt(self) -> PromptTemplate:
        return self._prompt

    def triage(self, query: str) -> TriageOutcome:
        request_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()

        if self._guardrails_enabled:
            verdict = self._input_guard.check(query)
            if not verdict.allowed:
                return self._blocked_input(request_id, verdict, started)
            query = verdict.sanitized_query

        rendered = self._prompt.render(query, self._taxonomy)

        calls: list[GatewayResult] = []
        errors: list[str] = []
        followups: tuple[ChatTurn, ...] = ()
        response: TriageResponse | None = None
        provider_error: str | None = None

        for attempt in range(1, self._max_parse_attempts + 1):
            try:
                result = self._gateway.complete(
                    LLMRequest(
                        system=rendered.system,
                        user=rendered.user,
                        max_output_tokens=self._max_output_tokens,
                        followups=followups,
                    ),
                    request_id=request_id,
                    context={**self._prompt_context(), "parse_attempt": attempt},
                )
            except ProviderError as err:
                provider_error = f"{type(err).__name__}: {str(err)[:200]}"
                break
            calls.append(result)

            try:
                response = parse_triage_output(result.response.text, self._taxonomy.action_codes)
                break
            except OutputParseError as err:
                errors.append(str(err))
                # Solo se reenvía la ÚLTIMA respuesta inválida (no se acumula historial):
                # acota los tokens del reintento y el modelo corrige sobre su intento más reciente.
                followups = (
                    ChatTurn("assistant", result.response.text[:_MAX_ECHOED_CHARS] or "(respuesta vacía)"),
                    ChatTurn("user", self._repair.render(str(err))),
                )

        model_response = response
        guardrail_reasons: list[str] = []
        if response is not None:
            status: TriageStatus = "ok" if len(calls) == 1 else "ok_after_repair"
            if self._guardrails_enabled:
                out = self._output_guard.check(response)
                if not out.allowed:
                    status, response, guardrail_reasons = "blocked_output", FALLBACK_RESPONSE, out.violations
        elif provider_error is not None:
            status, response = "fallback_provider_error", FALLBACK_RESPONSE
        else:
            status, response = "fallback_invalid_output", FALLBACK_RESPONSE

        outcome = self._build_outcome(request_id, response, status, calls, errors, provider_error,
                                      time.perf_counter() - started, guardrail_reasons, model_response)
        self._record_summary(outcome)
        return outcome

    def _blocked_input(self, request_id: str, verdict: InputVerdict, started: float) -> TriageOutcome:
        outcome = self._build_outcome(
            request_id, BLOCKED_INPUT_RESPONSE, "blocked_input", [], [], None,
            time.perf_counter() - started, [verdict.reason or "blocked", *verdict.matched], None,
        )
        self._record_summary(outcome)
        return outcome

    # --- helpers -----------------------------------------------------------------

    def _prompt_context(self) -> dict[str, Any]:
        return {"prompt_id": self._prompt.id, "prompt_sha256": self._prompt.sha256}

    def _check_taxonomy_matches_contract(self) -> None:
        if set(self._taxonomy.categories) != set(CATEGORIES):
            raise ProviderConfigError(
                f"Las categorías de la taxonomía {sorted(self._taxonomy.categories)} no coinciden "
                f"con las del contrato {sorted(CATEGORIES)}."
            )
        if FALLBACK_RESPONSE.actions[0] not in self._taxonomy.action_codes:
            raise ProviderConfigError("La acción del fallback no está en el catálogo de la taxonomía.")

    def _build_outcome(self, request_id, response, status, calls, errors, provider_error, latency_s,
                       guardrail_reasons, model_response):
        costs = [c.cost_usd for c in calls]
        return TriageOutcome(
            response=response,
            status=status,
            request_id=request_id,
            prompt_id=self._prompt.id,
            provider=self._gateway.provider_name,
            model=self._gateway.model,
            llm_calls=len(calls),
            prompt_tokens=sum(c.response.usage.prompt_tokens for c in calls),
            completion_tokens=sum(c.response.usage.completion_tokens for c in calls),
            # Si algún costo es desconocido (modelo sin precio), el total también lo es.
            cost_usd=None if any(c is None for c in costs) else round(float(sum(costs)), 8),
            latency_s=latency_s,
            validation_errors=errors,
            provider_error=provider_error,
            guardrail_reasons=guardrail_reasons,
            model_response=model_response,
        )

    def _record_summary(self, o: TriageOutcome) -> None:
        """Una línea por request del usuario, con totales de todas sus llamadas al LLM."""
        self._metrics.record({
            "event": "triage_request",
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "request_id": o.request_id,
            "provider": o.provider,
            "model": o.model,
            **self._prompt_context(),
            "status": o.status,
            "llm_calls": o.llm_calls,
            "prompt_tokens": o.prompt_tokens,
            "completion_tokens": o.completion_tokens,
            "total_tokens": o.total_tokens,
            "latency_s": round(o.latency_s, 4),
            "cost_usd": o.cost_usd,
            "category": o.response.category,
            "confidence": o.response.confidence,
            "validation_errors": o.validation_errors,
            "provider_error": o.provider_error,
            "guardrails_enabled": self._guardrails_enabled,
            "guardrail_reasons": o.guardrail_reasons,
        })
